"""Incident listing, status transitions, timeline events, and note API routes."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.deps import (
    IncidentContext,
    OrgContext,
    ProjectContext,
    load_incident_for_user,
    load_project_for_user,
    require_org_role,
)
from app.core.errors import BadRequestError
from app.core.pagination import Page, SingleResponse, decode_cursor, encode_cursor
from app.core.time import format_iso_utc, parse_dt
from app.modules.incidents import queries as incident_queries
from app.modules.incidents import service as incidents_service
from app.modules.incidents.enums import IncidentSeverity, IncidentStatus, IncidentType
from app.modules.incidents.schemas import (
    IncidentEventRead,
    IncidentNoteCreate,
    IncidentRead,
    IncidentUpdate,
)
from app.modules.organizations.enums import MembershipRole

router = APIRouter(tags=["incidents"])


def _parse_incident_cursor(cursor: str | None) -> tuple[object, UUID | None]:
    if not cursor:
        return None, None
    parsed = decode_cursor(cursor)
    raw_dt = parsed.get("opened_at")
    raw_id = parsed.get("id")
    if not isinstance(raw_dt, str) or not isinstance(raw_id, str):
        raise BadRequestError(code="bad_request", message="Invalid pagination cursor.")
    try:
        return parse_dt(raw_dt), UUID(raw_id)
    except ValueError as exc:
        raise BadRequestError(code="bad_request", message="Invalid pagination cursor.") from exc


@router.get("/organizations/{org_id}/incidents", response_model=Page[IncidentRead])
def list_organization_incidents(
    ctx: OrgContext = Depends(require_org_role(MembershipRole.VIEWER)),
    db: Session = Depends(get_db),
    incident_status: IncidentStatus | None = Query(default=None, alias="status"),
    severity: IncidentSeverity | None = Query(default=None),
    incident_type: IncidentType | None = Query(default=None, alias="type"),
    project_id: UUID | None = Query(default=None),
    monitor_id: UUID | None = Query(default=None),
    cursor: str | None = Query(default=None),
    limit: int = Query(default=25, ge=1, le=100),
) -> Page[IncidentRead]:
    """List incidents across an organization with optional filters and cursor pagination."""
    cursor_opened_at, cursor_id = _parse_incident_cursor(cursor)
    rows = incident_queries.list_incidents(
        db,
        organization_id=ctx.organization.id,
        project_id=project_id,
        monitor_id=monitor_id,
        status=incident_status,
        severity=severity,
        incident_type=incident_type,
        cursor_opened_at=cursor_opened_at,  # type: ignore[arg-type]
        cursor_id=cursor_id,
        limit=limit,
    )
    has_more = len(rows) > limit
    page_items = rows[:limit]
    next_cursor = None
    if has_more and page_items:
        last = page_items[-1]
        next_cursor = encode_cursor(
            {"opened_at": format_iso_utc(last.opened_at), "id": str(last.id)}
        )

    return Page(
        data=incidents_service.serialize_incidents(db, page_items),
        next_cursor=next_cursor,
    )


@router.get("/projects/{project_id}/incidents", response_model=Page[IncidentRead])
def list_project_incidents(
    ctx: ProjectContext = Depends(load_project_for_user(MembershipRole.VIEWER)),
    db: Session = Depends(get_db),
    incident_status: IncidentStatus | None = Query(default=None, alias="status"),
    severity: IncidentSeverity | None = Query(default=None),
    incident_type: IncidentType | None = Query(default=None, alias="type"),
    monitor_id: UUID | None = Query(default=None),
    cursor: str | None = Query(default=None),
    limit: int = Query(default=25, ge=1, le=100),
) -> Page[IncidentRead]:
    """List incidents belonging to a project."""
    cursor_opened_at, cursor_id = _parse_incident_cursor(cursor)
    rows = incident_queries.list_incidents(
        db,
        organization_id=ctx.project.organization_id,
        project_id=ctx.project.id,
        monitor_id=monitor_id,
        status=incident_status,
        severity=severity,
        incident_type=incident_type,
        cursor_opened_at=cursor_opened_at,  # type: ignore[arg-type]
        cursor_id=cursor_id,
        limit=limit,
    )
    has_more = len(rows) > limit
    page_items = rows[:limit]
    next_cursor = None
    if has_more and page_items:
        last = page_items[-1]
        next_cursor = encode_cursor(
            {"opened_at": format_iso_utc(last.opened_at), "id": str(last.id)}
        )

    return Page(
        data=incidents_service.serialize_incidents(db, page_items),
        next_cursor=next_cursor,
    )


@router.get("/incidents/{incident_id}", response_model=SingleResponse[IncidentRead])
def get_incident(
    ctx: IncidentContext = Depends(load_incident_for_user(MembershipRole.VIEWER)),
    db: Session = Depends(get_db),
) -> SingleResponse[IncidentRead]:
    """Return full details for an incident."""
    serialized = incidents_service.serialize_incidents(db, [ctx.incident])[0]
    return SingleResponse(data=serialized)


@router.patch("/incidents/{incident_id}", response_model=SingleResponse[IncidentRead])
def update_incident(
    payload: IncidentUpdate,
    ctx: IncidentContext = Depends(load_incident_for_user(MembershipRole.MEMBER)),
    db: Session = Depends(get_db),
) -> SingleResponse[IncidentRead]:
    """Acknowledge or manually resolve an incident."""
    updated = incidents_service.transition_incident(
        db,
        incident=ctx.incident,
        actor=ctx.user,
        target_status=payload.status,
        note=payload.note,
    )
    serialized = incidents_service.serialize_incidents(db, [updated])[0]
    return SingleResponse(data=serialized)


@router.get(
    "/incidents/{incident_id}/events",
    response_model=SingleResponse[list[IncidentEventRead]],
)
def list_incident_events(
    ctx: IncidentContext = Depends(load_incident_for_user(MembershipRole.VIEWER)),
    db: Session = Depends(get_db),
) -> SingleResponse[list[IncidentEventRead]]:
    """List timeline events for an incident."""
    events = incident_queries.list_incident_events(db, ctx.incident.id)
    return SingleResponse(data=incidents_service.serialize_events(db, events))


@router.post(
    "/incidents/{incident_id}/notes",
    status_code=status.HTTP_201_CREATED,
    response_model=SingleResponse[IncidentEventRead],
)
def create_incident_note(
    payload: IncidentNoteCreate,
    ctx: IncidentContext = Depends(load_incident_for_user(MembershipRole.MEMBER)),
    db: Session = Depends(get_db),
) -> SingleResponse[IncidentEventRead]:
    """Append a human note to an incident timeline."""
    event = incidents_service.add_note(
        db,
        incident=ctx.incident,
        actor=ctx.user,
        note=payload.note,
    )
    serialized = incidents_service.serialize_events(db, [event])[0]
    return SingleResponse(data=serialized)
