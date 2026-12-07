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
from app.modules.monitors.enums import HttpMethod, MonitorStatus, MonitorType
from app.modules.monitors.models import Monitor
from app.modules.monitors.schemas import (
    MonitorAssertion,
    MonitorCreate,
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
    org = db.scalar(select(Organization).where(Organization.id == project.organization_id))
    max_monitors = (
        int(org.limits.get("monitors_per_organization", settings.limit_monitors_per_org))
        if org
        else settings.limit_monitors_per_org
    )
    if count_org_monitors(db, project.organization_id) >= max_monitors:
        raise LimitReachedError("Organization monitor limit reached.")

    validate_url(data.url.strip(), allow_private=settings.check_allow_private_targets)

    now = utcnow()
    jitter_s = secrets.randbelow(min(data.interval_seconds, 60) + 1)

    monitor = Monitor(
        organization_id=project.organization_id,
        project_id=project.id,
        name=data.name.strip(),
        type=data.type,
        url=data.url.strip(),
        method=data.method,
        request_headers_encrypted=_encrypt_headers(data.headers),
        request_body_encrypted=encrypt_str(data.body) if data.body is not None else None,
        expected_status_codes=data.expected_status_codes or "200-399",
        assertions=[a.model_dump(exclude_none=True) for a in data.assertions],
        interval_seconds=data.interval_seconds,
        timeout_ms=data.timeout_ms,
        failure_threshold=data.failure_threshold,
        recovery_threshold=data.recovery_threshold,
        latency_threshold_ms=data.latency_threshold_ms,
        follow_redirects=data.follow_redirects,
        ssl_check_enabled=data.ssl_check_enabled,
        regions=list(data.regions),
        next_check_at=now + timedelta(seconds=jitter_s),
        next_ssl_check_at=now if data.url.lower().startswith("https://") else None,
    )
    db.add(monitor)
    db.flush()

    audit_service.record(
        db,
        organization_id=project.organization_id,
        actor_type=ActorType.USER,
        actor_user_id=user.id,
        action="monitor.created",
        target_type="monitor",
        target_id=str(monitor.id),
        metadata={"project_id": str(project.id), "type": monitor.type.value},
        request_ctx=request_ctx,
    )
    return monitor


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
