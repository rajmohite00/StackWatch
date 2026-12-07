"""Monitor CRUD, pause, and resume API routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.deps import (
    MonitorContext,
    ProjectContext,
    get_current_verified_user,
    get_request_context,
    load_monitor_for_user,
    load_project_for_user,
)
from app.core.pagination import SingleResponse
from app.modules.audit.schemas import AuditRequestContext
from app.modules.monitors import service as monitors_service
from app.modules.monitors.schemas import (
    MonitorBulkCreateRead,
    MonitorBulkCreateRequest,
    MonitorCreate,
    MonitorDiscoverRead,
    MonitorDiscoverRequest,
    MonitorRead,
    MonitorUpdate,
)
from app.modules.organizations.enums import MembershipRole
from app.modules.users.models import User

router = APIRouter(tags=["monitors"])


@router.get("/projects/{project_id}/monitors", response_model=SingleResponse[list[MonitorRead]])
def list_monitors(
    ctx: ProjectContext = Depends(load_project_for_user(MembershipRole.VIEWER)),
    db: Session = Depends(get_db),
) -> SingleResponse[list[MonitorRead]]:
    """List monitors belonging to a project."""
    monitors = monitors_service.list_monitors_for_project(db, ctx.project.id)
    return SingleResponse(data=[monitors_service.to_monitor_read(m) for m in monitors])


@router.post(
    "/projects/{project_id}/monitors",
    status_code=status.HTTP_201_CREATED,
    response_model=SingleResponse[MonitorRead],
)
def create_monitor(
    payload: MonitorCreate,
    ctx: ProjectContext = Depends(load_project_for_user(MembershipRole.MEMBER)),
    verified_user: User = Depends(get_current_verified_user),
    db: Session = Depends(get_db),
    request_ctx: AuditRequestContext = Depends(get_request_context),
) -> SingleResponse[MonitorRead]:
    """Create a new HTTP or API monitor (requires verified email)."""
    monitor = monitors_service.create_monitor(
        db, ctx.project, verified_user, payload, request_ctx=request_ctx
    )
    return SingleResponse(data=monitors_service.to_monitor_read(monitor))


@router.post(
    "/projects/{project_id}/monitors/discover",
    response_model=SingleResponse[MonitorDiscoverRead],
)
def discover_monitors(
    payload: MonitorDiscoverRequest,
    ctx: ProjectContext = Depends(load_project_for_user(MembershipRole.MEMBER)),
    _verified_user: User = Depends(get_current_verified_user),
    db: Session = Depends(get_db),
) -> SingleResponse[MonitorDiscoverRead]:
    """Scan a target website URL for subpages to suggest as monitors."""
    discovered = monitors_service.discover_monitors_for_project(db, ctx.project, payload)
    return SingleResponse(data=discovered)


@router.post(
    "/projects/{project_id}/monitors/bulk",
    status_code=status.HTTP_201_CREATED,
    response_model=SingleResponse[MonitorBulkCreateRead],
)
def bulk_create_monitors(
    payload: MonitorBulkCreateRequest,
    ctx: ProjectContext = Depends(load_project_for_user(MembershipRole.MEMBER)),
    verified_user: User = Depends(get_current_verified_user),
    db: Session = Depends(get_db),
    request_ctx: AuditRequestContext = Depends(get_request_context),
) -> SingleResponse[MonitorBulkCreateRead]:
    """Create multiple monitors in a single batch (requires verified email)."""
    created, skipped_urls = monitors_service.bulk_create_monitors(
        db, ctx.project, verified_user, payload, request_ctx=request_ctx
    )
    return SingleResponse(
        data=MonitorBulkCreateRead(
            created=[monitors_service.to_monitor_read(m) for m in created],
            skipped_urls=skipped_urls,
        )
    )


@router.get("/monitors/{monitor_id}", response_model=SingleResponse[MonitorRead])
def get_monitor(
    ctx: MonitorContext = Depends(load_monitor_for_user(MembershipRole.VIEWER)),
) -> SingleResponse[MonitorRead]:
    """Return monitor configuration with masked header values."""
    return SingleResponse(data=monitors_service.to_monitor_read(ctx.monitor))


@router.patch("/monitors/{monitor_id}", response_model=SingleResponse[MonitorRead])
def update_monitor(
    payload: MonitorUpdate,
    ctx: MonitorContext = Depends(load_monitor_for_user(MembershipRole.MEMBER)),
    db: Session = Depends(get_db),
    request_ctx: AuditRequestContext = Depends(get_request_context),
) -> SingleResponse[MonitorRead]:
    """Update monitor settings."""
    monitor = monitors_service.update_monitor(
        db, ctx.monitor, ctx.user, payload, request_ctx=request_ctx
    )
    return SingleResponse(data=monitors_service.to_monitor_read(monitor))


@router.delete("/monitors/{monitor_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_monitor(
    ctx: MonitorContext = Depends(load_monitor_for_user(MembershipRole.MEMBER)),
    db: Session = Depends(get_db),
    request_ctx: AuditRequestContext = Depends(get_request_context),
) -> None:
    """Soft-delete a monitor."""
    monitors_service.delete_monitor(db, ctx.monitor, ctx.user, request_ctx=request_ctx)


@router.post("/monitors/{monitor_id}/pause", response_model=SingleResponse[MonitorRead])
def pause_monitor(
    ctx: MonitorContext = Depends(load_monitor_for_user(MembershipRole.MEMBER)),
    db: Session = Depends(get_db),
) -> SingleResponse[MonitorRead]:
    """Pause monitor check scheduling."""
    monitor = monitors_service.pause_monitor(db, ctx.monitor)
    return SingleResponse(data=monitors_service.to_monitor_read(monitor))


@router.post("/monitors/{monitor_id}/resume", response_model=SingleResponse[MonitorRead])
def resume_monitor(
    ctx: MonitorContext = Depends(load_monitor_for_user(MembershipRole.MEMBER)),
    db: Session = Depends(get_db),
) -> SingleResponse[MonitorRead]:
    """Resume monitor check scheduling."""
    monitor = monitors_service.resume_monitor(db, ctx.monitor)
    return SingleResponse(data=monitors_service.to_monitor_read(monitor))
