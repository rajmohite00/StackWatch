"""Project and deploy token business logic."""

from __future__ import annotations

import re
import secrets
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import ConflictError, ForbiddenError, LimitReachedError, NotFoundError
from app.core.netguard import validate_url
from app.core.security import generate_token, hash_token
from app.core.time import utcnow
from app.modules.audit import service as audit_service
from app.modules.audit.enums import ActorType
from app.modules.audit.schemas import AuditRequestContext
from app.modules.organizations.enums import MembershipRole
from app.modules.organizations.models import Organization
from app.modules.projects import queries as project_queries
from app.modules.projects.models import Project, ProjectDeployToken
from app.modules.projects.schemas import (
    OrganizationOverviewRead,
    OverviewKpisRead,
    ProjectCreate,
    ProjectRead,
    ProjectStatusSummaryRead,
    ProjectSummaryRead,
    ProjectUpdate,
    ProjectUptimeRead,
)
from app.modules.users.models import User

_DEPLOY_TOKEN_PREFIX_CHARS = "abcdefghijklmnopqrstuvwxyz0123456789"  # noqa: S105


def _build_unique_project_slug(db: Session, org_id: UUID, name: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    if len(base) < 3:
        base = "project"
    base = base[:38].strip("-") or "project"

    candidate = base
    for _ in range(5):
        exists = db.scalar(
            select(Project.id).where(
                Project.organization_id == org_id,
                Project.slug == candidate,
                Project.deleted_at.is_(None),
            )
        )
        if exists is None:
            return candidate
        candidate = f"{base[:39]}-{secrets.token_hex(3)}"
    return f"proj-{secrets.token_hex(6)}"


def to_project_read(project: Project) -> ProjectRead:
    """Map a Project ORM model to ProjectRead."""
    return ProjectRead(
        id=project.id,
        organization_id=project.organization_id,
        name=project.name,
        slug=project.slug,
        description=project.description,
        production_url=project.production_url,
        environment=project.environment,
        ai_enabled=project.ai_enabled,
        created_at=project.created_at,
    )


def create_project(
    db: Session,
    org: Organization,
    user: User,
    data: ProjectCreate,
    *,
    request_ctx: AuditRequestContext | None = None,
) -> Project:
    """Create a project inside an organization. Caller verified role >= member."""
    settings = get_settings()
    max_projects = int(org.limits.get("projects_per_organization", settings.limit_projects_per_org))
    if project_queries.count_org_projects(db, org.id) >= max_projects:
        raise LimitReachedError("Organization project limit reached.")

    if data.production_url is not None and data.production_url.strip():
        validate_url(
            data.production_url.strip(),
            allow_private=settings.check_allow_private_targets,
        )
        prod_url: str | None = data.production_url.strip()
    else:
        prod_url = None

    if data.slug is not None:
        existing = db.scalar(
            select(Project.id).where(
                Project.organization_id == org.id,
                Project.slug == data.slug,
                Project.deleted_at.is_(None),
            )
        )
        if existing is not None:
            raise ConflictError(code="slug_taken", message="Project slug is already taken.")
        slug = data.slug
    else:
        slug = _build_unique_project_slug(db, org.id, data.name)

    project = Project(
        organization_id=org.id,
        name=data.name.strip(),
        slug=slug,
        description=data.description.strip() if data.description else None,
        production_url=prod_url,
        environment=data.environment.strip(),
    )
    db.add(project)
    db.flush()

    audit_service.record(
        db,
        organization_id=org.id,
        actor_type=ActorType.USER,
        actor_user_id=user.id,
        action="project.created",
        target_type="project",
        target_id=str(project.id),
        metadata={"slug": project.slug, "environment": project.environment},
        request_ctx=request_ctx,
    )
    return project


def update_project(
    db: Session,
    project: Project,
    user: User,
    actor_role: MembershipRole,
    data: ProjectUpdate,
    *,
    request_ctx: AuditRequestContext | None = None,
) -> Project:
    """Update project fields. Changing ai_enabled requires role >= admin."""
    if data.ai_enabled is not None and actor_role not in (
        MembershipRole.OWNER,
        MembershipRole.ADMIN,
    ):
        raise ForbiddenError(message="Only admins or owners can change AI settings.")

    settings = get_settings()
    if data.name is not None:
        project.name = data.name.strip()
    if data.description is not None:
        project.description = data.description.strip() or None
    if data.production_url is not None:
        cleaned = data.production_url.strip()
        if cleaned:
            validate_url(cleaned, allow_private=settings.check_allow_private_targets)
            project.production_url = cleaned
        else:
            project.production_url = None
    if data.environment is not None:
        project.environment = data.environment.strip()
    if data.ai_enabled is not None:
        project.ai_enabled = data.ai_enabled

    db.flush()
    _ = request_ctx
    return project


def delete_project(
    db: Session,
    project: Project,
    user: User,
    *,
    request_ctx: AuditRequestContext | None = None,
) -> None:
    """Soft-delete a project. Caller verified role >= admin."""
    project.deleted_at = utcnow()
    db.flush()
    audit_service.record(
        db,
        organization_id=project.organization_id,
        actor_type=ActorType.USER,
        actor_user_id=user.id,
        action="project.deleted",
        target_type="project",
        target_id=str(project.id),
        metadata={"slug": project.slug},
        request_ctx=request_ctx,
    )


def get_summary(
    db: Session,
    project: Project,
    *,
    tz: str = "UTC",
) -> ProjectSummaryRead:
    """Build project summary (monitor/deployment/incident metrics populated in Phases 3-5)."""
    _ = (db, project, tz)
    return ProjectSummaryRead(
        status="unknown",
        uptime=ProjectUptimeRead(),
        uptime_days=[],
        monitors=[],
        latest_deployment=None,
        open_incident_count=0,
    )


def get_organization_overview(db: Session, org: Organization) -> OrganizationOverviewRead:
    """Build organization overview payload."""
    projects = project_queries.list_projects_for_org(db, organization_id=org.id, limit=100)
    project_rows = [
        ProjectStatusSummaryRead(
            id=p.id,
            name=p.name,
            slug=p.slug,
            environment=p.environment,
        )
        for p in projects
    ]
    return OrganizationOverviewRead(
        projects=project_rows,
        open_incidents=[],
        recent_deployments=[],
        ssl_expiring=[],
        kpis=OverviewKpisRead(
            projects_total=len(project_rows),
            projects_operational=0,
            open_incidents=0,
            avg_response_ms_24h=None,
            ssl_expiring_count=0,
        ),
    )


def create_deploy_token(
    db: Session,
    project: Project,
    user: User,
    *,
    name: str,
    request_ctx: AuditRequestContext | None = None,
) -> tuple[ProjectDeployToken, str]:
    """Create a scoped deploy token and return (model, plaintext_token). Caller role >= admin."""
    prefix = "".join(secrets.choice(_DEPLOY_TOKEN_PREFIX_CHARS) for _ in range(8))
    secret = generate_token(24)
    plaintext = f"swd_{prefix}_{secret}"

    token = ProjectDeployToken(
        organization_id=project.organization_id,
        project_id=project.id,
        name=name.strip(),
        token_prefix=prefix,
        token_hash=hash_token(plaintext),
        created_by_user_id=user.id,
    )
    db.add(token)
    db.flush()

    audit_service.record(
        db,
        organization_id=project.organization_id,
        actor_type=ActorType.USER,
        actor_user_id=user.id,
        action="deploy_token.created",
        target_type="project_deploy_token",
        target_id=str(token.id),
        metadata={"project_id": str(project.id), "token_prefix": prefix},
        request_ctx=request_ctx,
    )
    return token, plaintext


def revoke_deploy_token(
    db: Session,
    project: Project,
    token_id: UUID,
    user: User,
    *,
    request_ctx: AuditRequestContext | None = None,
) -> None:
    """Revoke a deploy token belonging to the project. Caller verified role >= admin."""
    token = db.scalar(
        select(ProjectDeployToken).where(
            ProjectDeployToken.id == token_id,
            ProjectDeployToken.project_id == project.id,
            ProjectDeployToken.revoked_at.is_(None),
        )
    )
    if token is None:
        raise NotFoundError("Deploy token not found.")

    token.revoked_at = utcnow()
    db.flush()

    audit_service.record(
        db,
        organization_id=project.organization_id,
        actor_type=ActorType.USER,
        actor_user_id=user.id,
        action="deploy_token.revoked",
        target_type="project_deploy_token",
        target_id=str(token.id),
        metadata={"project_id": str(project.id), "token_prefix": token.token_prefix},
        request_ctx=request_ctx,
    )
