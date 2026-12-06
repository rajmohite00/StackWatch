"""Append-only organization audit log query API routes."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.deps import OrgContext, load_users_map, require_org_admin
from app.core.errors import BadRequestError
from app.core.pagination import Page, decode_cursor, encode_cursor
from app.modules.audit import service as audit_service
from app.modules.audit.schemas import AuditActorRead, AuditActorUserRead, AuditLogRead

router = APIRouter(tags=["audit"])


def _parse_audit_cursor(cursor: str | None) -> int | None:
    if not cursor:
        return None
    parsed = decode_cursor(cursor)
    raw_id = parsed.get("before_id")
    if not isinstance(raw_id, int):
        raise BadRequestError(code="bad_request", message="Invalid pagination cursor.")
    return raw_id


@router.get("/organizations/{org_id}/audit-logs", response_model=Page[AuditLogRead])
def list_organization_audit_logs(
    ctx: OrgContext = Depends(require_org_admin),
    db: Session = Depends(get_db),
    action: str | None = Query(default=None, min_length=1, max_length=80),
    actor_user_id: UUID | None = Query(default=None),
    date_from: datetime | None = Query(default=None, alias="from"),
    date_to: datetime | None = Query(default=None, alias="to"),
    cursor: str | None = Query(default=None),
    limit: int = Query(default=25, ge=1, le=100),
) -> Page[AuditLogRead]:
    """List immutable security-relevant audit log entries for an organization (admin+)."""
    before_id = _parse_audit_cursor(cursor)
    rows = audit_service.list_entries(
        db,
        organization_id=ctx.organization.id,
        action=action.strip() if action else None,
        actor_user_id=actor_user_id,
        date_from=date_from,
        date_to=date_to,
        limit=limit,
        before_id=before_id,
    )
    has_more = len(rows) > limit
    page_items = rows[:limit]

    actor_ids = {item.actor_user_id for item in page_items if item.actor_user_id is not None}
    users_by_id = load_users_map(db, actor_ids)

    data: list[AuditLogRead] = []
    for entry in page_items:
        actor_user = users_by_id.get(entry.actor_user_id) if entry.actor_user_id else None
        data.append(
            AuditLogRead(
                id=entry.id,
                action=entry.action,
                actor=AuditActorRead(
                    type=entry.actor_type,
                    user_id=entry.actor_user_id,
                    user=(
                        AuditActorUserRead(
                            id=actor_user.id,
                            full_name=actor_user.full_name,
                            email=actor_user.email,
                        )
                        if actor_user is not None
                        else None
                    ),
                ),
                target_type=entry.target_type,
                target_id=entry.target_id,
                ip_address=str(entry.ip_address) if entry.ip_address else None,
                metadata=dict(entry.metadata_ or {}),
                created_at=entry.created_at,
            )
        )

    next_cursor = None
    if has_more and page_items:
        next_cursor = encode_cursor({"before_id": page_items[-1].id})

    return Page(data=data, next_cursor=next_cursor)
