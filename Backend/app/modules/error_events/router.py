"""Error-event deploy-token ingestion and project listing API routes."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request, Response, status
from redis import Redis
from sqlalchemy.orm import Session

from app.core.db import get_db, set_rls_context
from app.core.deps import ProjectContext, get_redis, load_project_for_user
from app.core.errors import BadRequestError, UnauthenticatedError
from app.core.pagination import Page, SingleResponse, decode_cursor, encode_cursor
from app.core.ratelimit import check_rate_limit
from app.core.security import hash_token
from app.core.time import format_iso_utc, parse_dt
from app.modules.error_events import queries as error_event_queries
from app.modules.error_events import service as error_events_service
from app.modules.error_events.schemas import ErrorEventIngestRequest, ErrorEventRead
from app.modules.organizations.enums import MembershipRole
from app.modules.projects import service as projects_service

router = APIRouter(tags=["error-events"])


@router.post(
    "/ingest/error-events",
    status_code=status.HTTP_201_CREATED,
    response_model=SingleResponse[ErrorEventRead],
)
def ingest_error_event(
    payload: ErrorEventIngestRequest,
    request: Request,
    response: Response,
    authorization: str | None = Header(default=None),
    db: Session = Depends(get_db),
    redis_client: Redis = Depends(get_redis),
) -> SingleResponse[ErrorEventRead]:
    """Ingest a redacted application exception/stack trace using a scoped project deploy token."""
    if not authorization or not authorization.lower().startswith("bearer "):
        raise UnauthenticatedError(
            code="invalid_deploy_token",
            message="Missing Bearer deploy token.",
        )
    raw_token = authorization.split(" ", 1)[1].strip()
    token_row, project = projects_service.authenticate_deploy_token(db, raw_token)
    set_rls_context(db, organization_id=project.organization_id)

    app_redis: Redis | None = getattr(request.app.state, "redis", None) or redis_client
    if app_redis is not None:
        max_limit, remaining = check_rate_limit(
            app_redis,
            key=f"ingest_error_event:{hash_token(str(token_row.id))}",
            limit=120,
            window_seconds=60,
            fail_closed=False,
        )
        response.headers["X-RateLimit-Limit"] = str(max_limit)
        response.headers["X-RateLimit-Remaining"] = str(remaining)

    event = error_events_service.ingest_error_event(db, project=project, payload=payload)
    return SingleResponse(data=error_events_service.to_error_event_read(event))


@router.get("/projects/{project_id}/error-events", response_model=Page[ErrorEventRead])
def list_project_error_events(
    ctx: ProjectContext = Depends(load_project_for_user(MembershipRole.VIEWER)),
    db: Session = Depends(get_db),
    cursor: str | None = Query(default=None),
    limit: int = Query(default=25, ge=1, le=100),
) -> Page[ErrorEventRead]:
    """List ingested application error events for a project."""
    cursor_occurred_at = None
    cursor_id = None
    if cursor:
        parsed = decode_cursor(cursor)
        raw_dt = parsed.get("occurred_at")
        raw_id = parsed.get("id")
        if not isinstance(raw_dt, str) or not isinstance(raw_id, str):
            raise BadRequestError(code="bad_request", message="Invalid pagination cursor.")
        try:
            cursor_occurred_at = parse_dt(raw_dt)
            cursor_id = UUID(raw_id)
        except ValueError as exc:
            raise BadRequestError(code="bad_request", message="Invalid pagination cursor.") from exc

    rows = error_event_queries.list_error_events_for_project(
        db,
        project_id=ctx.project.id,
        cursor_occurred_at=cursor_occurred_at,
        cursor_id=cursor_id,
        limit=limit,
    )
    has_more = len(rows) > limit
    items = rows[:limit]
    next_cursor = None
    if has_more and items:
        last = items[-1]
        next_cursor = encode_cursor(
            {"occurred_at": format_iso_utc(last.occurred_at), "id": str(last.id)}
        )

    return Page(
        data=[error_events_service.to_error_event_read(item) for item in items],
        next_cursor=next_cursor,
    )
