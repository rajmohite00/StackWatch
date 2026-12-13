"""GitHub OAuth install/callback, repository sync, project linking, and webhook endpoints."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request, Response, status
from fastapi.responses import RedirectResponse
from redis import Redis
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.deps import (
    GithubInstallationContext,
    OrgContext,
    ProjectContext,
    get_current_user,
    get_redis,
    get_request_context,
    load_github_installation_for_user,
    load_project_for_user,
    require_org_role,
)
from app.core.errors import ForbiddenError
from app.core.pagination import SingleResponse
from app.core.ratelimit import rate_limit_dependency
from app.modules.audit.schemas import AuditRequestContext
from app.modules.github import queries as github_queries
from app.modules.github import service as github_service
from app.modules.github.enums import GithubAppKind
from app.modules.github.schemas import (
    CodeAccessGrantRead,
    CodeAccessGrantRequest,
    ConnectRepositoryRequest,
    GithubInstallationRead,
    GithubInstallUrlRead,
    QueuedSyncRead,
    RepositoryRead,
    WebhookAcceptedRead,
)
from app.modules.organizations.enums import MembershipRole, has_min_role
from app.modules.organizations.queries import get_org_membership
from app.modules.projects import service as projects_service
from app.modules.projects.schemas import ProjectRead
from app.modules.users.models import User
from app.workers.celery_app import celery_app

router = APIRouter(tags=["github"])


@router.get("/github/install-url", response_model=SingleResponse[GithubInstallUrlRead])
def get_github_install_url(
    organization_id: UUID = Query(...),
    app: GithubAppKind = Query(default=GithubAppKind.CORE),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    redis_client: Redis = Depends(get_redis),
) -> SingleResponse[GithubInstallUrlRead]:
    """Return a signed GitHub App installation URL for an organization admin."""
    resolved = get_org_membership(db, organization_id=organization_id, user_id=user.id)
    if resolved is None:
        from app.core.errors import NotFoundError

        raise NotFoundError("Organization not found.")
    _org, membership = resolved
    if not has_min_role(membership.role, MembershipRole.ADMIN):
        raise ForbiddenError()

    url = github_service.generate_install_url(
        organization_id=organization_id,
        user_id=user.id,
        app_kind=app,
        redis_client=redis_client,
    )
    return SingleResponse(data=GithubInstallUrlRead(url=url))


@router.get("/github/callback")
def github_oauth_callback(
    code: str | None = Query(default=None),
    installation_id: int | None = Query(default=None),
    setup_action: str | None = Query(default=None),
    state: str | None = Query(default=None),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    redis_client: Redis = Depends(get_redis),
    request_ctx: AuditRequestContext = Depends(get_request_context),
) -> RedirectResponse:
    """Handle GitHub App OAuth installation callback and redirect to workspace integrations."""
    redirect_url = github_service.complete_oauth_callback(
        db,
        user=user,
        redis_client=redis_client,
        code=code,
        installation_id=installation_id,
        setup_action=setup_action,
        state=state,
        request_ctx=request_ctx,
    )
    return RedirectResponse(url=redirect_url, status_code=status.HTTP_302_FOUND)


@router.get(
    "/organizations/{org_id}/github/installations",
    response_model=SingleResponse[list[GithubInstallationRead]],
)
def list_org_github_installations(
    ctx: OrgContext = Depends(require_org_role(MembershipRole.ADMIN)),
    db: Session = Depends(get_db),
) -> SingleResponse[list[GithubInstallationRead]]:
    """List linked GitHub App installations for an organization."""
    rows = github_queries.list_installations_for_org(db, ctx.organization.id)
    return SingleResponse(data=[github_service.to_installation_read(db, row) for row in rows])


@router.post(
    "/github/installations/{installation_id}/sync",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=SingleResponse[QueuedSyncRead],
)
def sync_github_installation(
    ctx: GithubInstallationContext = Depends(
        load_github_installation_for_user(MembershipRole.ADMIN)
    ),
) -> SingleResponse[QueuedSyncRead]:
    """Trigger an asynchronous repository resync for a linked GitHub installation."""
    celery_app.send_task(
        "github.sync_installation",
        args=[str(ctx.installation.id)],
        queue="default",
    )
    return SingleResponse(data=QueuedSyncRead(queued=True))


@router.delete(
    "/github/installations/{installation_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_github_installation(
    ctx: GithubInstallationContext = Depends(
        load_github_installation_for_user(MembershipRole.ADMIN)
    ),
    db: Session = Depends(get_db),
) -> None:
    """Disconnect a linked GitHub App installation from the organization."""
    db.delete(ctx.installation)
    db.commit()


@router.get(
    "/github/installations/{installation_id}/repositories",
    response_model=SingleResponse[list[RepositoryRead]],
)
def list_installation_repositories(
    ctx: GithubInstallationContext = Depends(
        load_github_installation_for_user(MembershipRole.ADMIN)
    ),
    db: Session = Depends(get_db),
) -> SingleResponse[list[RepositoryRead]]:
    """List repositories synced under a linked GitHub installation."""
    repos = github_queries.list_repositories_for_installation(db, ctx.installation.id)
    return SingleResponse(data=[github_service.to_repository_read(r) for r in repos])


@router.put("/projects/{project_id}/repository", response_model=SingleResponse[ProjectRead])
def connect_project_repository(
    payload: ConnectRepositoryRequest,
    ctx: ProjectContext = Depends(load_project_for_user(MembershipRole.ADMIN)),
    db: Session = Depends(get_db),
    request_ctx: AuditRequestContext = Depends(get_request_context),
) -> SingleResponse[ProjectRead]:
    """Connect a synced repository and deployment source mode to a project."""
    updated = github_service.connect_project_repository(
        db,
        project=ctx.project,
        actor=ctx.user,
        data=payload,
        request_ctx=request_ctx,
    )
    return SingleResponse(data=projects_service.to_project_read(updated, db=db))


@router.delete(
    "/projects/{project_id}/repository",
    status_code=status.HTTP_204_NO_CONTENT,
    response_model=None,
)
def disconnect_project_repository(
    ctx: ProjectContext = Depends(load_project_for_user(MembershipRole.ADMIN)),
    db: Session = Depends(get_db),
    request_ctx: AuditRequestContext = Depends(get_request_context),
) -> Response:
    """Disconnect repository and revert project deployment source to api_only."""
    github_service.disconnect_project_repository(
        db,
        project=ctx.project,
        actor=ctx.user,
        request_ctx=request_ctx,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.put(
    "/projects/{project_id}/code-access", response_model=SingleResponse[CodeAccessGrantRead]
)
def grant_project_code_access(
    payload: CodeAccessGrantRequest,
    ctx: ProjectContext = Depends(load_project_for_user(MembershipRole.ADMIN)),
    db: Session = Depends(get_db),
    redis_client: Redis = Depends(get_redis),
    request_ctx: AuditRequestContext = Depends(get_request_context),
) -> SingleResponse[CodeAccessGrantRead]:
    """Grant explicit read or read_write code access to a project's linked repository."""
    grant = github_service.grant_project_code_access(
        db,
        project=ctx.project,
        actor=ctx.user,
        data=payload,
        redis_client=redis_client,
        request_ctx=request_ctx,
    )
    return SingleResponse(data=github_service.to_code_access_grant_read(grant))


@router.delete(
    "/projects/{project_id}/code-access",
    status_code=status.HTTP_204_NO_CONTENT,
    response_model=None,
)
def revoke_project_code_access(
    ctx: ProjectContext = Depends(load_project_for_user(MembershipRole.ADMIN)),
    db: Session = Depends(get_db),
    redis_client: Redis = Depends(get_redis),
    request_ctx: AuditRequestContext = Depends(get_request_context),
) -> Response:
    """Revoke project code access, purge cached tokens, and schedule excerpt cleanup."""
    github_service.revoke_project_code_access(
        db,
        project=ctx.project,
        actor=ctx.user,
        redis_client=redis_client,
        request_ctx=request_ctx,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/webhooks/github",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=SingleResponse[WebhookAcceptedRead],
    dependencies=[
        Depends(rate_limit_dependency(scope="webhook_github", limit=600, window_seconds=60))
    ],
)
async def receive_core_github_webhook(
    request: Request,
    db: Session = Depends(get_db),
    x_hub_signature_256: str | None = Header(default=None),
    x_github_delivery: str | None = Header(default=None),
    x_github_event: str | None = Header(default=None),
) -> SingleResponse[WebhookAcceptedRead]:
    """Verify and accept StackWatch Core GitHub App webhook deliveries."""
    raw_body = await request.body()
    source_ip = request.client.host if request.client else None
    result = github_service.accept_webhook(
        db,
        app_kind=GithubAppKind.CORE,
        delivery_id=x_github_delivery,
        event=x_github_event,
        raw_body=raw_body,
        signature_header=x_hub_signature_256,
        source_ip=source_ip,
    )
    return SingleResponse(data=result)


@router.post(
    "/webhooks/github-code",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=SingleResponse[WebhookAcceptedRead],
    dependencies=[
        Depends(rate_limit_dependency(scope="webhook_github_code", limit=600, window_seconds=60))
    ],
)
async def receive_code_github_webhook(
    request: Request,
    db: Session = Depends(get_db),
    x_hub_signature_256: str | None = Header(default=None),
    x_github_delivery: str | None = Header(default=None),
    x_github_event: str | None = Header(default=None),
) -> SingleResponse[WebhookAcceptedRead]:
    """Verify and accept StackWatch Code Access GitHub App webhook deliveries."""
    raw_body = await request.body()
    source_ip = request.client.host if request.client else None
    result = github_service.accept_webhook(
        db,
        app_kind=GithubAppKind.CODE_ACCESS,
        delivery_id=x_github_delivery,
        event=x_github_event,
        raw_body=raw_body,
        signature_header=x_hub_signature_256,
        source_ip=source_ip,
    )
    return SingleResponse(data=result)
