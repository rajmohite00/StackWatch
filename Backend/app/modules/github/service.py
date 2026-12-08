"""GitHub App OAuth installation linking, repository sync, and webhook dispatch."""

from __future__ import annotations

import base64
import binascii
import json
import time
from typing import Any
from urllib.parse import quote
from uuid import UUID

import structlog
from redis import Redis
from redis.exceptions import RedisError
from sqlalchemy import String, column, select, table, update
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import after_commit, session_scope
from app.core.errors import (
    BadRequestError,
    ConflictError,
    ExternalServiceError,
    ForbiddenError,
    NotFoundError,
    PayloadTooLargeError,
    UnauthenticatedError,
    ValidationFailedError,
)
from app.core.redis_fallback import local_store
from app.core.security import generate_token, sign_value, verify_signed_value
from app.core.time import utcnow
from app.modules.audit import service as audit_service
from app.modules.audit.enums import ActorType
from app.modules.audit.schemas import AuditRequestContext
from app.modules.github import queries as github_queries
from app.modules.github.client import GitHubClient
from app.modules.github.enums import CodeAccessScope, GithubAppKind, WebhookDeliveryStatus
from app.modules.github.models import (
    CodeAccessGrant,
    GithubInstallation,
    GithubWebhookDelivery,
    Repository,
)
from app.modules.github.schemas import (
    CodeAccessGrantRead,
    CodeAccessGrantRequest,
    ConnectRepositoryRequest,
    GithubInstallationRead,
    RepositoryRead,
    WebhookAcceptedRead,
)
from app.modules.github.webhooks import verify_github_signature
from app.modules.organizations.enums import MembershipRole, has_min_role
from app.modules.organizations.models import Membership, Organization
from app.modules.projects.enums import DeploymentSourceMode
from app.modules.projects.models import Project
from app.modules.users.models import User
from app.workers.celery_app import celery_app

logger = structlog.get_logger(__name__)

_STATE_TTL_SECONDS = 600
_MAX_WEBHOOK_BYTES = 25 * 1024 * 1024


def encode_oauth_state(
    *,
    organization_id: UUID,
    user_id: UUID,
    app_kind: GithubAppKind,
    nonce: str,
    exp: int | None = None,
) -> str:
    """Encode and HMAC-sign OAuth installation state."""
    payload = {
        "org_id": str(organization_id),
        "user_id": str(user_id),
        "app": app_kind.value,
        "nonce": nonce,
        "exp": exp if exp is not None else int(time.time()) + _STATE_TTL_SECONDS,
    }
    raw_b64 = base64.urlsafe_b64encode(
        json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    ).decode("ascii")
    return sign_value(raw_b64)


def decode_and_verify_oauth_state(state: str) -> tuple[UUID, UUID, GithubAppKind, str]:
    """Verify HMAC signature and expiry of OAuth state token."""
    raw_b64 = verify_signed_value(state)
    if raw_b64 is None:
        raise BadRequestError(code="invalid_state", message="Invalid GitHub OAuth state.")
    try:
        padded = raw_b64 + "=" * (-len(raw_b64) % 4)
        parsed = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8"))
        org_id = UUID(str(parsed["org_id"]))
        user_id = UUID(str(parsed["user_id"]))
        app_kind = GithubAppKind(str(parsed["app"]))
        nonce = str(parsed["nonce"])
        exp = int(parsed["exp"])
    except (ValueError, KeyError, TypeError, binascii.Error, json.JSONDecodeError) as exc:
        raise BadRequestError(
            code="invalid_state", message="Malformed GitHub OAuth state."
        ) from exc

    if exp < int(time.time()) or not nonce:
        raise BadRequestError(code="state_expired", message="GitHub OAuth state has expired.")
    return org_id, user_id, app_kind, nonce


def _store_oauth_nonce(redis_client: Redis | None, nonce: str) -> None:
    """Remember a single-use OAuth state nonce (Redis, or in-process when Redis is down)."""
    if redis_client is not None:
        try:
            redis_client.set(f"gh:oauth:nonce:{nonce}", "1", ex=_STATE_TTL_SECONDS)
            return
        except RedisError:
            logger.warning("github.nonce_redis_unavailable_using_local_store")
    local_store.set_nx(f"gh:oauth:nonce:{nonce}", _STATE_TTL_SECONDS)


def _consume_oauth_nonce(redis_client: Redis | None, nonce: str) -> bool:
    """Consume a nonce exactly once. Returns False when unknown, expired or reused."""
    key = f"gh:oauth:nonce:{nonce}"
    if redis_client is not None:
        try:
            if redis_client.delete(key) == 1:
                return True
        except RedisError:
            logger.warning("github.nonce_redis_unavailable_using_local_store")
    return local_store.pop(key)


def generate_install_url(
    *,
    organization_id: UUID,
    user_id: UUID,
    app_kind: GithubAppKind,
    redis_client: Redis | None,
) -> str:
    """Create a GitHub App installation URL protected by a single-use state nonce."""
    settings = get_settings()
    if not settings.feature_github:
        raise ForbiddenError(code="feature_disabled", message="GitHub integration is disabled.")

    slug = (
        settings.github_app_slug.strip()
        if app_kind == GithubAppKind.CORE
        else settings.github_code_app_slug.strip()
    )
    if not slug:
        raise BadRequestError(
            code="github_not_configured",
            message=f"GitHub '{app_kind.value}' app slug is not configured.",
        )

    nonce = generate_token(16)
    _store_oauth_nonce(redis_client, nonce)

    state = encode_oauth_state(
        organization_id=organization_id,
        user_id=user_id,
        app_kind=app_kind,
        nonce=nonce,
    )
    web_base = settings.github_web_base_url.rstrip("/")
    return f"{web_base}/apps/{slug}/installations/new?state={quote(state)}"


def complete_oauth_callback(
    db: Session,
    *,
    user: User,
    redis_client: Redis | None,
    code: str | None,
    installation_id: int | None,
    setup_action: str | None,
    state: str | None,
    request_ctx: AuditRequestContext | None = None,
) -> str:
    """Validate OAuth callback, verify user access, upsert installation, and return redirect URL."""
    settings = get_settings()
    app_url = settings.public_app_url.rstrip("/")

    if not state:
        return f"{app_url}/?github_error=missing_state"

    try:
        org_id, state_user_id, app_kind, nonce = decode_and_verify_oauth_state(state)
    except BadRequestError as exc:
        return f"{app_url}/?github_error={exc.code}"

    org = db.get(Organization, org_id)
    if org is None or org.deleted_at is not None:
        return f"{app_url}/?github_error=org_not_found"

    base_redirect = f"{app_url}/o/{org.slug}/integrations"

    if state_user_id != user.id:
        return f"{base_redirect}?github_error=user_mismatch"

    membership = db.scalar(
        select(Membership).where(
            Membership.organization_id == org.id,
            Membership.user_id == user.id,
        )
    )
    if membership is None or not has_min_role(membership.role, MembershipRole.ADMIN):
        return f"{base_redirect}?github_error=forbidden"

    if not _consume_oauth_nonce(redis_client, nonce):
        return f"{base_redirect}?github_error=state_reused"

    if setup_action == "request" and installation_id is None:
        return f"{base_redirect}?github=requested"

    if not code or installation_id is None:
        return f"{base_redirect}?github_error=missing_parameters"

    client = GitHubClient(app_kind)
    try:
        user_token = client.exchange_oauth_code(code)
        accessible_ids = client.list_user_installations(user_token)
    except ExternalServiceError:
        return f"{base_redirect}?github_error=oauth_failed"

    if installation_id not in accessible_ids:
        audit_service.record(
            db,
            organization_id=org.id,
            actor_type=ActorType.USER,
            actor_user_id=user.id,
            action="github.installation_link_rejected",
            target_type="github_installation",
            target_id=str(installation_id),
            metadata={"reason": "installation_not_accessible", "app_kind": app_kind.value},
            request_ctx=request_ctx,
        )
        return f"{base_redirect}?github_error=installation_not_accessible"

    existing = github_queries.get_installation_by_external_id(
        db, app_kind=app_kind, github_installation_id=installation_id
    )
    if existing is not None and existing.removed_at is None and existing.organization_id != org.id:
        audit_service.record(
            db,
            organization_id=org.id,
            actor_type=ActorType.USER,
            actor_user_id=user.id,
            action="github.installation_link_rejected",
            target_type="github_installation",
            target_id=str(installation_id),
            metadata={"reason": "installation_already_linked", "app_kind": app_kind.value},
            request_ctx=request_ctx,
        )
        return f"{base_redirect}?github_error=installation_already_linked"

    try:
        gh_data = client.get_installation(installation_id)
    except ExternalServiceError:
        return f"{base_redirect}?github_error=github_api_error"

    raw_account = gh_data.get("account")
    account: dict[str, Any] = raw_account if isinstance(raw_account, dict) else {}
    account_login = str(account.get("login") or "github-account")[:100]
    account_type = str(account.get("type") or "Organization")[:20]
    account_github_id = int(account.get("id") or 0)
    repo_selection = str(gh_data.get("repository_selection") or "selected")[:10]
    permissions = (
        dict(gh_data.get("permissions", {})) if isinstance(gh_data.get("permissions"), dict) else {}
    )

    if existing is None:
        installation = GithubInstallation(
            organization_id=org.id,
            app_kind=app_kind,
            github_installation_id=installation_id,
            account_login=account_login,
            account_type=account_type,
            account_github_id=account_github_id,
            repository_selection=repo_selection,
            permissions=permissions,
            installed_by_user_id=user.id,
        )
        db.add(installation)
    else:
        installation = existing
        installation.organization_id = org.id
        installation.account_login = account_login
        installation.account_type = account_type
        installation.account_github_id = account_github_id
        installation.repository_selection = repo_selection
        installation.permissions = permissions
        installation.installed_by_user_id = user.id
        installation.removed_at = None
        installation.suspended_at = None

    db.flush()
    audit_service.record(
        db,
        organization_id=org.id,
        actor_type=ActorType.USER,
        actor_user_id=user.id,
        action="github.installation_linked",
        target_type="github_installation",
        target_id=str(installation.id),
        metadata={"app_kind": app_kind.value, "account_login": account_login},
        request_ctx=request_ctx,
    )

    inst_id_str = str(installation.id)
    after_commit(
        db,
        lambda: celery_app.send_task(
            "github.sync_installation",
            args=[inst_id_str],
            queue="default",
        ),
    )
    return f"{base_redirect}?github=connected"


def _upsert_repo_record(
    db: Session,
    *,
    installation: GithubInstallation,
    repo_data: dict[str, Any],
) -> Repository | None:
    gh_repo_id = repo_data.get("id")
    full_name = repo_data.get("full_name")
    if not isinstance(gh_repo_id, int) or not isinstance(full_name, str) or not full_name:
        return None

    default_branch = str(repo_data.get("default_branch") or "main")[:255]
    is_private = bool(repo_data.get("private", False))
    html_url = str(repo_data.get("html_url") or f"https://github.com/{full_name}")[:500]
    is_archived = bool(repo_data.get("archived", False))

    repo = db.scalar(
        select(Repository).where(
            Repository.organization_id == installation.organization_id,
            Repository.github_repo_id == gh_repo_id,
        )
    )
    if repo is None:
        repo = Repository(
            organization_id=installation.organization_id,
            github_repo_id=gh_repo_id,
            full_name=full_name[:200],
            default_branch=default_branch,
            is_private=is_private,
            html_url=html_url,
            is_archived=is_archived,
        )
        db.add(repo)
    else:
        repo.full_name = full_name[:200]
        repo.default_branch = default_branch
        repo.is_private = is_private
        repo.html_url = html_url
        repo.is_archived = is_archived
        repo.removed_at = None

    if installation.app_kind == GithubAppKind.CORE:
        repo.core_installation_id = installation.id
    else:
        repo.code_installation_id = installation.id
    db.flush()
    return repo


def sync_installation_repositories(
    db: Session,
    *,
    installation_id: UUID,
    redis_client: Redis | None = None,
) -> int:
    """Synchronize accessible repositories from GitHub for a linked installation."""
    installation = db.get(GithubInstallation, installation_id)
    if installation is None or installation.removed_at is not None:
        return 0

    client = GitHubClient(installation.app_kind)
    remote_repos = client.list_installation_repositories(
        installation.github_installation_id,
        redis_client=redis_client,
    )

    seen_github_ids: set[int] = set()
    for item in remote_repos:
        repo = _upsert_repo_record(db, installation=installation, repo_data=item)
        if repo is not None:
            seen_github_ids.add(repo.github_repo_id)

    # Clear coverage for repositories no longer covered by this installation
    covered_col = (
        Repository.core_installation_id
        if installation.app_kind == GithubAppKind.CORE
        else Repository.code_installation_id
    )
    existing_covered = db.scalars(select(Repository).where(covered_col == installation.id)).all()
    now = utcnow()
    for repo in existing_covered:
        if repo.github_repo_id not in seen_github_ids:
            if installation.app_kind == GithubAppKind.CORE:
                repo.core_installation_id = None
            else:
                repo.code_installation_id = None
            if repo.core_installation_id is None and repo.code_installation_id is None:
                repo.removed_at = now
    db.flush()
    return len(seen_github_ids)


def to_installation_read(db: Session, inst: GithubInstallation) -> GithubInstallationRead:
    """Serialize GithubInstallation with live repository count."""
    return GithubInstallationRead(
        id=inst.id,
        organization_id=inst.organization_id,
        app_kind=inst.app_kind,
        github_installation_id=inst.github_installation_id,
        account_login=inst.account_login,
        account_type=inst.account_type,
        repository_selection=inst.repository_selection,
        suspended_at=inst.suspended_at,
        removed_at=inst.removed_at,
        repository_count=github_queries.count_repositories_for_installation(db, inst.id),
        created_at=inst.created_at,
    )


def to_repository_read(repo: Repository) -> RepositoryRead:
    """Serialize Repository with covered_by app kinds."""
    covered_by: list[GithubAppKind] = []
    if repo.core_installation_id is not None:
        covered_by.append(GithubAppKind.CORE)
    if repo.code_installation_id is not None:
        covered_by.append(GithubAppKind.CODE_ACCESS)
    return RepositoryRead(
        id=repo.id,
        github_repo_id=repo.github_repo_id,
        full_name=repo.full_name,
        default_branch=repo.default_branch,
        is_private=repo.is_private,
        html_url=repo.html_url,
        is_archived=repo.is_archived,
        covered_by=covered_by,
    )


def connect_project_repository(
    db: Session,
    *,
    project: Project,
    actor: User,
    data: ConnectRepositoryRequest,
    request_ctx: AuditRequestContext | None = None,
) -> Project:
    """Attach a synced repository and deployment source configuration to a project."""
    repo = db.get(Repository, data.repository_id)
    if (
        repo is None
        or repo.removed_at is not None
        or repo.organization_id != project.organization_id
    ):
        raise NotFoundError("Repository not found.")

    if data.deployment_source == DeploymentSourceMode.WORKFLOW_RUNS and not (
        data.deployment_workflow_name and data.deployment_workflow_name.strip()
    ):
        raise ValidationFailedError(
            message="deployment_workflow_name is required when deployment_source is workflow_runs.",
            details={
                "fields": [
                    {
                        "field": "deployment_workflow_name",
                        "message": "Provide the GitHub Actions workflow name.",
                    }
                ]
            },
        )

    branch: str | None
    if data.deployment_source == DeploymentSourceMode.PUSH_TO_BRANCH and not (
        data.deployment_branch and data.deployment_branch.strip()
    ):
        branch = repo.default_branch
    else:
        branch = (
            data.deployment_branch.strip()
            if data.deployment_branch and data.deployment_branch.strip()
            else None
        )

    if (
        data.deployment_source == DeploymentSourceMode.PUSH_TO_BRANCH
        and repo.code_installation_id is None
    ):
        raise ConflictError(
            code="code_access_required",
            message="Push-to-branch deployments require the StackWatch Code Access GitHub App.",
        )

    project.repository_id = repo.id
    project.deployment_source = data.deployment_source
    project.deployment_branch = branch
    project.deployment_workflow_name = (
        data.deployment_workflow_name.strip()
        if data.deployment_workflow_name and data.deployment_workflow_name.strip()
        else None
    )
    db.flush()

    audit_service.record(
        db,
        organization_id=project.organization_id,
        actor_type=ActorType.USER,
        actor_user_id=actor.id,
        action="repository.connected",
        target_type="project",
        target_id=str(project.id),
        metadata={
            "repository_id": str(repo.id),
            "full_name": repo.full_name,
            "deployment_source": data.deployment_source.value,
        },
        request_ctx=request_ctx,
    )
    return project


def disconnect_project_repository(
    db: Session,
    *,
    project: Project,
    actor: User,
    request_ctx: AuditRequestContext | None = None,
) -> None:
    """Detach repository, revoke any active code access grant, and reset deployment source."""
    prev_repo_id = str(project.repository_id) if project.repository_id else None
    active_grant = github_queries.get_active_grant_for_project(db, project.id)
    if active_grant is not None:
        revoke_project_code_access(
            db,
            project=project,
            actor=actor,
            actor_type=ActorType.USER,
            request_ctx=request_ctx,
        )
    project.repository_id = None
    project.deployment_source = DeploymentSourceMode.API_ONLY
    project.deployment_branch = None
    project.deployment_workflow_name = None
    db.flush()

    audit_service.record(
        db,
        organization_id=project.organization_id,
        actor_type=ActorType.USER,
        actor_user_id=actor.id,
        action="repository.disconnected",
        target_type="project",
        target_id=str(project.id),
        metadata={"previous_repository_id": prev_repo_id},
        request_ctx=request_ctx,
    )


def to_code_access_grant_read(grant: CodeAccessGrant) -> CodeAccessGrantRead:
    """Serialize a CodeAccessGrant ORM row."""
    return CodeAccessGrantRead(
        id=grant.id,
        organization_id=grant.organization_id,
        project_id=grant.project_id,
        repository_id=grant.repository_id,
        scope=grant.scope,
        granted_by_user_id=grant.granted_by_user_id,
        granted_at=grant.granted_at,
        revoked_at=grant.revoked_at,
    )


def get_active_code_access_context(
    db: Session,
    *,
    project_id: UUID,
    min_scope: CodeAccessScope = CodeAccessScope.READ,
) -> tuple[CodeAccessGrant, Repository, GithubInstallation] | None:
    """Return active (grant, repository, code_installation) when valid and un-suspended."""
    grant = github_queries.get_active_grant_for_project(db, project_id)
    if grant is None:
        return None
    if min_scope == CodeAccessScope.READ_WRITE and grant.scope != CodeAccessScope.READ_WRITE:
        return None
    repo = db.get(Repository, grant.repository_id)
    if repo is None or repo.removed_at is not None or repo.code_installation_id is None:
        return None
    inst = db.get(GithubInstallation, repo.code_installation_id)
    if inst is None or inst.removed_at is not None or inst.suspended_at is not None:
        return None
    return grant, repo, inst


def grant_project_code_access(
    db: Session,
    *,
    project: Project,
    actor: User,
    data: CodeAccessGrantRequest,
    redis_client: Redis | None = None,
    request_ctx: AuditRequestContext | None = None,
) -> CodeAccessGrant:
    """Authorize read or read_write code access after explicit disclosure acknowledgement."""
    if not data.acknowledge:
        raise ValidationFailedError(
            message="You must acknowledge the source code disclosure before granting access.",
            details={
                "fields": [
                    {
                        "field": "acknowledge",
                        "message": "Explicit acknowledgement is required.",
                    }
                ]
            },
        )
    if project.repository_id is None:
        raise ForbiddenError(
            code="code_access_required",
            message="Connect a repository to this project before granting code access.",
        )
    repo = db.get(Repository, project.repository_id)
    if repo is None or repo.removed_at is not None or repo.code_installation_id is None:
        raise ForbiddenError(
            code="code_access_required",
            message="StackWatch Code Access App must cover the connected repository.",
        )
    inst = db.get(GithubInstallation, repo.code_installation_id)
    if inst is None or inst.removed_at is not None or inst.suspended_at is not None:
        raise ForbiddenError(
            code="code_access_required",
            message="StackWatch Code Access installation is inactive or suspended.",
        )

    now = utcnow()
    existing = github_queries.get_active_grant_for_project(db, project.id)
    if existing is not None:
        if existing.repository_id == repo.id and existing.scope == data.scope:
            return existing
        existing.revoked_at = now
        existing.revoked_by_user_id = actor.id
        db.flush()
        GitHubClient(GithubAppKind.CODE_ACCESS).purge_cached_read_tokens(
            redis_client, inst.github_installation_id, repo.full_name
        )

    grant = CodeAccessGrant(
        organization_id=project.organization_id,
        project_id=project.id,
        repository_id=repo.id,
        scope=data.scope,
        granted_by_user_id=actor.id,
        granted_at=now,
    )
    db.add(grant)
    db.flush()

    audit_service.record(
        db,
        organization_id=project.organization_id,
        actor_type=ActorType.USER,
        actor_user_id=actor.id,
        action="code_access.granted",
        target_type="code_access_grant",
        target_id=str(grant.id),
        metadata={
            "project_id": str(project.id),
            "repository_id": str(repo.id),
            "scope": data.scope.value,
        },
        request_ctx=request_ctx,
    )
    return grant


def _revoke_grant_row(
    db: Session,
    *,
    grant: CodeAccessGrant,
    actor_id: UUID | None,
    actor_type: ActorType,
    redis_client: Redis | None = None,
    request_ctx: AuditRequestContext | None = None,
    now: Any = None,
) -> None:
    ts = now or utcnow()
    grant.revoked_at = ts
    grant.revoked_by_user_id = actor_id

    repo = db.get(Repository, grant.repository_id)
    if repo is not None and repo.code_installation_id is not None:
        inst = db.get(GithubInstallation, repo.code_installation_id)
        if inst is not None:
            GitHubClient(GithubAppKind.CODE_ACCESS).purge_cached_read_tokens(
                redis_client, inst.github_installation_id, repo.full_name
            )

    audit_service.record(
        db,
        organization_id=grant.organization_id,
        actor_type=actor_type,
        actor_user_id=actor_id,
        action="code_access.revoked",
        target_type="code_access_grant",
        target_id=str(grant.id),
        metadata={
            "project_id": str(grant.project_id),
            "repository_id": str(grant.repository_id),
            "scope": grant.scope.value,
        },
        request_ctx=request_ctx,
    )

    proj_id_str = str(grant.project_id)
    after_commit(
        db,
        lambda: celery_app.send_task(
            "github.purge_revoked_excerpts",
            args=[proj_id_str],
            queue="default",
        ),
    )


def revoke_project_code_access(
    db: Session,
    *,
    project: Project,
    actor: User | None,
    actor_type: ActorType = ActorType.USER,
    redis_client: Redis | None = None,
    request_ctx: AuditRequestContext | None = None,
) -> None:
    """Revoke active project code access grant, purge cached tokens, and scrub excerpts."""
    grant = github_queries.get_active_grant_for_project(db, project.id)
    if grant is None:
        return
    _revoke_grant_row(
        db,
        grant=grant,
        actor_id=actor.id if actor else None,
        actor_type=actor_type,
        redis_client=redis_client,
        request_ctx=request_ctx,
    )
    db.flush()


def purge_revoked_source_excerpts(db: Session, *, project_id: UUID) -> int:
    """Scrub source_file evidence items inside ai_analyses for a project after revocation."""
    ai_tbl = table(
        "ai_analyses",
        column("id"),
        column("incident_id"),
        column("evidence", JSONB().with_variant(String, "sqlite")),
        column("used_source_code"),
    )
    inc_tbl = table("incidents", column("id"), column("project_id"))
    rows = db.execute(
        select(ai_tbl.c.id, ai_tbl.c.evidence)
        .join(inc_tbl, inc_tbl.c.id == ai_tbl.c.incident_id)
        .where(inc_tbl.c.project_id == project_id, ai_tbl.c.used_source_code.is_(True))
    ).all()

    updated = 0
    for aid, evidence in rows:
        if not isinstance(evidence, list):
            continue
        changed = False
        cleaned_items: list[dict[str, Any]] = []
        for item in evidence:
            if not isinstance(item, dict):
                continue
            if item.get("kind") == "source_file":
                cleaned_items.append(
                    {
                        **item,
                        "data": {"expired": True, "reason": "[expired]"},
                    }
                )
                changed = True
            else:
                cleaned_items.append(item)
        if changed:
            db.execute(update(ai_tbl).where(ai_tbl.c.id == aid).values(evidence=cleaned_items))
            updated += 1
    db.flush()
    return updated


def accept_webhook(
    db: Session,
    *,
    app_kind: GithubAppKind,
    delivery_id: str | None,
    event: str | None,
    raw_body: bytes,
    signature_header: str | None,
    source_ip: str | None = None,
) -> WebhookAcceptedRead:
    """Verify HMAC signature, deduplicate delivery_id, persist payload, and enqueue worker."""
    if len(raw_body) > _MAX_WEBHOOK_BYTES:
        raise PayloadTooLargeError("Webhook payload exceeds 25 MB limit.")

    settings = get_settings()
    if app_kind == GithubAppKind.CORE:
        primary = settings.github_webhook_secret.get_secret_value()
        previous = settings.github_webhook_secret_previous.get_secret_value()
    else:
        primary = settings.github_code_webhook_secret.get_secret_value()
        previous = settings.github_code_webhook_secret_previous.get_secret_value()

    if not verify_github_signature(
        raw_body=raw_body,
        signature_header=signature_header,
        primary_secret=primary,
        previous_secret=previous,
    ):
        logger.warning(
            "github.webhook_invalid_signature",
            app_kind=app_kind.value,
            delivery_id=delivery_id,
            source_ip=source_ip,
        )
        with session_scope() as audit_db:
            audit_service.record(
                audit_db,
                organization_id=None,
                actor_type=ActorType.SYSTEM,
                actor_user_id=None,
                action="security.webhook_signature_invalid",
                target_type="github_webhook",
                target_id=delivery_id,
                metadata={"app_kind": app_kind.value, "ip": source_ip},
            )
        raise UnauthenticatedError(
            code="invalid_signature",
            message="Webhook signature verification failed.",
        )

    if not delivery_id or not event:
        raise BadRequestError(
            code="missing_headers",
            message="Missing X-GitHub-Delivery or X-GitHub-Event header.",
        )

    try:
        payload = json.loads(raw_body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise BadRequestError(
            code="invalid_json", message="Malformed JSON webhook payload."
        ) from exc

    if not isinstance(payload, dict):
        raise BadRequestError(code="invalid_json", message="Webhook payload must be a JSON object.")

    action = str(payload["action"])[:50] if isinstance(payload.get("action"), str) else None
    inst_obj = payload.get("installation")
    gh_inst_id = (
        int(inst_obj["id"])
        if isinstance(inst_obj, dict) and isinstance(inst_obj.get("id"), int)
        else None
    )

    stmt = (
        pg_insert(GithubWebhookDelivery)
        .values(
            delivery_id=delivery_id[:100],
            app_kind=app_kind,
            event=event[:50],
            action=action,
            github_installation_id=gh_inst_id,
            payload=payload,
            status=WebhookDeliveryStatus.RECEIVED,
        )
        .on_conflict_do_nothing(index_elements=["delivery_id"])
        .returning(GithubWebhookDelivery.id)
    )
    inserted_id = db.scalar(stmt)
    if inserted_id is None:
        return WebhookAcceptedRead(accepted=True, duplicate=True)

    did = delivery_id[:100]
    after_commit(
        db,
        lambda: celery_app.send_task("github.process_webhook", args=[did], queue="default"),
    )
    return WebhookAcceptedRead(accepted=True, duplicate=False)


def process_webhook_delivery(
    db: Session,
    delivery_id: str,
    *,
    redis_client: Redis | None = None,
) -> str:
    """Process a persisted GitHub webhook delivery by event type."""
    delivery = github_queries.get_webhook_delivery_by_id(db, delivery_id)
    if delivery is None:
        return "missing"
    if delivery.status != WebhookDeliveryStatus.RECEIVED:
        return delivery.status.value

    event = delivery.event
    action = delivery.action
    payload = delivery.payload if isinstance(delivery.payload, dict) else {}
    now = utcnow()

    if event in ("deployment", "deployment_status", "workflow_run", "push"):
        after_commit(
            db,
            lambda: celery_app.send_task(
                "deployments.process_webhook_event",
                args=[delivery.delivery_id],
                queue="default",
            ),
        )
        return "delegated_to_deployments"

    if delivery.app_kind == GithubAppKind.CODE_ACCESS and event in (
        "pull_request",
        "check_suite",
        "check_run",
        "status",
    ):
        after_commit(
            db,
            lambda: celery_app.send_task(
                "suggestions.process_webhook_event",
                args=[delivery.delivery_id],
                queue="webhooks",
            ),
        )
        return "delegated_to_suggestions"

    inst = (
        github_queries.get_installation_by_external_id(
            db,
            app_kind=delivery.app_kind,
            github_installation_id=delivery.github_installation_id,
        )
        if delivery.github_installation_id is not None
        else None
    )

    if event == "github_app_authorization" and action == "revoked":
        audit_service.record(
            db,
            organization_id=None,
            actor_type=ActorType.GITHUB,
            actor_user_id=None,
            action="github.authorization_revoked",
            target_type="github_webhook",
            target_id=delivery.delivery_id,
        )
        delivery.status = WebhookDeliveryStatus.PROCESSED
        delivery.processed_at = now
        return delivery.status.value

    if inst is None or inst.removed_at is not None:
        delivery.status = WebhookDeliveryStatus.IGNORED
        delivery.processed_at = now
        return delivery.status.value

    if event == "installation":
        if action == "deleted":
            inst.removed_at = now
            repos = db.scalars(
                select(Repository).where(
                    Repository.organization_id == inst.organization_id,
                    (Repository.core_installation_id == inst.id)
                    | (Repository.code_installation_id == inst.id),
                )
            ).all()
            for repo in repos:
                if inst.app_kind == GithubAppKind.CORE:
                    repo.core_installation_id = None
                else:
                    repo.code_installation_id = None
                if repo.core_installation_id is None and repo.code_installation_id is None:
                    repo.removed_at = now
            if inst.app_kind == GithubAppKind.CODE_ACCESS and repos:
                active_grants = github_queries.list_active_grants_for_repositories(
                    db, [r.id for r in repos]
                )
                for grant in active_grants:
                    _revoke_grant_row(
                        db,
                        grant=grant,
                        actor_id=None,
                        actor_type=ActorType.GITHUB,
                        redis_client=redis_client,
                        now=now,
                    )
            audit_service.record(
                db,
                organization_id=inst.organization_id,
                actor_type=ActorType.GITHUB,
                actor_user_id=None,
                action="github.installation_removed",
                target_type="github_installation",
                target_id=str(inst.id),
            )
        elif action == "suspend":
            inst.suspended_at = now
            if inst.app_kind == GithubAppKind.CODE_ACCESS:
                repos = list(
                    db.scalars(
                        select(Repository).where(
                            Repository.organization_id == inst.organization_id,
                            Repository.code_installation_id == inst.id,
                        )
                    ).all()
                )
                for repo in repos:
                    GitHubClient(GithubAppKind.CODE_ACCESS).purge_cached_read_tokens(
                        redis_client, inst.github_installation_id, repo.full_name
                    )
        elif action == "unsuspend":
            inst.suspended_at = None
        elif action == "new_permissions_accepted":
            inst_obj = payload.get("installation")
            if isinstance(inst_obj, dict) and isinstance(inst_obj.get("permissions"), dict):
                inst.permissions = dict(inst_obj["permissions"])
        delivery.status = WebhookDeliveryStatus.PROCESSED
        delivery.processed_at = now
        return delivery.status.value

    if event == "installation_repositories":
        added = payload.get("repositories_added") or []
        removed = payload.get("repositories_removed") or []
        if isinstance(added, list):
            for item in added:
                if isinstance(item, dict):
                    _upsert_repo_record(db, installation=inst, repo_data=item)
        if isinstance(removed, list):
            removed_ids = {
                int(item["id"])
                for item in removed
                if isinstance(item, dict) and isinstance(item.get("id"), int)
            }
            if removed_ids:
                to_update = db.scalars(
                    select(Repository).where(
                        Repository.organization_id == inst.organization_id,
                        Repository.github_repo_id.in_(removed_ids),
                    )
                ).all()
                for repo in to_update:
                    if inst.app_kind == GithubAppKind.CORE:
                        repo.core_installation_id = None
                    else:
                        repo.code_installation_id = None
                    if repo.core_installation_id is None and repo.code_installation_id is None:
                        repo.removed_at = now
                if inst.app_kind == GithubAppKind.CODE_ACCESS:
                    for grant in github_queries.list_active_grants_for_repositories(
                        db, [r.id for r in to_update]
                    ):
                        _revoke_grant_row(
                            db,
                            grant=grant,
                            actor_id=None,
                            actor_type=ActorType.GITHUB,
                            redis_client=redis_client,
                            now=now,
                        )
        delivery.status = WebhookDeliveryStatus.PROCESSED
        delivery.processed_at = now
        return delivery.status.value

    if event == "repository":
        repo_obj = payload.get("repository")
        if isinstance(repo_obj, dict) and isinstance(repo_obj.get("id"), int):
            existing_repo = db.scalar(
                select(Repository).where(
                    Repository.organization_id == inst.organization_id,
                    Repository.github_repo_id == int(repo_obj["id"]),
                )
            )
            if existing_repo is not None:
                if action == "transferred":
                    existing_repo.core_installation_id = None
                    existing_repo.code_installation_id = None
                    existing_repo.removed_at = now
                else:
                    if isinstance(repo_obj.get("full_name"), str):
                        existing_repo.full_name = repo_obj["full_name"][:200]
                    if "archived" in repo_obj:
                        existing_repo.is_archived = bool(repo_obj.get("archived"))
        delivery.status = WebhookDeliveryStatus.PROCESSED
        delivery.processed_at = now
        return delivery.status.value

    delivery.status = WebhookDeliveryStatus.IGNORED
    delivery.processed_at = now
    return delivery.status.value
