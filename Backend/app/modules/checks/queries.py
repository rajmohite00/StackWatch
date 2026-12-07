"""Read-only queries for check results, rollups, uptime calculations, and dashboard metrics."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.core.time import utcnow
from app.modules.checks.enums import CheckErrorKind
from app.modules.checks.models import CheckResult, CheckRollupHourly, SslCheck
from app.modules.checks.schemas import MetricPointRead, MonitorRegionSummaryRead
from app.modules.monitors.enums import MonitorState, MonitorStatus
from app.modules.monitors.models import Monitor


def list_checks_for_monitor(
    db: Session,
    *,
    monitor_id: UUID,
    from_dt: datetime | None = None,
    to_dt: datetime | None = None,
    success: bool | None = None,
    region: str | None = None,
    limit: int = 25,
    before_checked_at: datetime | None = None,
) -> list[CheckResult]:
    """List check results for a monitor, newest first."""
    stmt = select(CheckResult).where(CheckResult.monitor_id == monitor_id)
    if from_dt is not None:
        stmt = stmt.where(CheckResult.checked_at >= from_dt)
    if to_dt is not None:
        stmt = stmt.where(CheckResult.checked_at <= to_dt)
    if success is not None:
        stmt = stmt.where(CheckResult.success.is_(success))
    if region is not None:
        stmt = stmt.where(CheckResult.region == region)
    if before_checked_at is not None:
        stmt = stmt.where(CheckResult.checked_at < before_checked_at)
    stmt = stmt.order_by(CheckResult.checked_at.desc(), CheckResult.id.desc()).limit(limit + 1)
    return list(db.scalars(stmt).all())


def compute_uptime_pct(
    db: Session,
    *,
    monitor_id: UUID,
    since: datetime,
    until: datetime | None = None,
    region: str | None = None,
) -> float | None:
    """Compute sample-based uptime % excluding internal_error checks."""
    end = until or utcnow()
    stmt = select(
        func.count().label("total"),
        func.count().filter(CheckResult.success.is_(True)).label("ok"),
    ).where(
        CheckResult.monitor_id == monitor_id,
        CheckResult.checked_at >= since,
        CheckResult.checked_at <= end,
        CheckResult.error_kind.is_distinct_from(CheckErrorKind.INTERNAL_ERROR),
        CheckResult.in_maintenance.is_(False),
    )
    if region is not None:
        stmt = stmt.where(CheckResult.region == region)
    row = db.execute(stmt).first()
    if row is None or not row[0]:
        return None
    total, ok = int(row[0]), int(row[1])
    return round((ok / total) * 100.0, 2)


def compute_project_uptime_windows(
    db: Session, *, monitor_ids: list[UUID]
) -> tuple[float | None, float | None, float | None]:
    """Return weighted mean (24h, 7d, 30d) uptime across monitors using 2 aggregated SQL queries."""
    if not monitor_ids:
        return None, None, None
    now = utcnow()
    since_24h = now - timedelta(hours=24)
    since_7d = now - timedelta(days=7)
    since_30d = now - timedelta(days=30)

    rollup_row = db.execute(
        select(
            func.max(CheckRollupHourly.bucket_start),
            func.coalesce(
                func.sum(CheckRollupHourly.total_count).filter(
                    CheckRollupHourly.bucket_start >= since_7d
                ),
                0,
            ),
            func.coalesce(
                func.sum(CheckRollupHourly.success_count).filter(
                    CheckRollupHourly.bucket_start >= since_7d
                ),
                0,
            ),
            func.coalesce(func.sum(CheckRollupHourly.total_count), 0),
            func.coalesce(func.sum(CheckRollupHourly.success_count), 0),
        ).where(
            CheckRollupHourly.monitor_id.in_(monitor_ids),
            CheckRollupHourly.bucket_start >= since_30d,
        )
    ).first()

    latest_rollup: datetime | None = rollup_row[0] if rollup_row is not None else None
    total_7d = int(rollup_row[1] or 0) if rollup_row is not None else 0
    ok_7d = int(rollup_row[2] or 0) if rollup_row is not None else 0
    total_30d = int(rollup_row[3] or 0) if rollup_row is not None else 0
    ok_30d = int(rollup_row[4] or 0) if rollup_row is not None else 0

    raw_since_7d = max(since_7d, latest_rollup + timedelta(hours=1)) if latest_rollup else since_7d
    raw_since_30d = (
        max(since_30d, latest_rollup + timedelta(hours=1)) if latest_rollup else since_30d
    )
    min_raw_since = min(since_24h, raw_since_7d, raw_since_30d)

    raw_row = db.execute(
        select(
            func.count().filter(CheckResult.checked_at >= since_24h),
            func.count().filter(CheckResult.checked_at >= since_24h, CheckResult.success.is_(True)),
            func.count().filter(CheckResult.checked_at >= raw_since_7d),
            func.count().filter(
                CheckResult.checked_at >= raw_since_7d, CheckResult.success.is_(True)
            ),
            func.count().filter(CheckResult.checked_at >= raw_since_30d),
            func.count().filter(
                CheckResult.checked_at >= raw_since_30d, CheckResult.success.is_(True)
            ),
        ).where(
            CheckResult.monitor_id.in_(monitor_ids),
            CheckResult.checked_at >= min_raw_since,
            CheckResult.error_kind.is_distinct_from(CheckErrorKind.INTERNAL_ERROR),
            CheckResult.in_maintenance.is_(False),
        )
    ).first()

    total_24h = int(raw_row[0] or 0) if raw_row is not None else 0
    ok_24h = int(raw_row[1] or 0) if raw_row is not None else 0
    total_7d += int(raw_row[2] or 0) if raw_row is not None else 0
    ok_7d += int(raw_row[3] or 0) if raw_row is not None else 0
    total_30d += int(raw_row[4] or 0) if raw_row is not None else 0
    ok_30d += int(raw_row[5] or 0) if raw_row is not None else 0

    def _pct(ok: int, total: int) -> float | None:
        return round((ok / total) * 100.0, 2) if total > 0 else None

    return _pct(ok_24h, total_24h), _pct(ok_7d, total_7d), _pct(ok_30d, total_30d)


def get_90d_uptime_days(
    db: Session, *, monitor_ids: list[UUID], tz_name: str = "UTC"
) -> list[dict[str, Any]]:
    """Aggregate daily uptime % for the past 90 days in the client's timezone via SQL GROUP BY."""
    try:
        tz = ZoneInfo(tz_name)
        valid_tz = tz_name
    except ZoneInfoNotFoundError:
        tz = ZoneInfo("UTC")
        valid_tz = "UTC"

    now_local = utcnow().astimezone(tz)
    today_local = now_local.date()
    start_utc = utcnow() - timedelta(days=91)

    buckets: dict[str, tuple[int, int]] = {}
    if monitor_ids:
        rollup_day_expr = func.date(func.timezone(valid_tz, CheckRollupHourly.bucket_start))
        rollup_rows = db.execute(
            select(
                rollup_day_expr.label("day"),
                func.coalesce(func.sum(CheckRollupHourly.total_count), 0),
                func.coalesce(func.sum(CheckRollupHourly.success_count), 0),
                func.max(CheckRollupHourly.bucket_start),
            )
            .where(
                CheckRollupHourly.monitor_id.in_(monitor_ids),
                CheckRollupHourly.bucket_start >= start_utc,
            )
            .group_by(rollup_day_expr)
        ).all()

        latest_rollup: datetime | None = None
        for day_val, r_total, r_ok, max_b in rollup_rows:
            if max_b is not None and (latest_rollup is None or max_b > latest_rollup):
                latest_rollup = max_b
            if day_val is not None:
                day_key = day_val.isoformat() if hasattr(day_val, "isoformat") else str(day_val)
                prev_total, prev_ok = buckets.get(day_key, (0, 0))
                buckets[day_key] = (prev_total + int(r_total or 0), prev_ok + int(r_ok or 0))

        raw_since = (
            latest_rollup + timedelta(hours=1) if latest_rollup else utcnow() - timedelta(days=30)
        )
        raw_day_expr = func.date(func.timezone(valid_tz, CheckResult.checked_at))
        raw_rows = db.execute(
            select(
                raw_day_expr.label("day"),
                func.count(),
                func.count().filter(CheckResult.success.is_(True)),
            )
            .where(
                CheckResult.monitor_id.in_(monitor_ids),
                CheckResult.checked_at >= raw_since,
                CheckResult.error_kind.is_distinct_from(CheckErrorKind.INTERNAL_ERROR),
                CheckResult.in_maintenance.is_(False),
            )
            .group_by(raw_day_expr)
        ).all()
        for day_val, c_total, c_ok in raw_rows:
            if day_val is not None:
                day_key = day_val.isoformat() if hasattr(day_val, "isoformat") else str(day_val)
                prev_total, prev_ok = buckets.get(day_key, (0, 0))
                buckets[day_key] = (prev_total + int(c_total or 0), prev_ok + int(c_ok or 0))

    days: list[dict[str, Any]] = []
    for offset in range(89, -1, -1):
        day_str = (today_local - timedelta(days=offset)).isoformat()
        total, ok = buckets.get(day_str, (0, 0))
        pct = round((ok / total) * 100.0, 2) if total > 0 else None
        days.append({"date": day_str, "uptime_pct": pct, "incident_count": 0})
    return days


def get_monitor_metrics(
    db: Session, *, monitor_id: UUID, range_key: str, region: str | None = None
) -> tuple[int, list[MetricPointRead], float | None]:
    """Return (bucket_seconds, points, uptime_pct) for 24h|7d|30d|90d with optional region."""
    now = utcnow()
    if range_key == "24h" or region is not None:
        range_map = {
            "24h": (timedelta(hours=24), 300),
            "7d": (timedelta(days=7), 3600),
            "30d": (timedelta(days=30), 21600),
            "90d": (timedelta(days=90), 86400),
        }
        delta, bucket_seconds = range_map.get(range_key, (timedelta(hours=24), 300))
        since = now - delta
        sql = text(
            """
            SELECT
                to_timestamp(
                    floor(extract(epoch from checked_at) / :bucket_s) * :bucket_s
                ) AS bucket,
                count(*) FILTER (
                    WHERE error_kind IS DISTINCT FROM 'internal_error' AND in_maintenance = false
                ) AS total_count,
                count(*) FILTER (
                    WHERE
                        success = true
                        AND error_kind IS DISTINCT FROM 'internal_error'
                        AND in_maintenance = false
                ) AS success_count,
                round(avg(response_time_ms) FILTER (WHERE success = true))::int AS avg_ms,
                round(percentile_cont(0.5) WITHIN GROUP (ORDER BY response_time_ms)
                    FILTER (WHERE success = true))::int AS p50_ms,
                round(percentile_cont(0.95) WITHIN GROUP (ORDER BY response_time_ms)
                    FILTER (WHERE success = true))::int AS p95_ms
            FROM check_results
            WHERE monitor_id = :monitor_id
              AND checked_at >= :since
              AND (CAST(:region AS varchar) IS NULL OR region = :region)
            GROUP BY 1
            ORDER BY 1 ASC
            """
        )
        params: dict[str, Any] = {
            "monitor_id": monitor_id,
            "since": since,
            "bucket_s": bucket_seconds,
            "region": region,
        }
        rows = db.execute(sql, params).all()
        points = [
            MetricPointRead(
                t=row[0],
                total_count=int(row[1] or 0),
                success_count=int(row[2] or 0),
                avg_ms=row[3],
                p50_ms=row[4],
                p95_ms=row[5],
            )
            for row in rows
        ]
        uptime = compute_uptime_pct(
            db, monitor_id=monitor_id, since=since, until=now, region=region
        )
        return bucket_seconds, points, uptime

    days_map = {"7d": (7, 3600), "30d": (30, 21600), "90d": (90, 86400)}
    days, bucket_seconds = days_map.get(range_key, (7, 3600))
    since = now - timedelta(days=days)

    sql = text(
        """
        SELECT
            to_timestamp(floor(extract(epoch from bucket_start) / :bucket_s) * :bucket_s) AS bucket,
            sum(total_count)::int AS total_count,
            sum(success_count)::int AS success_count,
            CASE WHEN sum(success_count) > 0
                THEN round(sum(coalesce(avg_ms, 0) * success_count)::numeric
                     / sum(success_count))::int
                ELSE NULL END AS avg_ms,
            max(p50_ms)::int AS p50_ms,
            max(p95_ms)::int AS p95_ms
        FROM check_rollups_hourly
        WHERE monitor_id = :monitor_id AND bucket_start >= :since
        GROUP BY 1
        ORDER BY 1 ASC
        """
    )
    rows = db.execute(
        sql, {"monitor_id": monitor_id, "since": since, "bucket_s": bucket_seconds}
    ).all()
    points = [
        MetricPointRead(
            t=row[0],
            total_count=int(row[1] or 0),
            success_count=int(row[2] or 0),
            avg_ms=row[3],
            p50_ms=row[4],
            p95_ms=row[5],
        )
        for row in rows
    ]
    total_all = sum(p.total_count for p in points)
    ok_all = sum(p.success_count for p in points)
    uptime = round((ok_all / total_all) * 100.0, 2) if total_all > 0 else None
    return bucket_seconds, points, uptime


def list_monitor_region_summaries(db: Session, monitor: Monitor) -> list[MonitorRegionSummaryRead]:
    """Return latest status and 24-hour uptime/latency stats broken down per probe region."""
    since = utcnow() - timedelta(hours=24)
    recent_rows = list(
        db.scalars(
            select(CheckResult)
            .where(CheckResult.monitor_id == monitor.id, CheckResult.checked_at >= since)
            .order_by(CheckResult.checked_at.desc(), CheckResult.id.desc())
        ).all()
    )

    ordered_regions: list[str] = list(dict.fromkeys(monitor.regions or ["us-east"]))
    for row in recent_rows:
        if row.region not in ordered_regions:
            ordered_regions.append(row.region)

    grouped: dict[str, list[CheckResult]] = {reg: [] for reg in ordered_regions}
    for row in recent_rows:
        grouped.setdefault(row.region, []).append(row)

    summaries: list[MonitorRegionSummaryRead] = []
    for reg in ordered_regions:
        samples = grouped.get(reg, [])
        latest = samples[0] if samples else None
        valid = [
            s
            for s in samples
            if s.error_kind != CheckErrorKind.INTERNAL_ERROR and not s.in_maintenance
        ]
        total = len(valid)
        ok_count = sum(1 for s in valid if s.success)
        latencies = [
            s.response_time_ms for s in valid if s.success and s.response_time_ms is not None
        ]
        summaries.append(
            MonitorRegionSummaryRead(
                region=reg,
                latest_checked_at=latest.checked_at if latest else None,
                latest_success=latest.success if latest else None,
                latest_status_code=latest.status_code if latest else None,
                latest_response_time_ms=latest.response_time_ms if latest else None,
                uptime_24h=round((ok_count / total) * 100.0, 2) if total > 0 else None,
                avg_response_ms_24h=round(sum(latencies) / len(latencies)) if latencies else None,
                total_checks_24h=total,
            )
        )
    return summaries


def derive_project_status(monitors: list[Monitor]) -> str:
    """Summarize aggregate project status from its monitors."""
    active = [m for m in monitors if m.status == MonitorStatus.ACTIVE]
    if not active:
        return "paused" if monitors else "unknown"
    states = {m.current_state for m in active}
    if MonitorState.DOWN in states:
        return "down"
    if MonitorState.DEGRADED in states:
        return "degraded"
    if MonitorState.UP in states:
        return "up"
    return "unknown"


def get_latest_ssl_check(db: Session, monitor_id: UUID) -> SslCheck | None:
    """Return the most recent TLS certificate inspection record for a monitor."""
    stmt = (
        select(SslCheck)
        .where(SslCheck.monitor_id == monitor_id)
        .order_by(SslCheck.checked_at.desc(), SslCheck.created_at.desc())
        .limit(1)
    )
    return db.scalar(stmt)


def list_expiring_ssl_for_org(
    db: Session,
    organization_id: UUID,
    *,
    days_threshold: int = 30,
) -> list[tuple[SslCheck, str, UUID]]:
    """Return latest expiring/invalid SSL checks across active HTTPS monitors in an org."""
    latest_subq = (
        select(
            SslCheck.monitor_id,
            func.max(SslCheck.checked_at).label("max_checked_at"),
        )
        .where(SslCheck.organization_id == organization_id)
        .group_by(SslCheck.monitor_id)
        .subquery()
    )
    stmt = (
        select(SslCheck, Monitor.name, Monitor.project_id)
        .join(
            latest_subq,
            (SslCheck.monitor_id == latest_subq.c.monitor_id)
            & (SslCheck.checked_at == latest_subq.c.max_checked_at),
        )
        .join(Monitor, Monitor.id == SslCheck.monitor_id)
        .where(
            Monitor.organization_id == organization_id,
            Monitor.deleted_at.is_(None),
            Monitor.status == MonitorStatus.ACTIVE,
            (SslCheck.is_valid.is_(False)) | (SslCheck.days_remaining <= days_threshold),
        )
        .order_by(SslCheck.is_valid.asc(), SslCheck.days_remaining.asc())
    )
    return [(row[0], row[1], row[2]) for row in db.execute(stmt).all()]
