"""Projects, organization overview, and deploy token API routes."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.deps import (
    OrgContext,
    ProjectContext,
    get_request_context,
    load_project_for_user,
    require_org_role,
)
from app.core.pagination import Page, SingleResponse, decode_cursor, encode_cursor
from app.modules.audit.schemas import AuditRequestContext
from app.modules.organizations.enums import MembershipRole
from app.modules.projects import queries as project_queries
from app.modules.projects import service as project_service
from app.modules.projects.schemas import (
    DeployTokenCreate,
    DeployTokenCreatedRead,
    DeployTokenRead,
    OrganizationOverviewRead,
    ProjectCreate,
    ProjectRead,
    ProjectSummaryRead,
    ProjectUpdate,
)

router = APIRouter(tags=["projects"])


@router.get(
    "/organizations/{org_id}/overview",
    tags=["organizations"],
    response_model=SingleResponse[OrganizationOverviewRead],
)
def get_organization_overview(
    ctx: OrgContext = Depends(require_org_role(MembershipRole.VIEWER)),
    db: Session = Depends(get_db),
) -> SingleResponse[OrganizationOverviewRead]:
    """Return organization KPIs, project status summaries, incidents, and deployments."""
    return SingleResponse(data=project_service.get_organization_overview(db, ctx.organization))


@router.get("/organizations/{org_id}/projects", response_model=Page[ProjectRead])
def list_projects(
    limit: int = Query(default=25, ge=1, le=100),
    cursor: str | None = Query(default=None),
    ctx: OrgContext = Depends(require_org_role(MembershipRole.VIEWER)),
    db: Session = Depends(get_db),
) -> Page[ProjectRead]:
    """List projects in an organization using cursor pagination."""
    after_id = UUID(decode_cursor(cursor)["id"]) if cursor else None
    rows = project_queries.list_projects_for_org(
        db, organization_id=ctx.organization.id, limit=limit, after_id=after_id
    )
    has_more = len(rows) > limit
    items = rows[:limit]
    next_cursor = encode_cursor({"id": str(items[-1].id)}) if has_more and items else None
    return Page(data=[project_service.to_project_read(p) for p in items], next_cursor=next_cursor)


@router.post(
    "/organizations/{org_id}/projects",
    status_code=status.HTTP_201_CREATED,
    response_model=SingleResponse[ProjectRead],
)
def create_project(
    payload: ProjectCreate,
    ctx: OrgContext = Depends(require_org_role(MembershipRole.MEMBER)),
    db: Session = Depends(get_db),
    request_ctx: AuditRequestContext = Depends(get_request_context),
) -> SingleResponse[ProjectRead]:
    """Create a new project."""
    project = project_service.create_project(
        db, ctx.organization, ctx.user, payload, request_ctx=request_ctx
    )
    return SingleResponse(data=project_service.to_project_read(project))


@router.get("/projects/{project_id}", response_model=SingleResponse[ProjectRead])
def get_project(
    ctx: ProjectContext = Depends(load_project_for_user(MembershipRole.VIEWER)),
) -> SingleResponse[ProjectRead]:
    """Return project details."""
    return SingleResponse(data=project_service.to_project_read(ctx.project))


@router.patch("/projects/{project_id}", response_model=SingleResponse[ProjectRead])
def update_project(
    payload: ProjectUpdate,
    ctx: ProjectContext = Depends(load_project_for_user(MembershipRole.MEMBER)),
    db: Session = Depends(get_db),
    request_ctx: AuditRequestContext = Depends(get_request_context),
) -> SingleResponse[ProjectRead]:
    """Update project fields (admin required for ai_enabled)."""
    project = project_service.update_project(
        db,
        ctx.project,
        ctx.user,
        ctx.membership.role,
        payload,
        request_ctx=request_ctx,
    )
    return SingleResponse(data=project_service.to_project_read(project))


@router.delete("/projects/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_project(
    ctx: ProjectContext = Depends(load_project_for_user(MembershipRole.ADMIN)),
    db: Session = Depends(get_db),
    request_ctx: AuditRequestContext = Depends(get_request_context),
) -> None:
    """Soft-delete a project."""
    project_service.delete_project(db, ctx.project, ctx.user, request_ctx=request_ctx)


@router.get("/projects/{project_id}/summary", response_model=SingleResponse[ProjectSummaryRead])
def get_project_summary(
    tz: str = Query(default="UTC", max_length=64),
    ctx: ProjectContext = Depends(load_project_for_user(MembershipRole.VIEWER)),
    db: Session = Depends(get_db),
) -> SingleResponse[ProjectSummaryRead]:
    """Return project uptime and status summary."""
    return SingleResponse(data=project_service.get_summary(db, ctx.project, tz=tz))


@router.get(
    "/projects/{project_id}/deploy-tokens",
    response_model=SingleResponse[list[DeployTokenRead]],
)
def list_deploy_tokens(
    ctx: ProjectContext = Depends(load_project_for_user(MembershipRole.ADMIN)),
    db: Session = Depends(get_db),
) -> SingleResponse[list[DeployTokenRead]]:
    """List deploy tokens for a project."""
    tokens = project_queries.list_deploy_tokens(db, ctx.project.id)
    return SingleResponse(
        data=[
            DeployTokenRead(
                id=t.id,
                name=t.name,
                token_prefix=t.token_prefix,
                created_at=t.created_at,
                last_used_at=t.last_used_at,
                revoked_at=t.revoked_at,
            )
            for t in tokens
        ]
    )


@router.post(
    "/projects/{project_id}/deploy-tokens",
    status_code=status.HTTP_201_CREATED,
    response_model=SingleResponse[DeployTokenCreatedRead],
)
def create_deploy_token(
    payload: DeployTokenCreate,
    ctx: ProjectContext = Depends(load_project_for_user(MembershipRole.ADMIN)),
    db: Session = Depends(get_db),
    request_ctx: AuditRequestContext = Depends(get_request_context),
) -> SingleResponse[DeployTokenCreatedRead]:
    """Generate a new deploy token (shown once)."""
    token, plaintext = project_service.create_deploy_token(
        db, ctx.project, ctx.user, name=payload.name, request_ctx=request_ctx
    )
    return SingleResponse(
        data=DeployTokenCreatedRead(id=token.id, name=token.name, token=plaintext)
    )


@router.delete(
    "/projects/{project_id}/deploy-tokens/{token_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def revoke_deploy_token(
    token_id: UUID,
    ctx: ProjectContext = Depends(load_project_for_user(MembershipRole.ADMIN)),
    db: Session = Depends(get_db),
    request_ctx: AuditRequestContext = Depends(get_request_context),
) -> None:
    """Revoke a project deploy token."""
    project_service.revoke_deploy_token(
        db, ctx.project, token_id, ctx.user, request_ctx=request_ctx
    )
