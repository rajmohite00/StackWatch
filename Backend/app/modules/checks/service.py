"""Synthetic check execution, dispatching, rollups, and live dashboard aggregation."""

from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any
from urllib.parse import urljoin
from uuid import UUID

import httpx
import structlog
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import after_commit
from app.core.errors import BlockedTargetError, ValidationFailedError
from app.core.http_client import safe_target_client
from app.core.netguard import resolve_and_check
from app.core.redaction import redact_text
from app.core.time import utcnow
from app.modules.checks import queries as check_queries
from app.modules.checks.assertions import evaluate_assertions, parse_expected_status_codes
from app.modules.checks.enums import CheckErrorKind
from app.modules.checks.models import CheckResult
from app.modules.checks.schemas import (
    CheckResultRead,
    CheckTimingsRead,
    MonitorMetricsRead,
)
from app.modules.checks.state import apply_check_outcome
from app.modules.monitors import service as monitors_service
from app.modules.monitors.enums import HttpMethod, MonitorStatus
from app.modules.monitors.models import Monitor
from app.modules.monitors.schemas import MonitorCreate
from app.modules.organizations.models import Organization
from app.modules.projects import queries as project_queries
from app.modules.projects.models import Project
from app.modules.projects.schemas import (
    OrganizationOverviewRead,
    OverviewKpisRead,
    ProjectStatusSummaryRead,
    ProjectSummaryRead,
    ProjectUptimeRead,
)
from app.workers.celery_app import celery_app

logger = structlog.get_logger(__name__)

MAX_REDIRECTS = 5
MAX_BODY_BYTES = 1_048_576  # 1 MB
MAX_SNIPPET_BYTES = 2048
_BODY_ASSERTION_TYPES = frozenset(
    {"body_contains", "body_not_contains", "json_path_exists", "json_path_equals"}
)
_TEXT_CONTENT_PREFIXES = ("text/", "application/json", "application/xml", "application/javascript")


@dataclass(slots=True)
class ExecutedCheck:
    """In-memory outcome of one HTTP check execution."""

    checked_at: datetime
    success: bool
    status_code: int | None
    response_time_ms: int | None
    dns_ms: int | None
    connect_ms: int | None
    tls_ms: int | None
    ttfb_ms: int | None
    response_size_bytes: int | None
    resolved_ip: str | None
    error_kind: CheckErrorKind | None
    error_message: str | None
    assertion_failures: list[dict[str, Any]] | None
    response_snippet: str | None


def _needs_body(assertions: list[dict[str, Any]]) -> bool:
    return any(str(a.get("type", "")) in _BODY_ASSERTION_TYPES for a in assertions)


def _is_text_content(content_type: str | None) -> bool:
    if not content_type:
        return True
    lower = content_type.split(";", 1)[0].strip().lower()
    return (
        lower.startswith(_TEXT_CONTENT_PREFIXES)
        or lower.endswith("+json")
        or lower.endswith("+xml")
    )


def _extract_snippet(raw_bytes: bytes, content_type: str | None) -> str | None:
    if not raw_bytes:
        return None
    if not _is_text_content(content_type):
        return f"[binary content, {len(raw_bytes)} bytes]"
    text_sample = raw_bytes[:MAX_SNIPPET_BYTES].decode("utf-8", errors="replace")
    return redact_text(text_sample)


def execute_http_check(
    *,
    url: str,
    method: HttpMethod,
    headers: list[dict[str, str]],
    body: str | None,
    expected_status_codes: str,
    assertions: list[dict[str, Any]],
    timeout_ms: int,
    follow_redirects: bool,
    allow_private: bool,
    user_agent: str,
) -> ExecutedCheck:
    """Execute an SSRF-guarded HTTP/API check with pinned IP, timings, and assertions."""
    expected_codes = parse_expected_status_codes(expected_status_codes)
    requires_body = _needs_body(assertions)
    deadline_s = timeout_ms / 1000.0
    overall_start = time.perf_counter()

    current_url = url
    resolved_ip: str | None = None
    dns_ms_total = 0

    try:
        for hop in range(MAX_REDIRECTS + 1):
            remaining = deadline_s - (time.perf_counter() - overall_start)
            if remaining <= 0:
                return ExecutedCheck(
                    checked_at=utcnow(),
                    success=False,
                    status_code=None,
                    response_time_ms=int((time.perf_counter() - overall_start) * 1000),
                    dns_ms=dns_ms_total or None,
                    connect_ms=None,
                    tls_ms=None,
                    ttfb_ms=None,
                    response_size_bytes=None,
                    resolved_ip=resolved_ip,
                    error_kind=CheckErrorKind.TIMEOUT,
                    error_message="Check exceeded total timeout budget.",
                    assertion_failures=None,
                    response_snippet=None,
                )

            dns_start = time.perf_counter()
            resolved = resolve_and_check(
                current_url,
                allow_private=allow_private,
                dns_timeout_s=min(3.0, remaining),
            )
            dns_ms_total += int((time.perf_counter() - dns_start) * 1000)
            resolved_ip = resolved.pinned_ip

            req_headers: dict[str, str] = {
                "User-Agent": user_agent,
                "Accept-Encoding": "gzip",
            }
            for item in headers:
                if item.get("name"):
                    req_headers[item["name"]] = item.get("value", "")

            remaining_after_dns = max(0.05, deadline_s - (time.perf_counter() - overall_start))
            req_start = time.perf_counter()
            with (
                safe_target_client(resolved, timeout_s=remaining_after_dns) as client,
                client.stream(
                    method.value,
                    current_url,
                    headers=req_headers,
                    content=body.encode("utf-8") if body is not None and hop == 0 else None,
                ) as resp,
            ):
                ttfb_ms = int((time.perf_counter() - req_start) * 1000)

                if follow_redirects and resp.status_code in (301, 302, 303, 307, 308):
                    location = resp.headers.get("Location")
                    if not location:
                        break
                    if hop >= MAX_REDIRECTS:
                        return ExecutedCheck(
                            checked_at=utcnow(),
                            success=False,
                            status_code=resp.status_code,
                            response_time_ms=int((time.perf_counter() - overall_start) * 1000),
                            dns_ms=dns_ms_total,
                            connect_ms=None,
                            tls_ms=None,
                            ttfb_ms=ttfb_ms,
                            response_size_bytes=0,
                            resolved_ip=resolved_ip,
                            error_kind=CheckErrorKind.TOO_MANY_REDIRECTS,
                            error_message="Exceeded maximum of 5 redirects.",
                            assertion_failures=None,
                            response_snippet=None,
                        )
                    current_url = urljoin(current_url, location)
                    continue

                chunks: list[bytes] = []
                total_bytes = 0
                truncated = False
                if method != HttpMethod.HEAD:
                    for chunk in resp.iter_bytes():
                        if (time.perf_counter() - overall_start) > deadline_s:
                            raise httpx.ReadTimeout("Total deadline exceeded while reading body.")
                        next_total = total_bytes + len(chunk)
                        if next_total > MAX_BODY_BYTES:
                            allowed = MAX_BODY_BYTES - total_bytes
                            if allowed > 0:
                                chunks.append(chunk[:allowed])
                            total_bytes = MAX_BODY_BYTES + 1
                            truncated = True
                            break
                        chunks.append(chunk)
                        total_bytes = next_total

                raw_body = b"".join(chunks)
                total_ms = int((time.perf_counter() - overall_start) * 1000)
                content_type = resp.headers.get("Content-Type")

                if truncated and requires_body:
                    return ExecutedCheck(
                        checked_at=utcnow(),
                        success=False,
                        status_code=resp.status_code,
                        response_time_ms=total_ms,
                        dns_ms=dns_ms_total,
                        connect_ms=None,
                        tls_ms=None,
                        ttfb_ms=ttfb_ms,
                        response_size_bytes=total_bytes,
                        resolved_ip=resolved_ip,
                        error_kind=CheckErrorKind.RESPONSE_TOO_LARGE,
                        error_message=(
                            "Response body exceeded 1 MB limit required for assertions."
                        ),
                        assertion_failures=None,
                        response_snippet=_extract_snippet(raw_body, content_type),
                    )

                if resp.status_code not in expected_codes:
                    return ExecutedCheck(
                        checked_at=utcnow(),
                        success=False,
                        status_code=resp.status_code,
                        response_time_ms=total_ms,
                        dns_ms=dns_ms_total,
                        connect_ms=None,
                        tls_ms=None,
                        ttfb_ms=ttfb_ms,
                        response_size_bytes=len(raw_body),
                        resolved_ip=resolved_ip,
                        error_kind=CheckErrorKind.HTTP_STATUS,
                        error_message=f"Unexpected status code {resp.status_code}.",
                        assertion_failures=None,
                        response_snippet=_extract_snippet(raw_body, content_type),
                    )

                body_text = (
                    raw_body.decode("utf-8", errors="replace")
                    if _is_text_content(content_type)
                    else None
                )
                failures = evaluate_assertions(
                    assertions,
                    headers=dict(resp.headers),
                    body_text=body_text,
                    response_time_ms=total_ms,
                )
                if failures:
                    return ExecutedCheck(
                        checked_at=utcnow(),
                        success=False,
                        status_code=resp.status_code,
                        response_time_ms=total_ms,
                        dns_ms=dns_ms_total,
                        connect_ms=None,
                        tls_ms=None,
                        ttfb_ms=ttfb_ms,
                        response_size_bytes=len(raw_body),
                        resolved_ip=resolved_ip,
                        error_kind=CheckErrorKind.ASSERTION_FAILED,
                        error_message="One or more assertions failed.",
                        assertion_failures=failures,
                        response_snippet=_extract_snippet(raw_body, content_type),
                    )

                return ExecutedCheck(
                    checked_at=utcnow(),
                    success=True,
                    status_code=resp.status_code,
                    response_time_ms=total_ms,
                    dns_ms=dns_ms_total,
                    connect_ms=None,
                    tls_ms=None,
                    ttfb_ms=ttfb_ms,
                    response_size_bytes=len(raw_body),
                    resolved_ip=resolved_ip,
                    error_kind=None,
                    error_message=None,
                    assertion_failures=None,
                    response_snippet=None,
                )
    except (BlockedTargetError, ValidationFailedError) as exc:
        return ExecutedCheck(
            checked_at=utcnow(),
            success=False,
            status_code=None,
            response_time_ms=int((time.perf_counter() - overall_start) * 1000),
            dns_ms=dns_ms_total or None,
            connect_ms=None,
            tls_ms=None,
            ttfb_ms=None,
            response_size_bytes=None,
            resolved_ip=resolved_ip,
            error_kind=CheckErrorKind.BLOCKED_TARGET,
            error_message=exc.message[:500],
            assertion_failures=None,
            response_snippet=None,
        )
    except (TimeoutError, httpx.TimeoutException):
        return ExecutedCheck(
            checked_at=utcnow(),
            success=False,
            status_code=None,
            response_time_ms=int((time.perf_counter() - overall_start) * 1000),
            dns_ms=dns_ms_total or None,
            connect_ms=None,
            tls_ms=None,
            ttfb_ms=None,
            response_size_bytes=None,
            resolved_ip=resolved_ip,
            error_kind=CheckErrorKind.TIMEOUT,
            error_message="Request timed out.",
            assertion_failures=None,
            response_snippet=None,
        )
    except httpx.ConnectError as exc:
        err_str = str(exc)
        if "CERTIFICATE_VERIFY_FAILED" in err_str or "SSL" in err_str or "TLS" in err_str:
            kind = CheckErrorKind.TLS_ERROR
        elif "Connection refused" in err_str or "10061" in err_str or "ECONNREFUSED" in err_str:
            kind = CheckErrorKind.CONNECTION_REFUSED
        else:
            kind = CheckErrorKind.CONNECTION_ERROR
        return ExecutedCheck(
            checked_at=utcnow(),
            success=False,
            status_code=None,
            response_time_ms=int((time.perf_counter() - overall_start) * 1000),
            dns_ms=dns_ms_total or None,
            connect_ms=None,
            tls_ms=None,
            ttfb_ms=None,
            response_size_bytes=None,
            resolved_ip=resolved_ip,
            error_kind=kind,
            error_message=redact_text(err_str)[:500],
            assertion_failures=None,
            response_snippet=None,
        )
    except OSError as exc:
        return ExecutedCheck(
            checked_at=utcnow(),
            success=False,
            status_code=None,
            response_time_ms=int((time.perf_counter() - overall_start) * 1000),
            dns_ms=dns_ms_total or None,
            connect_ms=None,
            tls_ms=None,
            ttfb_ms=None,
            response_size_bytes=None,
            resolved_ip=resolved_ip,
            error_kind=CheckErrorKind.DNS_FAILURE,
            error_message=redact_text(str(exc))[:500],
            assertion_failures=None,
            response_snippet=None,
        )
    except httpx.HTTPError as exc:
        return ExecutedCheck(
            checked_at=utcnow(),
            success=False,
            status_code=None,
            response_time_ms=int((time.perf_counter() - overall_start) * 1000),
            dns_ms=dns_ms_total or None,
            connect_ms=None,
            tls_ms=None,
            ttfb_ms=None,
            response_size_bytes=None,
            resolved_ip=resolved_ip,
            error_kind=CheckErrorKind.CONNECTION_ERROR,
            error_message=redact_text(str(exc))[:500],
            assertion_failures=None,
            response_snippet=None,
        )

    return ExecutedCheck(
        checked_at=utcnow(),
        success=False,
        status_code=None,
        response_time_ms=int((time.perf_counter() - overall_start) * 1000),
        dns_ms=dns_ms_total or None,
        connect_ms=None,
        tls_ms=None,
        ttfb_ms=None,
        response_size_bytes=None,
        resolved_ip=resolved_ip,
        error_kind=CheckErrorKind.INTERNAL_ERROR,
        error_message="Unexpected redirect termination.",
        assertion_failures=None,
        response_snippet=None,
    )


def test_configuration(data: MonitorCreate) -> CheckResultRead:
    """Run a one-off synchronous test check (capped at 15 s) without storing anything."""
    settings = get_settings()
    outcome = execute_http_check(
        url=data.url.strip(),
        method=data.method,
        headers=[{"name": h.name, "value": h.value or ""} for h in data.headers],
        body=data.body,
        expected_status_codes=data.expected_status_codes or "200-399",
        assertions=[a.model_dump(exclude_none=True) for a in data.assertions],
        timeout_ms=min(data.timeout_ms, 15000),
        follow_redirects=data.follow_redirects,
        allow_private=settings.check_allow_private_targets,
        user_agent=settings.check_user_agent,
    )
    return CheckResultRead(
        id=0,
        checked_at=outcome.checked_at,
        attempt=1,
        success=outcome.success,
        status_code=outcome.status_code,
        response_time_ms=outcome.response_time_ms,
        timings=CheckTimingsRead(
            dns_ms=outcome.dns_ms,
            connect_ms=outcome.connect_ms,
            tls_ms=outcome.tls_ms,
            ttfb_ms=outcome.ttfb_ms,
        ),
        response_size_bytes=outcome.response_size_bytes,
        error_kind=outcome.error_kind,
        error_message=outcome.error_message,
        assertion_failures=outcome.assertion_failures,
        response_snippet=outcome.response_snippet,
    )


def dispatch_due_checks(db: Session) -> int:
    """Claim due active monitors via FOR UPDATE SKIP LOCKED and enqueue checks.run_check."""
    total_dispatched = 0
    for _ in range(10):
        now = utcnow()
        rows = db.execute(
            text(
                """
                SELECT id, next_check_at, interval_seconds
                FROM monitors
                WHERE status = 'active' AND deleted_at IS NULL AND next_check_at <= :now
                ORDER BY next_check_at ASC
                LIMIT 500
                FOR UPDATE SKIP LOCKED
                """
            ),
            {"now": now},
        ).all()

        if not rows:
            break

        to_enqueue: list[tuple[str, str]] = []
        for monitor_id, scheduled_at, interval_s in rows:
            next_due = scheduled_at + timedelta(seconds=int(interval_s))
            if next_due <= now:
                next_due = now + timedelta(seconds=int(interval_s))
            db.execute(
                text("UPDATE monitors SET next_check_at = :next_due WHERE id = :id"),
                {"next_due": next_due, "id": monitor_id},
            )
            to_enqueue.append((str(monitor_id), scheduled_at.isoformat()))

        db.commit()
        for mid, sched_iso in to_enqueue:
            celery_app.send_task("checks.run_check", args=[mid, sched_iso, 1], queue="checks")
        total_dispatched += len(to_enqueue)

        if len(rows) < 500:
            break

    return total_dispatched


def run_check(db: Session, monitor_id: UUID, scheduled_at: datetime, attempt: int = 1) -> None:
    """Execute a scheduled monitor check, persist result, and update state."""
    monitor = db.get(Monitor, monitor_id)
    if monitor is None or monitor.deleted_at is not None or monitor.status != MonitorStatus.ACTIVE:
        return

    now = utcnow()
    if (now - scheduled_at).total_seconds() > monitor.interval_seconds:
        logger.warning(
            "checks.late",
            monitor_id=str(monitor.id),
            organization_id=str(monitor.organization_id),
            delay_seconds=round((now - scheduled_at).total_seconds(), 1),
        )

    url = monitor.url
    method = monitor.method
    headers = monitors_service.decrypt_monitor_headers(monitor)
    body = monitors_service.decrypt_monitor_body(monitor)
    expected_codes = monitor.expected_status_codes
    assertions = list(monitor.assertions)
    timeout_ms = monitor.timeout_ms
    follow_redirects = monitor.follow_redirects
    # Release DB connection/transaction before performing outbound network I/O
    db.commit()

    settings = get_settings()
    outcome = execute_http_check(
        url=url,
        method=method,
        headers=headers,
        body=body,
        expected_status_codes=expected_codes,
        assertions=assertions,
        timeout_ms=timeout_ms,
        follow_redirects=follow_redirects,
        allow_private=settings.check_allow_private_targets,
        user_agent=settings.check_user_agent,
    )

    monitor = db.get(Monitor, monitor_id)
    if monitor is None or monitor.deleted_at is not None:
        return

    db.add(
        CheckResult(
            checked_at=outcome.checked_at,
            monitor_id=monitor.id,
            organization_id=monitor.organization_id,
            scheduled_at=scheduled_at,
            attempt=attempt,
            success=outcome.success,
            status_code=outcome.status_code,
            response_time_ms=outcome.response_time_ms,
            dns_ms=outcome.dns_ms,
            connect_ms=outcome.connect_ms,
            tls_ms=outcome.tls_ms,
            ttfb_ms=outcome.ttfb_ms,
            response_size_bytes=outcome.response_size_bytes,
            resolved_ip=outcome.resolved_ip,
            error_kind=outcome.error_kind,
            error_message=outcome.error_message,
            assertion_failures=outcome.assertion_failures,
            response_snippet=outcome.response_snippet,
        )
    )

    transition = apply_check_outcome(
        current_state=monitor.current_state,
        consecutive_failures=monitor.consecutive_failures,
        consecutive_successes=monitor.consecutive_successes,
        failure_threshold=monitor.failure_threshold,
        recovery_threshold=monitor.recovery_threshold,
        latency_threshold_ms=monitor.latency_threshold_ms,
        success=outcome.success,
        response_time_ms=outcome.response_time_ms,
        error_kind=outcome.error_kind,
    )

    monitor.last_checked_at = outcome.checked_at
    monitor.current_state = transition.next_state
    monitor.consecutive_failures = transition.consecutive_failures
    monitor.consecutive_successes = transition.consecutive_successes
    db.flush()

    if (
        transition.should_recheck
        and (monitor.next_check_at - outcome.checked_at).total_seconds() >= 30
    ):
        mid_str = str(monitor.id)
        sched_iso = scheduled_at.isoformat()
        next_attempt = attempt + 1
        after_commit(
            db,
            lambda: celery_app.send_task(
                "checks.run_check",
                args=[mid_str, sched_iso, next_attempt],
                queue="checks",
                countdown=20,
            ),
        )


def rollup_hour(db: Session, target_hour: datetime | None = None) -> int:
    """Roll up the previous two completed hours of check_results into check_rollups_hourly."""
    base = (target_hour or utcnow()).replace(minute=0, second=0, microsecond=0)
    upserted = 0
    for hours_back in (1, 2):
        bucket_start = base - timedelta(hours=hours_back)
        bucket_end = bucket_start + timedelta(hours=1)
        result = db.execute(
            text(
                """
                INSERT INTO check_rollups_hourly (
                    monitor_id, bucket_start, organization_id,
                    total_count, success_count,
                    avg_ms, p50_ms, p95_ms, p99_ms, min_ms, max_ms,
                    status_code_counts, error_kind_counts
                )
                SELECT
                    cr.monitor_id,
                    :bucket_start,
                    cr.organization_id,
                    count(*) FILTER (WHERE cr.error_kind IS DISTINCT FROM 'internal_error')::int,
                    count(*) FILTER (
                        WHERE cr.success = true AND cr.error_kind IS DISTINCT FROM 'internal_error'
                    )::int,
                    round(avg(cr.response_time_ms) FILTER (WHERE cr.success = true))::int,
                    round(percentile_cont(0.5) WITHIN GROUP (ORDER BY cr.response_time_ms)
                        FILTER (WHERE cr.success = true))::int,
                    round(percentile_cont(0.95) WITHIN GROUP (ORDER BY cr.response_time_ms)
                        FILTER (WHERE cr.success = true))::int,
                    round(percentile_cont(0.99) WITHIN GROUP (ORDER BY cr.response_time_ms)
                        FILTER (WHERE cr.success = true))::int,
                    min(cr.response_time_ms) FILTER (WHERE cr.success = true)::int,
                    max(cr.response_time_ms) FILTER (WHERE cr.success = true)::int,
                    '{}'::jsonb,
                    '{}'::jsonb
                FROM check_results cr
                WHERE cr.checked_at >= :bucket_start AND cr.checked_at < :bucket_end
                GROUP BY cr.monitor_id, cr.organization_id
                ON CONFLICT (monitor_id, bucket_start) DO UPDATE SET
                    total_count = EXCLUDED.total_count,
                    success_count = EXCLUDED.success_count,
                    avg_ms = EXCLUDED.avg_ms,
                    p50_ms = EXCLUDED.p50_ms,
                    p95_ms = EXCLUDED.p95_ms,
                    p99_ms = EXCLUDED.p99_ms,
                    min_ms = EXCLUDED.min_ms,
                    max_ms = EXCLUDED.max_ms
                """
            ),
            {"bucket_start": bucket_start, "bucket_end": bucket_end},
        )
        upserted += int(getattr(result, "rowcount", 0) or 0)
    return upserted


def get_metrics(db: Session, monitor: Monitor, *, range_key: str) -> MonitorMetricsRead:
    """Return time-series latency and uptime metrics for a monitor."""
    bucket_seconds, points, uptime_pct = check_queries.get_monitor_metrics(
        db, monitor_id=monitor.id, range_key=range_key
    )
    return MonitorMetricsRead(
        bucket_seconds=bucket_seconds,
        points=points,
        uptime_pct=uptime_pct,
        deployments=[],
    )


def get_project_summary_live(
    db: Session, project: Project, *, tz: str = "UTC"
) -> ProjectSummaryRead:
    """Return live project summary aggregating monitor status, uptime, and 90-day bars."""
    monitors = monitors_service.list_monitors_for_project(db, project.id)
    monitor_ids = [m.id for m in monitors]
    h24, d7, d30 = check_queries.compute_project_uptime_windows(db, monitor_ids=monitor_ids)
    days = check_queries.get_90d_uptime_days(db, monitor_ids=monitor_ids, tz_name=tz)

    return ProjectSummaryRead(
        status=check_queries.derive_project_status(monitors),
        uptime=ProjectUptimeRead(h24=h24, d7=d7, d30=d30),
        uptime_days=days,  # type: ignore[arg-type]
        monitors=[monitors_service.to_monitor_read(m).model_dump() for m in monitors],
        latest_deployment=None,
        open_incident_count=0,
    )


def get_organization_overview_live(db: Session, org: Organization) -> OrganizationOverviewRead:
    """Return live organization overview aggregating project health and KPIs."""
    projects = project_queries.list_projects_for_org(db, organization_id=org.id, limit=100)
    project_rows: list[ProjectStatusSummaryRead] = []
    operational = 0
    avg_samples: list[int] = []

    for project in projects:
        monitors = monitors_service.list_monitors_for_project(db, project.id)
        status_str = check_queries.derive_project_status(monitors)
        if status_str == "up":
            operational += 1

        monitor_ids = [m.id for m in monitors]
        _, _, d30 = check_queries.compute_project_uptime_windows(db, monitor_ids=monitor_ids)
        p95_24h: int | None = None
        sparkline: list[int] = []
        if monitor_ids:
            _, pts, _ = check_queries.get_monitor_metrics(
                db, monitor_id=monitor_ids[0], range_key="24h"
            )
            sparkline = [p.avg_ms for p in pts[-24:] if p.avg_ms is not None]
            p95_vals = [p.p95_ms for p in pts if p.p95_ms is not None]
            if p95_vals:
                p95_24h = p95_vals[-1]
                avg_samples.append(p95_24h)

        project_rows.append(
            ProjectStatusSummaryRead(
                id=project.id,
                name=project.name,
                slug=project.slug,
                environment=project.environment,
                status=status_str,
                uptime_30d=d30,
                p95_24h_ms=p95_24h,
                sparkline=sparkline,
            )
        )

    avg_resp = int(sum(avg_samples) / len(avg_samples)) if avg_samples else None
    return OrganizationOverviewRead(
        projects=project_rows,
        open_incidents=[],
        recent_deployments=[],
        ssl_expiring=[],
        kpis=OverviewKpisRead(
            projects_total=len(project_rows),
            projects_operational=operational,
            open_incidents=0,
            avg_response_ms_24h=avg_resp,
            ssl_expiring_count=0,
        ),
    )
