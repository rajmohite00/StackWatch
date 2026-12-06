"""Deployments listing, detail, and deploy-token CI ingestion routes."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request, Response, status
from redis import Redis
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.deps import (
    DeploymentContext,
    ProjectContext,
    get_redis,
    load_deployment_for_user,
    load_project_for_user,
)
from app.core.errors import BadRequestError, UnauthenticatedError
from app.core.pagination import Page, SingleResponse, decode_cursor, encode_cursor
from app.core.ratelimit import check_rate_limit
from app.core.security import hash_token
from app.core.time import format_iso_utc, parse_dt
from app.modules.deployments import queries as deployment_queries
from app.modules.deployments import service as deployments_service
from app.modules.deployments.enums import DeploymentStatus
from app.modules.deployments.schemas import DeploymentIngestRequest, DeploymentRead
from app.modules.organizations.enums import MembershipRole

router = APIRouter(tags=["deployments"])


@router.get("/projects/{project_id}/deployments", response_model=Page[DeploymentRead])
def list_project_deployments(
    ctx: ProjectContext = Depends(load_project_for_user(MembershipRole.VIEWER)),
    db: Session = Depends(get_db),
    deployment_status: DeploymentStatus | None = Query(default=None, alias="status"),
    from_dt: datetime | None = Query(default=None, alias="from"),
    to_dt: datetime | None = Query(default=None, alias="to"),
    cursor: str | None = Query(default=None),
    limit: int = Query(default=25, ge=1, le=100),
) -> Page[DeploymentRead]:
    """List deployments for a project with optional status/time filters."""
    cursor_sort_at = None
    cursor_id = None
    if cursor:
        parsed = decode_cursor(cursor)
        raw_dt = parsed.get("sort_at")
        raw_id = parsed.get("id")
        if not isinstance(raw_dt, str) or not isinstance(raw_id, str):
            raise BadRequestError(code="bad_request", message="Invalid pagination cursor.")
        try:
            cursor_sort_at = parse_dt(raw_dt)
            cursor_id = UUID(raw_id)
        except ValueError as exc:
            raise BadRequestError(code="bad_request", message="Invalid pagination cursor.") from exc

    rows = deployment_queries.list_deployments_for_project(
        db,
        project_id=ctx.project.id,
        status=deployment_status,
        from_dt=from_dt,
        to_dt=to_dt,
        cursor_sort_at=cursor_sort_at,
        cursor_id=cursor_id,
        limit=limit,
    )
    has_more = len(rows) > limit
    page_items = rows[:limit]
    next_cursor = None
    if has_more and page_items:
        last = page_items[-1]
        sort_val = last.finished_at or last.started_at
        next_cursor = encode_cursor({"sort_at": format_iso_utc(sort_val), "id": str(last.id)})

    verdict_map = deployments_service.resolve_deployment_verdicts(db, page_items)
    return Page(
        data=[
            deployments_service.to_deployment_read(
                r,
                project_name=ctx.project.name,
                verdict_override=verdict_map.get(r.id),
            )
            for r in page_items
        ],
        next_cursor=next_cursor,
    )


@router.get("/deployments/{deployment_id}", response_model=SingleResponse[DeploymentRead])
def get_deployment(
    ctx: DeploymentContext = Depends(load_deployment_for_user(MembershipRole.VIEWER)),
    db: Session = Depends(get_db),
) -> SingleResponse[DeploymentRead]:
    """Return full details for a single deployment."""
    from app.modules.projects.models import Project

    proj = db.get(Project, ctx.deployment.project_id)
    verdict_map = deployments_service.resolve_deployment_verdicts(db, [ctx.deployment])
    return SingleResponse(
        data=deployments_service.to_deployment_read(
            ctx.deployment,
            project_name=proj.name if proj is not None else None,
            verdict_override=verdict_map.get(ctx.deployment.id),
        )
    )


@router.post(
    "/ingest/deployments",
    status_code=status.HTTP_201_CREATED,
    response_model=SingleResponse[DeploymentRead],
)
def ingest_deployment(
    payload: DeploymentIngestRequest,
    request: Request,
    response: Response,
    authorization: str | None = Header(default=None),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    db: Session = Depends(get_db),
    redis_client: Redis = Depends(get_redis),
) -> SingleResponse[DeploymentRead]:
    """Ingest a deployment from customer CI using a scoped project deploy token."""
    if not authorization or not authorization.lower().startswith("bearer "):
        raise UnauthenticatedError(
            code="invalid_deploy_token",
            message="Missing Bearer deploy token.",
        )
    raw_token = authorization.split(" ", 1)[1].strip()
    token_row, project = deployments_service.authenticate_deploy_token(db, raw_token)

    app_redis: Redis | None = getattr(request.app.state, "redis", None) or redis_client
    if app_redis is not None:
        max_limit, remaining = check_rate_limit(
            app_redis,
            key=f"ingest_deploy:{hash_token(str(token_row.id))}",
            limit=60,
            window_seconds=60,
            fail_closed=False,
        )
        response.headers["X-RateLimit-Limit"] = str(max_limit)
        response.headers["X-RateLimit-Remaining"] = str(remaining)

    deployment, created = deployments_service.ingest_api_deployment(
        db,
        project=project,
        payload=payload,
        idempotency_key=idempotency_key,
        redis_client=app_redis,
    )
    if not created:
        response.status_code = status.HTTP_200_OK

    return SingleResponse(
        data=deployments_service.to_deployment_read(deployment, project_name=project.name)
    )
