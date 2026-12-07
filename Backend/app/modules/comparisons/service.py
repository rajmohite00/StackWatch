"""Comparison evaluation service, monitor baselines, and regression incident creation."""

from __future__ import annotations

import contextlib
import json
from datetime import datetime, timedelta
from uuid import UUID, uuid4

from redis import Redis
from redis.exceptions import RedisError
from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.core.time import parse_dt, utcnow
from app.modules.checks.models import CheckRollupHourly
from app.modules.comparisons.enums import ComparisonPhase, ComparisonVerdict
from app.modules.comparisons.models import DeploymentComparison
from app.modules.comparisons.rules import (
    EARLY_EVAL_DELAY_MINUTES,
    FINAL_EVAL_DELAY_MINUTES,
    MAX_EVAL_AGE_HOURS,
    SHORT_PREV_DEPLOYMENT_HOURS,
    WindowStats,
    compute_comparison_windows,
    evaluate_rules,
)
from app.modules.comparisons.schemas import (
    ComparisonMonitorRef,
    ComparisonReasonRead,
    ComparisonStatsRead,
    ComparisonWindowRange,
    DeploymentComparisonRead,
    MonitorBaselineRead,
)
from app.modules.deployments.enums import DeploymentStatus
from app.modules.deployments.models import Deployment
from app.modules.incidents import service as incidents_service
from app.modules.incidents.enums import IncidentSeverity, IncidentType
from app.modules.incidents.models import Incident
from app.modules.monitors.enums import MonitorStatus
from app.modules.monitors.models import Monitor
from app.modules.projects.models import Project
from app.modules.projects.schemas import resolve_regression_thresholds
from app.workers.celery_app import celery_app

_BASELINE_TTL_SECONDS = 3600
_BASELINE_MIN_SAMPLES = 50


def compute_window_stats(
    db: Session,
    *,
    monitor_id: UUID,
    start: datetime,
    end: datetime,
) -> WindowStats:
    """Compute sample count, uptime, latency percentiles, and status codes in a window."""
    if end <= start:
        return WindowStats(
            samples=0,
            failed_count=0,
            uptime_pct=None,
            error_rate=0.0,
            avg_ms=None,
            p50_ms=None,
            p95_ms=None,
            p99_ms=None,
            status_codes={},
        )

    agg_sql = text(
        """
        SELECT
            count(*) FILTER (WHERE error_kind IS DISTINCT FROM 'internal_error')::int AS total_cnt,
            count(*) FILTER (
                WHERE success = false AND error_kind IS DISTINCT FROM 'internal_error'
            )::int AS fail_cnt,
            round(avg(response_time_ms) FILTER (WHERE success = true))::int AS avg_ms,
            round(percentile_cont(0.5) WITHIN GROUP (ORDER BY response_time_ms)
                FILTER (WHERE success = true))::int AS p50_ms,
            round(percentile_cont(0.95) WITHIN GROUP (ORDER BY response_time_ms)
                FILTER (WHERE success = true))::int AS p95_ms,
            round(percentile_cont(0.99) WITHIN GROUP (ORDER BY response_time_ms)
                FILTER (WHERE success = true))::int AS p99_ms
        FROM check_results
        WHERE monitor_id = :monitor_id
          AND checked_at >= :start_dt
          AND checked_at < :end_dt
          AND in_maintenance = false
        """
    )
    row = db.execute(
        agg_sql,
        {"monitor_id": monitor_id, "start_dt": start, "end_dt": end},
    ).first()

    samples = int(row[0] or 0) if row else 0
    failed = int(row[1] or 0) if row else 0
    ok_count = max(0, samples - failed)
    uptime_pct = round((ok_count / samples) * 100.0, 2) if samples > 0 else None
    error_rate = round(failed / samples, 6) if samples > 0 else 0.0

    code_sql = text(
        """
        SELECT status_code::text, count(*)::int
        FROM check_results
        WHERE monitor_id = :monitor_id
          AND checked_at >= :start_dt
          AND checked_at < :end_dt
          AND status_code IS NOT NULL
          AND error_kind IS DISTINCT FROM 'internal_error'
          AND in_maintenance = false
        GROUP BY status_code
        """
    )
    code_rows = db.execute(
        code_sql,
        {"monitor_id": monitor_id, "start_dt": start, "end_dt": end},
    ).all()
    status_codes = {str(r[0]): int(r[1]) for r in code_rows if r[0] is not None}

    return WindowStats(
        samples=samples,
        failed_count=failed,
        uptime_pct=uptime_pct,
        error_rate=error_rate,
        avg_ms=int(row[2]) if row and row[2] is not None else None,
        p50_ms=int(row[3]) if row and row[3] is not None else None,
        p95_ms=int(row[4]) if row and row[4] is not None else None,
        p99_ms=int(row[5]) if row and row[5] is not None else None,
        status_codes=status_codes,
    )


def _count_window_samples(
    db: Session,
    *,
    monitor_id: UUID,
    start: datetime,
    end: datetime,
) -> int:
    sql = text(
        """
        SELECT count(*)::int
        FROM check_results
        WHERE monitor_id = :monitor_id
          AND checked_at >= :start_dt
          AND checked_at < :end_dt
          AND error_kind IS DISTINCT FROM 'internal_error'
          AND in_maintenance = false
        """
    )
    val = db.scalar(sql, {"monitor_id": monitor_id, "start_dt": start, "end_dt": end})
    return int(val or 0)


def dispatch_due_comparisons(db: Session) -> int:
    """Scan succeeded deployments due for early (T+16m) or final (T+61m) evaluation."""
    now = utcnow()
    stale_cutoff = now - timedelta(hours=MAX_EVAL_AGE_HOURS)
    early_cutoff = now - timedelta(minutes=EARLY_EVAL_DELAY_MINUTES)
    final_cutoff = now - timedelta(minutes=FINAL_EVAL_DELAY_MINUTES)

    candidates = db.scalars(
        select(Deployment)
        .where(
            Deployment.status == DeploymentStatus.SUCCESS,
            Deployment.finished_at.is_not(None),
            Deployment.final_comparison_done_at.is_(None),
        )
        .order_by(Deployment.finished_at.asc())
        .limit(200)
    ).all()

    enqueued = 0
    for dep in candidates:
        if dep.finished_at is None:
            continue
        if dep.finished_at < stale_cutoff:
            if dep.early_comparison_done_at is None:
                dep.early_comparison_done_at = now
            dep.final_comparison_done_at = now
            continue

        if dep.early_comparison_done_at is None and dep.finished_at <= early_cutoff:
            celery_app.send_task(
                "comparisons.evaluate_deployment",
                args=[str(dep.id), ComparisonPhase.EARLY.value],
                queue="default",
            )
            enqueued += 1

        if dep.final_comparison_done_at is None and dep.finished_at <= final_cutoff:
            celery_app.send_task(
                "comparisons.evaluate_deployment",
                args=[str(dep.id), ComparisonPhase.FINAL.value],
                queue="default",
            )
            enqueued += 1

    db.flush()
    return enqueued


def evaluate_deployment(
    db: Session,
    *,
    deployment_id: UUID,
    phase: ComparisonPhase,
) -> list[DeploymentComparison]:
    """Compute before/after monitor comparisons and open regression incidents if detected."""
    deployment = db.get(Deployment, deployment_id)
    if (
        deployment is None
        or deployment.status != DeploymentStatus.SUCCESS
        or deployment.finished_at is None
    ):
        return []

    project = db.get(Project, deployment.project_id)
    if project is None or project.deleted_at is not None:
        return []

    finished_at = deployment.finished_at
    prev_finished_at = db.scalar(
        select(Deployment.finished_at)
        .where(
            Deployment.project_id == deployment.project_id,
            Deployment.status == DeploymentStatus.SUCCESS,
            Deployment.finished_at.is_not(None),
            Deployment.finished_at < finished_at,
        )
        .order_by(Deployment.finished_at.desc())
        .limit(1)
    )
    next_finished_at = db.scalar(
        select(Deployment.finished_at)
        .where(
            Deployment.project_id == deployment.project_id,
            Deployment.status == DeploymentStatus.SUCCESS,
            Deployment.finished_at.is_not(None),
            Deployment.finished_at > finished_at,
        )
        .order_by(Deployment.finished_at.asc())
        .limit(1)
    )

    monitors = list(
        db.scalars(
            select(Monitor)
            .where(
                Monitor.project_id == deployment.project_id,
                Monitor.deleted_at.is_(None),
                Monitor.status == MonitorStatus.ACTIVE,
            )
            .order_by(Monitor.created_at.asc())
        ).all()
    )

    now = utcnow()
    project_thresholds = resolve_regression_thresholds(project.regression_thresholds)
    saved: list[DeploymentComparison] = []
    regressed_monitors: list[Monitor] = []
    regressed_lines: list[str] = []
    has_error_regression = False

    for monitor in monitors:
        short_prev_samples: int | None = None
        if prev_finished_at is not None and (finished_at - prev_finished_at) < timedelta(
            hours=SHORT_PREV_DEPLOYMENT_HOURS
        ):
            short_prev_samples = _count_window_samples(
                db, monitor_id=monitor.id, start=prev_finished_at, end=finished_at
            )

        b_start, b_end, a_start, a_end, truncated = compute_comparison_windows(
            finished_at=finished_at,
            phase=phase,
            prev_finished_at=prev_finished_at,
            prev_window_samples_if_short=short_prev_samples,
            next_finished_at=next_finished_at,
            min_before_samples=project_thresholds.min_before_samples,
        )
        before_stats = compute_window_stats(db, monitor_id=monitor.id, start=b_start, end=b_end)
        after_stats = compute_window_stats(db, monitor_id=monitor.id, start=a_start, end=a_end)
        verdict, reasons = evaluate_rules(
            phase=phase,
            before=before_stats,
            after=after_stats,
            truncated=truncated,
            thresholds=project_thresholds,
        )

        comp_id = uuid4()
        upsert_stmt = (
            pg_insert(DeploymentComparison)
            .values(
                id=comp_id,
                organization_id=deployment.organization_id,
                deployment_id=deployment.id,
                monitor_id=monitor.id,
                phase=phase,
                before_start=b_start,
                before_end=b_end,
                after_start=a_start,
                after_end=a_end,
                before_stats=before_stats.to_dict(),
                after_stats=after_stats.to_dict(),
                verdict=verdict,
                reasons=reasons,
                evaluated_at=now,
            )
            .on_conflict_do_update(
                index_elements=["deployment_id", "monitor_id", "phase"],
                set_={
                    "before_start": b_start,
                    "before_end": b_end,
                    "after_start": a_start,
                    "after_end": a_end,
                    "before_stats": before_stats.to_dict(),
                    "after_stats": after_stats.to_dict(),
                    "verdict": verdict,
                    "reasons": reasons,
                    "evaluated_at": now,
                },
            )
            .returning(DeploymentComparison.id)
        )
        row_id = db.scalar(upsert_stmt)
        if row_id is not None:
            comp_obj = db.get(DeploymentComparison, row_id, populate_existing=True)
            if comp_obj is not None:
                saved.append(comp_obj)

        if verdict == ComparisonVerdict.REGRESSED:
            regressed_monitors.append(monitor)
            rule_ids = {r.get("rule", "") for r in reasons}
            if "R1_error_rate" in rule_ids or "R4_new_status_codes" in rule_ids:
                has_error_regression = True
            msg_summary = "; ".join(
                str(r.get("message", "")) for r in reasons if r.get("rule") != "truncated"
            )
            regressed_lines.append(f"{monitor.name}: {msg_summary}")

    if phase == ComparisonPhase.EARLY:
        deployment.early_comparison_done_at = now
    else:
        if deployment.early_comparison_done_at is None:
            deployment.early_comparison_done_at = now
        deployment.final_comparison_done_at = now

    dedup_key = f"performance_regression:{deployment.id}"
    if regressed_monitors:
        severity = (
            IncidentSeverity.CRITICAL
            if (phase == ComparisonPhase.EARLY or has_error_regression)
            else IncidentSeverity.MAJOR
        )
        sha_short = deployment.commit_sha[:7] if deployment.commit_sha else deployment.external_id
        incidents_service.open_or_update(
            db,
            organization_id=deployment.organization_id,
            project_id=project.id,
            monitor_id=regressed_monitors[0].id,
            deployment_id=deployment.id,
            incident_type=IncidentType.PERFORMANCE_REGRESSION,
            severity=severity,
            title=f"Performance regression after deploy {sha_short} ({project.name})",
            summary=" | ".join(regressed_lines)[:2000],
            dedup_key=dedup_key,
            monitor_name=regressed_monitors[0].name,
            event_data={
                "deployment_id": str(deployment.id),
                "phase": phase.value,
                "regressed_monitors": [
                    {"id": str(m.id), "name": m.name} for m in regressed_monitors
                ],
            },
        )
    elif phase == ComparisonPhase.FINAL:
        incidents_service.resolve_auto(
            db,
            dedup_key=dedup_key,
            monitor_name=project.name,
            reason="Final 60-minute comparison window showed no regression.",
            event_data={"deployment_id": str(deployment.id)},
        )

    db.flush()
    return saved


def list_comparisons_for_deployment(
    db: Session,
    *,
    deployment_id: UUID,
) -> list[DeploymentComparisonRead]:
    """Return comparison rows joined with monitor names for API output."""
    rows = db.execute(
        select(DeploymentComparison, Monitor.name)
        .join(Monitor, Monitor.id == DeploymentComparison.monitor_id)
        .where(DeploymentComparison.deployment_id == deployment_id)
        .order_by(
            DeploymentComparison.phase.asc(),
            Monitor.name.asc(),
        )
    ).all()

    result: list[DeploymentComparisonRead] = []
    for comp, mon_name in rows:
        result.append(
            DeploymentComparisonRead(
                id=comp.id,
                deployment_id=comp.deployment_id,
                monitor=ComparisonMonitorRef(id=comp.monitor_id, name=mon_name),
                phase=comp.phase,
                before_window=ComparisonWindowRange(start=comp.before_start, end=comp.before_end),
                after_window=ComparisonWindowRange(start=comp.after_start, end=comp.after_end),
                before=ComparisonStatsRead(**comp.before_stats),
                after=ComparisonStatsRead(**comp.after_stats),
                verdict=comp.verdict,
                reasons=[ComparisonReasonRead(**r) for r in (comp.reasons or [])],
                evaluated_at=comp.evaluated_at,
            )
        )
    return result


def compute_monitor_baseline(
    db: Session,
    *,
    monitor_id: UUID,
    redis_client: Redis | None = None,
) -> MonitorBaselineRead:
    """Compute 7-day rolling baseline excluding hours overlapping active incidents."""
    now = utcnow()
    since = now - timedelta(days=7)

    rollups = list(
        db.scalars(
            select(CheckRollupHourly)
            .where(
                CheckRollupHourly.monitor_id == monitor_id,
                CheckRollupHourly.bucket_start >= since,
            )
            .order_by(CheckRollupHourly.bucket_start.asc())
        ).all()
    )
    incidents = list(
        db.scalars(
            select(Incident).where(
                Incident.monitor_id == monitor_id,
                Incident.opened_at <= now,
                (Incident.resolved_at.is_(None)) | (Incident.resolved_at >= since),
            )
        ).all()
    )

    clean_total = 0
    clean_ok = 0
    p50_weighted_sum = 0
    p50_weight = 0
    p95_values: list[int] = []

    for bucket in rollups:
        b_start = bucket.bucket_start
        b_end = b_start + timedelta(hours=1)
        overlaps_incident = any(
            inc.opened_at < b_end and (inc.resolved_at is None or inc.resolved_at > b_start)
            for inc in incidents
        )
        if overlaps_incident:
            continue
        clean_total += bucket.total_count
        clean_ok += bucket.success_count
        if bucket.p50_ms is not None and bucket.success_count > 0:
            p50_weighted_sum += bucket.p50_ms * bucket.success_count
            p50_weight += bucket.success_count
        if bucket.p95_ms is not None:
            p95_values.append(bucket.p95_ms)

    learning = clean_total < _BASELINE_MIN_SAMPLES
    error_rate = (
        round((clean_total - clean_ok) / clean_total, 4)
        if clean_total > 0 and not learning
        else None
    )
    p50_ms = int(round(p50_weighted_sum / p50_weight)) if p50_weight > 0 and not learning else None
    p95_ms = int(round(sum(p95_values) / len(p95_values))) if p95_values and not learning else None

    baseline = MonitorBaselineRead(
        monitor_id=monitor_id,
        samples=clean_total,
        error_rate=error_rate,
        p50_ms=p50_ms,
        p95_ms=p95_ms,
        learning=learning,
        computed_at=now,
    )

    if redis_client is not None:
        with contextlib.suppress(RedisError):
            redis_client.set(
                f"baseline:{monitor_id}",
                baseline.model_dump_json(),
                ex=_BASELINE_TTL_SECONDS,
            )

    return baseline


def get_cached_or_compute_baseline(
    db: Session,
    *,
    monitor_id: UUID,
    redis_client: Redis | None = None,
) -> MonitorBaselineRead:
    """Read monitor baseline from Redis cache when warm, else recompute."""
    if redis_client is not None:
        with contextlib.suppress(RedisError, ValueError, KeyError, json.JSONDecodeError):
            cached = redis_client.get(f"baseline:{monitor_id}")
            if isinstance(cached, str) and cached:
                data = json.loads(cached)
                if isinstance(data, dict):
                    return MonitorBaselineRead(
                        monitor_id=UUID(str(data["monitor_id"])),
                        samples=int(data["samples"]),
                        error_rate=data.get("error_rate"),
                        p50_ms=data.get("p50_ms"),
                        p95_ms=data.get("p95_ms"),
                        learning=bool(data.get("learning", False)),
                        computed_at=parse_dt(str(data["computed_at"])),
                    )
    return compute_monitor_baseline(db, monitor_id=monitor_id, redis_client=redis_client)


def compute_all_baselines(db: Session, *, redis_client: Redis | None = None) -> int:
    """Recompute hourly cached baselines for all active monitors."""
    monitor_ids = list(
        db.scalars(
            select(Monitor.id).where(
                Monitor.deleted_at.is_(None),
                Monitor.status == MonitorStatus.ACTIVE,
            )
        ).all()
    )
    for mid in monitor_ids:
        compute_monitor_baseline(db, monitor_id=mid, redis_client=redis_client)
    return len(monitor_ids)
