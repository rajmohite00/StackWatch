"""Monitor CRUD, encryption, masking, pause/resume, and limits service."""

from __future__ import annotations

import secrets
from datetime import timedelta
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.crypto import decrypt_json, decrypt_str, encrypt_json, encrypt_str
from app.core.errors import LimitReachedError, ValidationFailedError
from app.core.netguard import validate_url
from app.core.time import utcnow
from app.modules.audit import service as audit_service
from app.modules.audit.enums import ActorType
from app.modules.audit.schemas import AuditRequestContext
from app.modules.monitors import discovery as monitor_discovery
from app.modules.monitors.enums import HttpMethod, MonitorStatus, MonitorType
from app.modules.monitors.models import Monitor
from app.modules.monitors.schemas import (
    DiscoveredMonitorCandidate,
    MonitorAssertion,
    MonitorBulkCreateRequest,
    MonitorCreate,
    MonitorDiscoverRead,
    MonitorDiscoverRequest,
    MonitorHeaderInput,
    MonitorHeaderMasked,
    MonitorRead,
    MonitorUpdate,
)
from app.modules.organizations.models import Organization
from app.modules.projects.models import Project
from app.modules.users.models import User


def count_org_monitors(db: Session, organization_id: UUID) -> int:
    """Count active/paused (non-deleted) monitors in an organization."""
    stmt = (
        select(func.count())
        .select_from(Monitor)
        .where(Monitor.organization_id == organization_id, Monitor.deleted_at.is_(None))
    )
    return int(db.scalar(stmt) or 0)


def list_monitors_for_project(db: Session, project_id: UUID) -> list[Monitor]:
    """List non-deleted monitors belonging to a project."""
    stmt = (
        select(Monitor)
        .where(Monitor.project_id == project_id, Monitor.deleted_at.is_(None))
        .order_by(Monitor.created_at.asc())
    )
    return list(db.scalars(stmt).all())


def decrypt_monitor_headers(monitor: Monitor) -> list[dict[str, str]]:
    """Decrypt monitor headers into [{name, value}] for check execution only."""
    if not monitor.request_headers_encrypted:
        return []
    raw = decrypt_json(monitor.request_headers_encrypted)
    return [{"name": str(item["name"]), "value": str(item["value"])} for item in raw]


def decrypt_monitor_body(monitor: Monitor) -> str | None:
    """Decrypt monitor request body for check execution only."""
    if not monitor.request_body_encrypted:
        return None
    return decrypt_str(monitor.request_body_encrypted)


def to_monitor_read(monitor: Monitor) -> MonitorRead:
    """Serialize Monitor ORM model with masked header previews (never exposing values)."""
    masked_headers: list[MonitorHeaderMasked] = []
    if monitor.request_headers_encrypted:
        for h in decrypt_monitor_headers(monitor):
            masked_headers.append(MonitorHeaderMasked(name=h["name"]))

    return MonitorRead(
        id=monitor.id,
        project_id=monitor.project_id,
        name=monitor.name,
        type=monitor.type,
        url=monitor.url,
        method=monitor.method,
        headers=masked_headers,
        expected_status_codes=monitor.expected_status_codes,
        assertions=[MonitorAssertion.model_validate(a) for a in monitor.assertions],
        interval_seconds=monitor.interval_seconds,
        timeout_ms=monitor.timeout_ms,
        failure_threshold=monitor.failure_threshold,
        recovery_threshold=monitor.recovery_threshold,
        latency_threshold_ms=monitor.latency_threshold_ms,
        follow_redirects=monitor.follow_redirects,
        ssl_check_enabled=monitor.ssl_check_enabled,
        regions=list(monitor.regions or ["us-east"]),
        status=monitor.status,
        current_state=monitor.current_state,
        last_checked_at=monitor.last_checked_at,
        next_check_at=monitor.next_check_at,
        created_at=monitor.created_at,
    )


def _encrypt_headers(
    headers: list[MonitorHeaderInput],
    existing: list[dict[str, str]] | None = None,
) -> bytes | None:
    if not headers:
        return None
    existing_map = {h["name"].lower(): h["value"] for h in (existing or [])}
    normalized: list[dict[str, str]] = []
    for h in headers:
        val = existing_map.get(h.name.lower(), "") if h.value is None else h.value
        normalized.append({"name": h.name.strip(), "value": val})
    return encrypt_json(normalized)


def _resolve_org_monitor_limit(db: Session, organization_id: UUID) -> int:
    settings = get_settings()
    org = db.scalar(select(Organization).where(Organization.id == organization_id))
    return (
        int(org.limits.get("monitors_per_organization", settings.limit_monitors_per_org))
        if org
        else settings.limit_monitors_per_org
    )


def _persist_monitor_row(
    db: Session,
    *,
    project: Project,
    user: User,
    name: str,
    url: str,
    monitor_type: MonitorType,
    method: HttpMethod,
    headers: list[MonitorHeaderInput],
    body: str | None,
    expected_status_codes: str,
    assertions: list[MonitorAssertion],
    interval_seconds: int,
    timeout_ms: int,
    failure_threshold: int,
    recovery_threshold: int,
    latency_threshold_ms: int | None,
    follow_redirects: bool,
    ssl_check_enabled: bool,
    regions: list[str],
    bulk: bool = False,
    request_ctx: AuditRequestContext | None = None,
) -> Monitor:
    now = utcnow()
    max_jitter = min(interval_seconds, 300 if bulk else 60)
    jitter_s = secrets.randbelow(max_jitter + 1)

    monitor = Monitor(
        organization_id=project.organization_id,
        project_id=project.id,
        name=name.strip(),
        type=monitor_type,
        url=url.strip(),
        method=method,
        request_headers_encrypted=_encrypt_headers(headers),
        request_body_encrypted=encrypt_str(body) if body is not None else None,
        expected_status_codes=expected_status_codes,
        assertions=[a.model_dump(exclude_none=True) for a in assertions],
        interval_seconds=interval_seconds,
        timeout_ms=timeout_ms,
        failure_threshold=failure_threshold,
        recovery_threshold=recovery_threshold,
        latency_threshold_ms=latency_threshold_ms,
        follow_redirects=follow_redirects,
        ssl_check_enabled=ssl_check_enabled,
        regions=list(regions),
        next_check_at=now + timedelta(seconds=jitter_s),
        next_ssl_check_at=now if url.strip().lower().startswith("https://") else None,
    )
    db.add(monitor)
    db.flush()

    metadata: dict[str, str | bool] = {"project_id": str(project.id), "type": monitor.type.value}
    if bulk:
        metadata["bulk"] = True
    audit_service.record(
        db,
        organization_id=project.organization_id,
        actor_type=ActorType.USER,
        actor_user_id=user.id,
        action="monitor.created",
        target_type="monitor",
        target_id=str(monitor.id),
        metadata=metadata,
        request_ctx=request_ctx,
    )
    return monitor


def create_monitor(
    db: Session,
    project: Project,
    user: User,
    data: MonitorCreate,
    *,
    request_ctx: AuditRequestContext | None = None,
) -> Monitor:
    """Create a monitor after limit and SSRF URL checks. Caller verified role >= member."""
    settings = get_settings()
    max_monitors = _resolve_org_monitor_limit(db, project.organization_id)
    if count_org_monitors(db, project.organization_id) >= max_monitors:
        raise LimitReachedError("Organization monitor limit reached.")

    cleaned_url = data.url.strip()
    validate_url(cleaned_url, allow_private=settings.check_allow_private_targets)
    return _persist_monitor_row(
        db,
        project=project,
        user=user,
        name=data.name,
        url=cleaned_url,
        monitor_type=data.type,
        method=data.method,
        headers=data.headers,
        body=data.body,
        expected_status_codes=data.expected_status_codes or "200-399",
        assertions=data.assertions,
        interval_seconds=data.interval_seconds,
        timeout_ms=data.timeout_ms,
        failure_threshold=data.failure_threshold,
        recovery_threshold=data.recovery_threshold,
        latency_threshold_ms=data.latency_threshold_ms,
        follow_redirects=data.follow_redirects,
        ssl_check_enabled=data.ssl_check_enabled,
        regions=data.regions,
        request_ctx=request_ctx,
    )


def discover_monitors_for_project(
    db: Session,
    project: Project,
    data: MonitorDiscoverRequest,
) -> MonitorDiscoverRead:
    """Discover same-origin pages on a website for one-click bulk monitor creation."""
    settings = get_settings()
    existing_monitors = list_monitors_for_project(db, project.id)
    existing_urls = {m.url for m in existing_monitors}
    base_url, summary, raw_candidates = monitor_discovery.discover_monitor_candidates(
        data.url,
        existing_urls=existing_urls,
        max_pages=data.max_pages,
        allow_private=settings.check_allow_private_targets,
        user_agent=settings.check_user_agent,
    )
    return MonitorDiscoverRead(
        base_url=base_url,
        source_summary=summary,
        candidates=[
            DiscoveredMonitorCandidate(
                name=c.name,
                url=c.url,
                path=c.path,
                source=c.source,
                already_monitored=c.already_monitored,
            )
            for c in raw_candidates
        ],
    )


def bulk_create_monitors(
    db: Session,
    project: Project,
    user: User,
    data: MonitorBulkCreateRequest,
    *,
    request_ctx: AuditRequestContext | None = None,
) -> tuple[list[Monitor], list[str]]:
    """Create multiple monitors in one request after SSRF, duplicate, and quota checks."""
    settings = get_settings()
    existing_monitors = list_monitors_for_project(db, project.id)
    seen_canonical = {monitor_discovery.canonicalize_url(m.url) for m in existing_monitors}

    to_create: list[tuple[str, str]] = []
    skipped_urls: list[str] = []
    for item in data.items:
        cleaned_url = item.url.strip()
        canonical = monitor_discovery.canonicalize_url(cleaned_url)
        if data.skip_duplicates and canonical in seen_canonical:
            skipped_urls.append(cleaned_url)
            continue
        validate_url(cleaned_url, allow_private=settings.check_allow_private_targets)
        seen_canonical.add(canonical)
        to_create.append((item.name.strip(), cleaned_url))

    if not to_create:
        return [], skipped_urls

    max_monitors = _resolve_org_monitor_limit(db, project.organization_id)
    current_count = count_org_monitors(db, project.organization_id)
    if current_count + len(to_create) > max_monitors:
        remaining = max(0, max_monitors - current_count)
        raise LimitReachedError(
            f"Organization monitor limit reached ({remaining} slot(s) remaining "
            f"for {len(to_create)} requested)."
        )

    created: list[Monitor] = []
    for item_name, item_url in to_create:
        created.append(
            _persist_monitor_row(
                db,
                project=project,
                user=user,
                name=item_name,
                url=item_url,
                monitor_type=data.type,
                method=data.method,
                headers=[],
                body=None,
                expected_status_codes=data.expected_status_codes or "200-399",
                assertions=[],
                interval_seconds=data.interval_seconds,
                timeout_ms=data.timeout_ms,
                failure_threshold=data.failure_threshold,
                recovery_threshold=data.recovery_threshold,
                latency_threshold_ms=data.latency_threshold_ms,
                follow_redirects=data.follow_redirects,
                ssl_check_enabled=data.ssl_check_enabled,
                regions=data.regions,
                bulk=True,
                request_ctx=request_ctx,
            )
        )
    return created, skipped_urls


def update_monitor(
    db: Session,
    monitor: Monitor,
    user: User,
    data: MonitorUpdate,
    *,
    request_ctx: AuditRequestContext | None = None,
) -> Monitor:
    """Update monitor settings while preserving unchanged masked headers."""
    settings = get_settings()
    changed_fields: list[str] = []

    target_type = data.type or monitor.type
    target_method = data.method or monitor.method
    if target_type == MonitorType.HTTP and target_method not in (HttpMethod.GET, HttpMethod.HEAD):
        raise ValidationFailedError(message="HTTP monitors only support GET and HEAD methods.")

    if data.name is not None:
        monitor.name = data.name.strip()
        changed_fields.append("name")
    if data.type is not None:
        monitor.type = data.type
        changed_fields.append("type")
    if data.url is not None:
        cleaned_url = data.url.strip()
        validate_url(cleaned_url, allow_private=settings.check_allow_private_targets)
        if cleaned_url != monitor.url:
            monitor.url = cleaned_url
            if cleaned_url.lower().startswith("https://"):
                monitor.next_ssl_check_at = utcnow()
            changed_fields.append("url")
    if data.method is not None:
        monitor.method = data.method
        changed_fields.append("method")
    if data.headers is not None:
        existing_headers = decrypt_monitor_headers(monitor)
        monitor.request_headers_encrypted = _encrypt_headers(data.headers, existing_headers)
        changed_fields.append("headers")
    if data.body is not None:
        monitor.request_body_encrypted = encrypt_str(data.body) if data.body != "" else None
        changed_fields.append("body")
    if data.expected_status_codes is not None:
        monitor.expected_status_codes = data.expected_status_codes
        changed_fields.append("expected_status_codes")
    if data.assertions is not None:
        monitor.assertions = [a.model_dump(exclude_none=True) for a in data.assertions]
        changed_fields.append("assertions")
    if data.interval_seconds is not None:
        monitor.interval_seconds = data.interval_seconds
        changed_fields.append("interval_seconds")
    if data.timeout_ms is not None:
        monitor.timeout_ms = data.timeout_ms
        changed_fields.append("timeout_ms")
    if data.failure_threshold is not None:
        monitor.failure_threshold = data.failure_threshold
        changed_fields.append("failure_threshold")
    if data.recovery_threshold is not None:
        monitor.recovery_threshold = data.recovery_threshold
        changed_fields.append("recovery_threshold")
    if "latency_threshold_ms" in data.model_fields_set:
        monitor.latency_threshold_ms = data.latency_threshold_ms
        changed_fields.append("latency_threshold_ms")
    if data.follow_redirects is not None:
        monitor.follow_redirects = data.follow_redirects
        changed_fields.append("follow_redirects")
    if data.ssl_check_enabled is not None:
        monitor.ssl_check_enabled = data.ssl_check_enabled
        changed_fields.append("ssl_check_enabled")
    if data.regions is not None:
        monitor.regions = list(data.regions)
        changed_fields.append("regions")

    db.flush()
    if changed_fields:
        audit_service.record(
            db,
            organization_id=monitor.organization_id,
            actor_type=ActorType.USER,
            actor_user_id=user.id,
            action="monitor.updated",
            target_type="monitor",
            target_id=str(monitor.id),
            metadata={"changed_fields": changed_fields},
            request_ctx=request_ctx,
        )
    return monitor


def delete_monitor(
    db: Session,
    monitor: Monitor,
    user: User,
    *,
    request_ctx: AuditRequestContext | None = None,
) -> None:
    """Soft-delete a monitor."""
    monitor.deleted_at = utcnow()
    db.flush()
    audit_service.record(
        db,
        organization_id=monitor.organization_id,
        actor_type=ActorType.USER,
        actor_user_id=user.id,
        action="monitor.deleted",
        target_type="monitor",
        target_id=str(monitor.id),
        metadata={"project_id": str(monitor.project_id)},
        request_ctx=request_ctx,
    )


def pause_monitor(db: Session, monitor: Monitor) -> Monitor:
    """Pause monitor scheduling."""
    monitor.status = MonitorStatus.PAUSED
    db.flush()
    return monitor


def resume_monitor(db: Session, monitor: Monitor) -> Monitor:
    """Resume monitor scheduling immediately."""
    monitor.status = MonitorStatus.ACTIVE
    monitor.next_check_at = utcnow()
    db.flush()
    return monitor
