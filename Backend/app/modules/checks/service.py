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
from sqlalchemy import String, cast, column, func, select, table, text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import after_commit, set_rls_context
from app.core.errors import BlockedTargetError, NotFoundError, ValidationFailedError
from app.core.http_client import safe_target_client
from app.core.netguard import resolve_and_check
from app.core.redaction import redact_text
from app.core.time import format_iso_utc, utcnow
from app.modules.checks import queries as check_queries
from app.modules.checks.assertions import evaluate_assertions, parse_expected_status_codes
from app.modules.checks.enums import CheckErrorKind
from app.modules.checks.models import CheckResult, SslCheck
from app.modules.checks.schemas import (
    CheckResultRead,
    CheckTimingsRead,
    DeploymentMarkerRead,
    MonitorMetricsRead,
    MonitorRegionSummaryRead,
    SslCheckRead,
)
from app.modules.checks.ssl import (
    classify_ssl_expiry_severity,
    determine_ssl_threshold_to_notify,
    inspect_tls_certificate,
)
from app.modules.checks.state import apply_check_outcome
from app.modules.incidents import queries as incident_queries
from app.modules.incidents import service as incidents_service
from app.modules.incidents.enums import IncidentSeverity, IncidentStatus, IncidentType
from app.modules.incidents.models import Incident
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
    PublicIncidentRead,
    PublicMonitorStatusRead,
    PublicProjectStatusRead,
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
    """Claim due active monitors via FOR UPDATE SKIP LOCKED and enqueue regional checks."""
    total_dispatched = 0
    for _ in range(10):
        now = utcnow()
        rows = db.execute(
            text(
                """
                SELECT id, next_check_at, interval_seconds, regions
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

        to_enqueue: list[tuple[str, str, str]] = []
        for monitor_id, scheduled_at, interval_s, regions in rows:
            next_due = scheduled_at + timedelta(seconds=int(interval_s))
            if next_due <= now:
                next_due = now + timedelta(seconds=int(interval_s))
            db.execute(
                text("UPDATE monitors SET next_check_at = :next_due WHERE id = :id"),
                {"next_due": next_due, "id": monitor_id},
            )
            region_list = [str(r) for r in (regions or ["us-east"])] or ["us-east"]
            for reg in region_list:
                to_enqueue.append((str(monitor_id), scheduled_at.isoformat(), reg))

        db.commit()
        for mid, sched_iso, reg in to_enqueue:
            queue_name = "checks" if reg == "us-east" else f"checks.{reg}"
            celery_app.send_task(
                "checks.run_check",
                args=[mid, sched_iso, 1, reg],
                queue=queue_name,
            )
        total_dispatched += len(to_enqueue)

        if len(rows) < 500:
            break

    return total_dispatched


def run_check(
    db: Session,
    monitor_id: UUID,
    scheduled_at: datetime,
    attempt: int = 1,
    *,
    region: str | None = None,
) -> None:
    """Execute a scheduled monitor check for a worker region, persist result, and update state."""
    monitor = db.get(Monitor, monitor_id)
    if monitor is None or monitor.deleted_at is not None or monitor.status != MonitorStatus.ACTIVE:
        return

    settings = get_settings()
    resolved_region = (region or settings.check_worker_region).strip() or "us-east"

    now = utcnow()
    if (now - scheduled_at).total_seconds() > monitor.interval_seconds:
        logger.warning(
            "checks.late",
            monitor_id=str(monitor.id),
            organization_id=str(monitor.organization_id),
            region=resolved_region,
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

    in_maint = project_queries.is_monitor_in_maintenance(
        db,
        project_id=monitor.project_id,
        monitor_id=monitor.id,
        at=outcome.checked_at,
    )

    db.add(
        CheckResult(
            checked_at=outcome.checked_at,
            monitor_id=monitor.id,
            organization_id=monitor.organization_id,
            scheduled_at=scheduled_at,
            region=resolved_region,
            attempt=attempt,
            in_maintenance=in_maint,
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

    if in_maint:
        monitor.last_checked_at = outcome.checked_at
        db.flush()
        return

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

    monitor_dedup = f"monitor_down:{monitor.id}"
    if transition.incident_action in ("open", "append_failure"):
        reason_parts: list[str] = []
        if outcome.status_code is not None:
            reason_parts.append(f"HTTP {outcome.status_code}")
        if outcome.error_kind is not None:
            reason_parts.append(outcome.error_kind.value)
        if outcome.error_message:
            reason_parts.append(outcome.error_message)
        summary_text = (
            ": ".join(reason_parts) if reason_parts else f"Monitor '{monitor.name}' failed check."
        )
        suspected_dep_id: UUID | None = None
        if transition.incident_action == "open":
            dep_tbl = table(
                "deployments",
                column("id"),
                column("project_id"),
                column("status"),
                column("finished_at"),
            )
            recent_since = outcome.checked_at - timedelta(hours=2)
            suspected_row = db.execute(
                select(dep_tbl.c.id)
                .where(
                    dep_tbl.c.project_id == monitor.project_id,
                    cast(dep_tbl.c.status, String) == "success",
                    dep_tbl.c.finished_at.is_not(None),
                    dep_tbl.c.finished_at >= recent_since,
                    dep_tbl.c.finished_at <= outcome.checked_at,
                )
                .order_by(dep_tbl.c.finished_at.desc())
                .limit(1)
            ).first()
            if suspected_row is not None and isinstance(suspected_row[0], UUID):
                suspected_dep_id = suspected_row[0]

        incidents_service.open_or_update(
            db,
            organization_id=monitor.organization_id,
            project_id=monitor.project_id,
            monitor_id=monitor.id,
            deployment_id=suspected_dep_id,
            incident_type=IncidentType.MONITOR_DOWN,
            severity=IncidentSeverity.CRITICAL,
            title=f"{monitor.name} is down",
            summary=summary_text,
            dedup_key=monitor_dedup,
            monitor_name=monitor.name,
            event_data={
                "status_code": outcome.status_code,
                "error_kind": outcome.error_kind.value if outcome.error_kind else None,
                "response_time_ms": outcome.response_time_ms,
                "consecutive_failures": transition.consecutive_failures,
            },
        )
    elif transition.incident_action == "resolve":
        incidents_service.resolve_auto(
            db,
            dedup_key=monitor_dedup,
            monitor_name=monitor.name,
            reason=(
                f"{monitor.name} recovered after "
                f"{transition.consecutive_successes} consecutive successful checks."
            ),
            event_data={"response_time_ms": outcome.response_time_ms},
        )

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


def dispatch_ssl_due(db: Session) -> int:
    """Enqueue SSL certificate checks for active HTTPS monitors due for hourly inspection."""
    cutoff = utcnow() - timedelta(minutes=55)
    latest_subq = (
        select(
            SslCheck.monitor_id,
            func.max(SslCheck.checked_at).label("last_ssl_at"),
        )
        .group_by(SslCheck.monitor_id)
        .subquery()
    )
    stmt = (
        select(Monitor.id)
        .join(Project, Project.id == Monitor.project_id)
        .join(Organization, Organization.id == Monitor.organization_id)
        .outerjoin(latest_subq, latest_subq.c.monitor_id == Monitor.id)
        .where(
            Monitor.deleted_at.is_(None),
            Monitor.status == MonitorStatus.ACTIVE,
            Monitor.url.ilike("https://%"),
            Project.deleted_at.is_(None),
            Organization.deleted_at.is_(None),
            (latest_subq.c.last_ssl_at.is_(None)) | (latest_subq.c.last_ssl_at <= cutoff),
        )
        .order_by(Monitor.id.asc())
    )
    monitor_ids = list(db.scalars(stmt).all())
    for monitor_id in monitor_ids:
        celery_app.send_task("checks.run_ssl_check", args=[str(monitor_id)], queue="checks")
    return len(monitor_ids)


def run_ssl_check(db: Session, monitor_id: UUID) -> SslCheck | None:
    """Inspect TLS certificate for an HTTPS monitor and sync SSL incidents/alerts."""
    monitor = db.get(Monitor, monitor_id)
    if (
        monitor is None
        or monitor.deleted_at is not None
        or monitor.status != MonitorStatus.ACTIVE
        or not monitor.url.lower().startswith("https://")
    ):
        return None

    url = monitor.url
    db.commit()

    settings = get_settings()
    inspected = inspect_tls_certificate(
        url,
        allow_private=settings.check_allow_private_targets,
        timeout_s=10.0,
    )

    monitor = db.get(Monitor, monitor_id)
    if monitor is None or monitor.deleted_at is not None:
        return None

    previous = check_queries.get_latest_ssl_check(db, monitor.id)
    threshold_to_notify = determine_ssl_threshold_to_notify(
        is_valid=inspected.is_valid,
        days_remaining=inspected.days_remaining,
        serial_number=inspected.serial_number,
        previous_serial=previous.serial_number if previous else None,
        previous_last_threshold=previous.last_notified_threshold if previous else None,
    )
    if threshold_to_notify is not None:
        effective_threshold: int | None = threshold_to_notify
    elif (
        previous is not None
        and previous.serial_number is not None
        and previous.serial_number == inspected.serial_number
        and inspected.days_remaining is not None
        and inspected.days_remaining <= 30
    ):
        effective_threshold = previous.last_notified_threshold
    else:
        effective_threshold = None

    ssl_row = SslCheck(
        monitor_id=monitor.id,
        organization_id=monitor.organization_id,
        hostname=inspected.hostname,
        checked_at=inspected.checked_at,
        is_valid=inspected.is_valid,
        validation_error=inspected.validation_error,
        issuer=inspected.issuer,
        subject=inspected.subject,
        san=inspected.san,
        serial_number=inspected.serial_number,
        not_before=inspected.not_before,
        not_after=inspected.not_after,
        days_remaining=inspected.days_remaining,
        last_notified_threshold=effective_threshold,
    )
    db.add(ssl_row)
    db.flush()

    invalid_dedup = f"ssl_invalid:{monitor.id}"
    expiring_dedup = f"ssl_expiring:{monitor.id}"

    if not inspected.is_valid or (
        inspected.days_remaining is not None and inspected.days_remaining < 0
    ):
        incidents_service.open_or_update(
            db,
            organization_id=monitor.organization_id,
            project_id=monitor.project_id,
            monitor_id=monitor.id,
            incident_type=IncidentType.SSL_INVALID,
            severity=IncidentSeverity.CRITICAL,
            title=f"SSL certificate invalid for {inspected.hostname}",
            summary=inspected.validation_error or "TLS certificate validation failed or expired.",
            dedup_key=invalid_dedup,
            monitor_name=monitor.name,
            event_data={
                "hostname": inspected.hostname,
                "days_remaining": inspected.days_remaining,
                "validation_error": inspected.validation_error,
            },
        )
        return ssl_row

    incidents_service.resolve_auto(
        db,
        dedup_key=invalid_dedup,
        monitor_name=monitor.name,
        reason=f"TLS certificate for {inspected.hostname} is valid.",
    )

    if inspected.days_remaining is not None and inspected.days_remaining <= 30:
        sev_str = classify_ssl_expiry_severity(inspected.days_remaining)
        sev = IncidentSeverity(sev_str)
        inc, created_now = incidents_service.open_or_update(
            db,
            organization_id=monitor.organization_id,
            project_id=monitor.project_id,
            monitor_id=monitor.id,
            incident_type=IncidentType.SSL_EXPIRING,
            severity=sev,
            title=(
                f"SSL certificate expiring in {inspected.days_remaining}d for {inspected.hostname}"
            ),
            summary=(
                f"Certificate for {inspected.hostname} expires in "
                f"{inspected.days_remaining} day(s)"
                + (f" ({format_iso_utc(inspected.not_after)})." if inspected.not_after else ".")
            ),
            dedup_key=expiring_dedup,
            monitor_name=monitor.name,
            event_data={
                "hostname": inspected.hostname,
                "days_remaining": inspected.days_remaining,
                "serial_number": inspected.serial_number,
                "threshold": threshold_to_notify,
            },
            notify_event_type="ssl.expiring",
        )
        if not created_now and threshold_to_notify is not None:
            incidents_service.schedule_incident_notification(
                db,
                incident=inc,
                event_type="ssl.expiring",
                dedup_key=(
                    f"ssl.expiring:{monitor.id}:{inspected.serial_number or 'na'}:"
                    f"{threshold_to_notify}"
                ),
                monitor_name=monitor.name,
            )
    else:
        incidents_service.resolve_auto(
            db,
            dedup_key=expiring_dedup,
            monitor_name=monitor.name,
            reason=f"SSL certificate for {inspected.hostname} renewed and valid.",
        )

    return ssl_row


def get_latest_ssl(db: Session, monitor: Monitor) -> SslCheckRead | None:
    """Return latest TLS certificate inspection schema for a monitor, if recorded."""
    row = check_queries.get_latest_ssl_check(db, monitor.id)
    if row is None:
        return None
    return SslCheckRead(
        id=row.id,
        monitor_id=row.monitor_id,
        hostname=row.hostname,
        checked_at=row.checked_at,
        is_valid=row.is_valid,
        validation_error=row.validation_error,
        issuer=row.issuer,
        subject=row.subject,
        san=row.san,
        serial_number=row.serial_number,
        not_before=row.not_before,
        not_after=row.not_after,
        days_remaining=row.days_remaining,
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
                    count(*) FILTER (
                        WHERE cr.error_kind IS DISTINCT FROM 'internal_error'
                        AND cr.in_maintenance = false
                    )::int,
                    count(*) FILTER (
                        WHERE
                            cr.success = true
                            AND cr.error_kind IS DISTINCT FROM 'internal_error'
                            AND cr.in_maintenance = false
                    )::int,
                    round(
                        avg(cr.response_time_ms)
                        FILTER (WHERE cr.success = true AND cr.in_maintenance = false)
                    )::int,
                    round(
                        percentile_cont(0.5) WITHIN GROUP (ORDER BY cr.response_time_ms)
                        FILTER (WHERE cr.success = true AND cr.in_maintenance = false)
                    )::int,
                    round(
                        percentile_cont(0.95) WITHIN GROUP (ORDER BY cr.response_time_ms)
                        FILTER (WHERE cr.success = true AND cr.in_maintenance = false)
                    )::int,
                    round(
                        percentile_cont(0.99) WITHIN GROUP (ORDER BY cr.response_time_ms)
                        FILTER (WHERE cr.success = true AND cr.in_maintenance = false)
                    )::int,
                    min(cr.response_time_ms)
                    FILTER (WHERE cr.success = true AND cr.in_maintenance = false)::int,
                    max(cr.response_time_ms)
                    FILTER (WHERE cr.success = true AND cr.in_maintenance = false)::int,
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


def _list_deployment_markers(
    db: Session, *, project_id: UUID, range_key: str
) -> list[DeploymentMarkerRead]:
    now = utcnow()
    delta_map = {
        "24h": timedelta(hours=24),
        "7d": timedelta(days=7),
        "30d": timedelta(days=30),
        "90d": timedelta(days=90),
    }
    since = now - delta_map.get(range_key, timedelta(hours=24))
    dep_tbl = table(
        "deployments",
        column("id"),
        column("project_id"),
        column("status"),
        column("commit_sha"),
        column("commit_message"),
        column("commit_author"),
        column("finished_at"),
    )
    rows = db.execute(
        select(
            dep_tbl.c.id,
            dep_tbl.c.commit_sha,
            dep_tbl.c.commit_message,
            dep_tbl.c.commit_author,
            dep_tbl.c.finished_at,
        )
        .where(
            dep_tbl.c.project_id == project_id,
            dep_tbl.c.finished_at.is_not(None),
            dep_tbl.c.finished_at >= since,
        )
        .order_by(dep_tbl.c.finished_at.asc())
        .limit(50)
    ).all()
    markers: list[DeploymentMarkerRead] = []
    for row in rows:
        if row.finished_at is not None:
            markers.append(
                DeploymentMarkerRead(
                    id=row.id,
                    commit_sha=row.commit_sha,
                    commit_message=row.commit_message,
                    commit_author=row.commit_author,
                    finished_at=row.finished_at,
                )
            )
    return markers


def _list_deployments_for_summary(
    db: Session,
    *,
    organization_id: UUID | None = None,
    project_id: UUID | None = None,
    limit: int = 10,
) -> list[dict[str, Any]]:
    dep_tbl = table(
        "deployments",
        column("id"),
        column("organization_id"),
        column("project_id"),
        column("source"),
        column("external_id"),
        column("environment"),
        column("status"),
        column("commit_sha"),
        column("commit_message"),
        column("commit_author"),
        column("ref"),
        column("html_url"),
        column("started_at"),
        column("finished_at"),
    )
    sort_expr = func.coalesce(dep_tbl.c.finished_at, dep_tbl.c.started_at)
    stmt = select(dep_tbl)
    if project_id is not None:
        stmt = stmt.where(dep_tbl.c.project_id == project_id)
    if organization_id is not None:
        stmt = stmt.where(dep_tbl.c.organization_id == organization_id)
    stmt = stmt.order_by(sort_expr.desc()).limit(limit)

    rows = db.execute(stmt).mappings().all()
    items: list[dict[str, Any]] = []
    for row in rows:
        started_at = row["started_at"]
        finished_at = row["finished_at"]
        items.append(
            {
                "id": str(row["id"]),
                "project_id": str(row["project_id"]),
                "source": str(row["source"]),
                "external_id": str(row["external_id"]),
                "environment": str(row["environment"]),
                "status": str(row["status"]),
                "commit_sha": row["commit_sha"],
                "commit_message": row["commit_message"],
                "commit_author": row["commit_author"],
                "ref": row["ref"],
                "html_url": row["html_url"],
                "started_at": format_iso_utc(started_at)
                if isinstance(started_at, datetime)
                else None,
                "finished_at": format_iso_utc(finished_at)
                if isinstance(finished_at, datetime)
                else None,
            }
        )
    return items


def get_metrics(
    db: Session, monitor: Monitor, *, range_key: str, region: str | None = None
) -> MonitorMetricsRead:
    """Return time-series latency and uptime metrics for a monitor."""
    bucket_seconds, points, uptime_pct = check_queries.get_monitor_metrics(
        db, monitor_id=monitor.id, range_key=range_key, region=region
    )
    markers = _list_deployment_markers(db, project_id=monitor.project_id, range_key=range_key)
    return MonitorMetricsRead(
        bucket_seconds=bucket_seconds,
        points=points,
        uptime_pct=uptime_pct,
        deployments=markers,
    )


def get_monitor_regions(db: Session, monitor: Monitor) -> list[MonitorRegionSummaryRead]:
    """Return per-region status, latest probe result, and 24-hour uptime/latency stats."""
    return check_queries.list_monitor_region_summaries(db, monitor)


def get_project_summary_live(
    db: Session, project: Project, *, tz: str = "UTC"
) -> ProjectSummaryRead:
    """Return live project summary aggregating monitor status, uptime, and 90-day bars."""
    monitors = monitors_service.list_monitors_for_project(db, project.id)
    monitor_ids = [m.id for m in monitors]
    h24, d7, d30 = check_queries.compute_project_uptime_windows(db, monitor_ids=monitor_ids)
    days = check_queries.get_90d_uptime_days(db, monitor_ids=monitor_ids, tz_name=tz)

    open_incident_count = int(
        db.scalar(
            select(func.count())
            .select_from(Incident)
            .where(
                Incident.project_id == project.id,
                Incident.status != IncidentStatus.RESOLVED,
            )
        )
        or 0
    )

    latest_deps = _list_deployments_for_summary(db, project_id=project.id, limit=1)
    return ProjectSummaryRead(
        status=check_queries.derive_project_status(monitors),
        uptime=ProjectUptimeRead(h24=h24, d7=d7, d30=d30),
        uptime_days=days,  # type: ignore[arg-type]
        monitors=[monitors_service.to_monitor_read(m).model_dump() for m in monitors],
        latest_deployment=latest_deps[0] if latest_deps else None,
        open_incident_count=open_incident_count,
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

        project_latest_deps = _list_deployments_for_summary(db, project_id=project.id, limit=1)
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
                last_deployment=project_latest_deps[0] if project_latest_deps else None,
            )
        )

    project_name_map = {p.id: p.name for p in projects}
    recent_deployments_list = _list_deployments_for_summary(db, organization_id=org.id, limit=10)
    for item in recent_deployments_list:
        pid = UUID(item["project_id"])
        item["project_name"] = project_name_map.get(pid)

    open_incident_rows = [
        inc
        for inc in incident_queries.list_incidents(db, organization_id=org.id, limit=50)
        if inc.status != IncidentStatus.RESOLVED
    ]
    open_incidents_serialized = [
        item.model_dump()
        for item in incidents_service.serialize_incidents(db, open_incident_rows[:10])
    ]
    expiring_ssl_rows = check_queries.list_expiring_ssl_for_org(db, org.id)
    ssl_expiring_list = [
        {
            "monitor_id": str(ssl_row.monitor_id),
            "monitor_name": mon_name,
            "project_id": str(proj_id),
            "hostname": ssl_row.hostname,
            "is_valid": ssl_row.is_valid,
            "days_remaining": ssl_row.days_remaining,
            "not_after": format_iso_utc(ssl_row.not_after) if ssl_row.not_after else None,
            "validation_error": ssl_row.validation_error,
        }
        for ssl_row, mon_name, proj_id in expiring_ssl_rows[:10]
    ]

    avg_resp = int(sum(avg_samples) / len(avg_samples)) if avg_samples else None
    return OrganizationOverviewRead(
        projects=project_rows,
        open_incidents=open_incidents_serialized,
        recent_deployments=recent_deployments_list,
        ssl_expiring=ssl_expiring_list,
        kpis=OverviewKpisRead(
            projects_total=len(project_rows),
            projects_operational=operational,
            open_incidents=len(open_incident_rows),
            avg_response_ms_24h=avg_resp,
            ssl_expiring_count=len(expiring_ssl_rows),
        ),
    )


def resolve_public_status_project(db: Session, slug: str) -> Project:
    """Resolve an active, publicly enabled Project by slug with tenant RLS binding."""
    clean_slug = slug.strip().lower()
    if not clean_slug:
        raise NotFoundError("Status page not found.")

    bind = getattr(db, "get_bind", None)
    engine_or_conn = bind() if bind is not None else None
    if engine_or_conn is not None and engine_or_conn.dialect.name == "postgresql":
        row = db.execute(
            text(
                "SELECT project_id, organization_id "
                "FROM public.app_resolve_public_status_org(:slug)"
            ),
            {"slug": clean_slug},
        ).first()
        if row is None:
            raise NotFoundError("Status page not found.")
        set_rls_context(db, organization_id=row.organization_id)
        project = db.scalar(
            select(Project).where(
                Project.id == row.project_id,
                Project.deleted_at.is_(None),
                Project.public_status_enabled.is_(True),
            )
        )
    else:
        project = db.scalar(
            select(Project).where(
                Project.public_status_slug == clean_slug,
                Project.public_status_enabled.is_(True),
                Project.deleted_at.is_(None),
            )
        )

    if project is None:
        raise NotFoundError("Status page not found.")
    return project


def get_public_project_status_live(
    db: Session, *, slug: str, tz: str = "UTC"
) -> PublicProjectStatusRead:
    """Build sanitized public status summary without leaking monitor URLs or internal data."""
    project = resolve_public_status_project(db, slug)
    monitors = monitors_service.list_monitors_for_project(db, project.id)
    monitor_ids = [m.id for m in monitors]
    h24, d7, d30 = check_queries.compute_project_uptime_windows(db, monitor_ids=monitor_ids)
    days = check_queries.get_90d_uptime_days(db, monitor_ids=monitor_ids, tz_name=tz)

    now = utcnow()
    cutoff = now - timedelta(days=14)
    incidents = list(
        db.scalars(
            select(Incident)
            .where(
                Incident.project_id == project.id,
                (Incident.status != IncidentStatus.RESOLVED) | (Incident.opened_at >= cutoff),
            )
            .order_by(Incident.opened_at.desc())
            .limit(20)
        ).all()
    )

    return PublicProjectStatusRead(
        slug=project.public_status_slug or project.slug,
        title=project.public_status_title or project.name,
        description=project.public_status_description or project.description,
        environment=project.environment,
        status=check_queries.derive_project_status(monitors),
        uptime=ProjectUptimeRead(h24=h24, d7=d7, d30=d30),
        uptime_days=days,  # type: ignore[arg-type]
        monitors=[
            PublicMonitorStatusRead(
                id=m.id,
                name=m.name,
                type=m.type.value,
                current_state=m.current_state.value,
            )
            for m in monitors
        ],
        recent_incidents=[
            PublicIncidentRead(
                id=inc.id,
                title=inc.title,
                severity=inc.severity.value,
                status=inc.status.value,
                opened_at=inc.opened_at,
                resolved_at=inc.resolved_at,
            )
            for inc in incidents
        ],
        generated_at=now,
    )
