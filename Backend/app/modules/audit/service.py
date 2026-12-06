"""Audit log recording and querying service."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import Select, select
from sqlalchemy.orm import Session

from app.core.redaction import redact_mapping
from app.modules.audit.enums import ActorType
from app.modules.audit.models import AuditLog
from app.modules.audit.schemas import AuditRequestContext


def record(
    db: Session,
    *,
    organization_id: UUID | None,
    actor_type: ActorType,
    actor_user_id: UUID | None,
    action: str,
    target_type: str | None = None,
    target_id: str | None = None,
    metadata: dict[str, Any] | None = None,
    request_ctx: AuditRequestContext | None = None,
) -> AuditLog:
    """Append an audit log entry inside the active database transaction."""
    safe_metadata = redact_mapping(metadata) if metadata else {}
    ctx = request_ctx or AuditRequestContext()
    entry = AuditLog(
        organization_id=organization_id,
        actor_type=actor_type,
        actor_user_id=actor_user_id,
        action=action,
        target_type=target_type,
        target_id=target_id,
        ip_address=ctx.ip_address,
        user_agent=ctx.user_agent[:512] if ctx.user_agent else None,
        request_id=ctx.request_id,
        metadata_=safe_metadata,
    )
    db.add(entry)
    db.flush()
    return entry


def list_entries(
    db: Session,
    *,
    organization_id: UUID,
    action: str | None = None,
    actor_user_id: UUID | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    limit: int = 25,
    before_id: int | None = None,
) -> list[AuditLog]:
    """List audit log entries for an organization, newest first."""
    stmt: Select[AuditLog] = select(AuditLog).where(AuditLog.organization_id == organization_id)
    if action:
        stmt = stmt.where(AuditLog.action == action)
    if actor_user_id:
        stmt = stmt.where(AuditLog.actor_user_id == actor_user_id)
    if date_from is not None:
        stmt = stmt.where(AuditLog.created_at >= date_from)
    if date_to is not None:
        stmt = stmt.where(AuditLog.created_at <= date_to)
    if before_id is not None:
        stmt = stmt.where(AuditLog.id < before_id)
    stmt = stmt.order_by(AuditLog.id.desc()).limit(limit + 1)
    return list(db.scalars(stmt).all())
