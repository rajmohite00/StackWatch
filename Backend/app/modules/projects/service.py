"""Project and deploy token business logic."""

from __future__ import annotations

import re
import secrets
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import column, select, table
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import (
    ConflictError,
    ForbiddenError,
    LimitReachedError,
    NotFoundError,
    UnauthenticatedError,
    ValidationFailedError,
)
from app.core.netguard import validate_url
from app.core.security import constant_time_compare, generate_token, hash_token
from app.core.time import format_iso_utc, utcnow
from app.modules.audit import service as audit_service
from app.modules.audit.enums import ActorType
from app.modules.audit.schemas import AuditRequestContext
from app.modules.organizations.enums import MembershipRole
from app.modules.organizations.models import Organization
from app.modules.projects import queries as project_queries
from app.modules.projects.enums import DeploymentSourceMode
from app.modules.projects.models import MaintenanceWindow, Project, ProjectDeployToken
from app.modules.projects.schemas import (
    MaintenanceWindowCreate,
    MaintenanceWindowRead,
    OrganizationOverviewRead,
    OverviewKpisRead,
    ProjectCreate,
    ProjectRead,
    ProjectStatusSummaryRead,
    ProjectSummaryRead,
    ProjectUpdate,
    ProjectUptimeRead,
    RegressionThresholdsRead,
    resolve_regression_thresholds,
)
from app.modules.users.models import User

_DEPLOY_TOKEN_PREFIX_CHARS = "abcdefghijklmnopqrstuvwxyz0123456789"  # noqa: S105


def _load_active_code_access(db: Session | None, project_id: UUID) -> dict[str, Any] | None:
    if db is None:
        return None
    grants_tbl = table(
        "code_access_grants",
        column("id"),
        column("project_id"),
        column("repository_id"),
        column("scope"),
        column("granted_at"),
        column("revoked_at"),
    )
    row = db.execute(
        select(
            grants_tbl.c.id,
            grants_tbl.c.repository_id,
            grants_tbl.c.scope,
            grants_tbl.c.granted_at,
        ).where(
            grants_tbl.c.project_id == project_id,
            grants_tbl.c.revoked_at.is_(None),
        )
    ).first()
    if row is None:
        return None
    return {
        "id": str(row.id),
        "repository_id": str(row.repository_id),
        "scope": str(row.scope),
        "granted_at": format_iso_utc(row.granted_at),
    }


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


def _load_repository_ref(db: Session | None, repository_id: UUID | None) -> dict[str, Any] | None:
    if db is None or repository_id is None:
        return None
    repos_tbl = table(
        "repositories",
        column("id"),
        column("full_name"),
        column("default_branch"),
        column("html_url"),
        column("is_private"),
        column("core_installation_id"),
        column("code_installation_id"),
        column("removed_at"),
    )
    row = db.execute(
        select(
            repos_tbl.c.id,
            repos_tbl.c.full_name,
            repos_tbl.c.default_branch,
            repos_tbl.c.html_url,
            repos_tbl.c.is_private,
            repos_tbl.c.core_installation_id,
            repos_tbl.c.code_installation_id,
            repos_tbl.c.removed_at,
        ).where(repos_tbl.c.id == repository_id)
    ).first()
    if row is None:
        return None
    covered_by: list[str] = []
    if row.core_installation_id is not None:
        covered_by.append("core")
    if row.code_installation_id is not None:
        covered_by.append("code_access")
    return {
        "id": str(row.id),
        "full_name": row.full_name,
        "default_branch": row.default_branch,
        "html_url": row.html_url,
        "is_private": bool(row.is_private),
        "covered_by": covered_by,
        "disconnected": row.removed_at is not None or not covered_by,
    }


def _build_unique_public_status_slug(
    db: Session, base_slug: str, *, exclude_project_id: UUID
) -> str:
    cleaned = re.sub(r"[^a-z0-9]+", "-", base_slug.lower()).strip("-")
    if len(cleaned) < 3:
        cleaned = "service"
    cleaned = cleaned[:52].strip("-") or "service"
    candidate = cleaned
    for _ in range(5):
        exists = db.scalar(
            select(Project.id).where(
                Project.public_status_slug == candidate,
                Project.id != exclude_project_id,
                Project.deleted_at.is_(None),
            )
        )
        if exists is None:
            return candidate
        candidate = f"{cleaned[:55]}-{secrets.token_hex(3)}"
    return f"status-{secrets.token_hex(6)}"


def to_project_read(project: Project, *, db: Session | None = None) -> ProjectRead:
    """Map a Project ORM model to ProjectRead."""
    return ProjectRead(
        id=project.id,
        organization_id=project.organization_id,
        name=project.name,
        slug=project.slug,
        description=project.description,
        production_url=project.production_url,
        environment=project.environment,
        repository=_load_repository_ref(db, project.repository_id),
        deployment_source=project.deployment_source or DeploymentSourceMode.API_ONLY,
        deployment_branch=project.deployment_branch,
        deployment_workflow_name=project.deployment_workflow_name,
        ai_enabled=bool(project.ai_enabled),
        public_status_enabled=bool(project.public_status_enabled),
        public_status_slug=project.public_status_slug,
        public_status_title=project.public_status_title,
        public_status_description=project.public_status_description,
        regression_thresholds=resolve_regression_thresholds(project.regression_thresholds),
        code_access=_load_active_code_access(db, project.id),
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
    """Update project fields. Changing AI, deployment, or status page settings requires admin."""
    is_admin = actor_role in (MembershipRole.OWNER, MembershipRole.ADMIN)
    public_status_fields = {
        "public_status_enabled",
        "public_status_slug",
        "public_status_title",
        "public_status_description",
    }
    touches_public_status = bool(data.model_fields_set & public_status_fields)
    touches_thresholds = "regression_thresholds" in data.model_fields_set
    if (
        data.ai_enabled is not None
        or data.deployment_source is not None
        or "deployment_branch" in data.model_fields_set
        or "deployment_workflow_name" in data.model_fields_set
        or touches_public_status
        or touches_thresholds
    ) and not is_admin:
        raise ForbiddenError(
            message=(
                "Only admins or owners can change AI, deployment, regression threshold, "
                "or public status settings."
            )
        )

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
    if data.deployment_source is not None:
        project.deployment_source = data.deployment_source
    if "deployment_branch" in data.model_fields_set:
        project.deployment_branch = (
            data.deployment_branch.strip()
            if data.deployment_branch and data.deployment_branch.strip()
            else None
        )
    if "deployment_workflow_name" in data.model_fields_set:
        project.deployment_workflow_name = (
            data.deployment_workflow_name.strip()
            if data.deployment_workflow_name and data.deployment_workflow_name.strip()
            else None
        )
    if data.ai_enabled is not None:
        project.ai_enabled = data.ai_enabled
    if "public_status_slug" in data.model_fields_set:
        if data.public_status_slug is None:
            project.public_status_slug = None
        else:
            existing_slug = db.scalar(
                select(Project.id).where(
                    Project.public_status_slug == data.public_status_slug,
                    Project.id != project.id,
                    Project.deleted_at.is_(None),
                )
            )
            if existing_slug is not None:
                raise ConflictError(
                    code="public_status_slug_taken",
                    message="This public status slug is already in use.",
                )
            project.public_status_slug = data.public_status_slug
    if "public_status_title" in data.model_fields_set:
        project.public_status_title = (
            data.public_status_title.strip()
            if data.public_status_title and data.public_status_title.strip()
            else None
        )
    if "public_status_description" in data.model_fields_set:
        project.public_status_description = (
            data.public_status_description.strip()
            if data.public_status_description and data.public_status_description.strip()
            else None
        )
    if data.public_status_enabled is not None:
        project.public_status_enabled = data.public_status_enabled
    if project.public_status_enabled and not project.public_status_slug:
        project.public_status_slug = _build_unique_public_status_slug(
            db, project.slug, exclude_project_id=project.id
        )

    if touches_thresholds:
        if data.regression_thresholds is None:
            project.regression_thresholds = None
        else:
            current = resolve_regression_thresholds(project.regression_thresholds).model_dump(
                exclude={"is_custom"}
            )
            updates = data.regression_thresholds.model_dump(exclude_unset=True, exclude_none=True)
            merged = RegressionThresholdsRead(**{**current, **updates}, is_custom=True)
            project.regression_thresholds = merged.model_dump(exclude={"is_custom"})

    db.flush()
    if touches_public_status:
        audit_service.record(
            db,
            organization_id=project.organization_id,
            actor_type=ActorType.USER,
            actor_user_id=user.id,
            action="project.public_status_updated",
            target_type="project",
            target_id=str(project.id),
            metadata={
                "public_status_enabled": project.public_status_enabled,
                "public_status_slug": project.public_status_slug,
            },
            request_ctx=request_ctx,
        )
    if touches_thresholds:
        resolved = resolve_regression_thresholds(project.regression_thresholds)
        audit_service.record(
            db,
            organization_id=project.organization_id,
            actor_type=ActorType.USER,
            actor_user_id=user.id,
            action="project.regression_thresholds_updated",
            target_type="project",
            target_id=str(project.id),
            metadata={
                "is_custom": resolved.is_custom,
                "thresholds": resolved.model_dump(exclude={"is_custom"}),
            },
            request_ctx=request_ctx,
        )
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


def parse_deploy_token_prefix(raw_token: str) -> str | None:
    """Extract the 8-character prefix from a swd_<prefix>_<secret> deploy token."""
    cleaned = raw_token.strip()
    if not cleaned.startswith("swd_"):
        return None
    parts = cleaned.split("_", 2)
    if len(parts) != 3 or len(parts[1]) != 8 or not parts[2]:
        return None
    return parts[1]


def authenticate_deploy_token(db: Session, raw_token: str) -> tuple[ProjectDeployToken, Project]:
    """Authenticate Bearer deploy token in constant time and verify active project/org."""
    prefix = parse_deploy_token_prefix(raw_token)
    if prefix is None:
        raise UnauthenticatedError(
            code="invalid_deploy_token",
            message="Invalid or revoked deploy token.",
        )

    token_row = db.scalar(
        select(ProjectDeployToken).where(ProjectDeployToken.token_prefix == prefix)
    )
    if (
        token_row is None
        or token_row.revoked_at is not None
        or not constant_time_compare(hash_token(raw_token.strip()), token_row.token_hash)
    ):
        raise UnauthenticatedError(
            code="invalid_deploy_token",
            message="Invalid or revoked deploy token.",
        )

    project = db.get(Project, token_row.project_id)
    org = db.get(Organization, token_row.organization_id)
    if (
        project is None
        or project.deleted_at is not None
        or org is None
        or org.deleted_at is not None
    ):
        raise UnauthenticatedError(
            code="invalid_deploy_token",
            message="Deploy token project is no longer active.",
        )

    token_row.last_used_at = utcnow()
    db.flush()
    return token_row, project


def to_maintenance_window_read(
    window: MaintenanceWindow, *, now: datetime | None = None
) -> MaintenanceWindowRead:
    """Serialize MaintenanceWindow ORM row with computed active flag."""
    ref = now or utcnow()
    return MaintenanceWindowRead(
        id=window.id,
        organization_id=window.organization_id,
        project_id=window.project_id,
        title=window.title,
        reason=window.reason,
        monitor_ids=list(window.monitor_ids) if window.monitor_ids else None,
        starts_at=window.starts_at,
        ends_at=window.ends_at,
        active=window.starts_at <= ref < window.ends_at,
        created_by_user_id=window.created_by_user_id,
        created_at=window.created_at,
    )


def create_maintenance_window(
    db: Session,
    project: Project,
    user: User,
    data: MaintenanceWindowCreate,
    *,
    request_ctx: AuditRequestContext | None = None,
) -> MaintenanceWindow:
    """Schedule a project or monitor-scoped maintenance window."""
    monitor_ids: list[UUID] | None = None
    if data.monitor_ids:
        unique_ids = list(dict.fromkeys(data.monitor_ids))
        mon_tbl = table("monitors", column("id"), column("project_id"), column("deleted_at"))
        found = db.scalars(
            select(mon_tbl.c.id).where(
                mon_tbl.c.project_id == project.id,
                mon_tbl.c.id.in_(unique_ids),
                mon_tbl.c.deleted_at.is_(None),
            )
        ).all()
        if len(found) != len(unique_ids):
            raise ValidationFailedError(
                message="One or more monitor_ids do not belong to this project.",
                details={"fields": [{"field": "monitor_ids", "message": "Invalid monitor ID."}]},
            )
        monitor_ids = unique_ids

    window = MaintenanceWindow(
        organization_id=project.organization_id,
        project_id=project.id,
        title=data.title.strip(),
        reason=data.reason.strip() if data.reason and data.reason.strip() else None,
        monitor_ids=monitor_ids,
        starts_at=data.starts_at,
        ends_at=data.ends_at,
        created_by_user_id=user.id,
    )
    db.add(window)
    db.flush()

    audit_service.record(
        db,
        organization_id=project.organization_id,
        actor_type=ActorType.USER,
        actor_user_id=user.id,
        action="maintenance_window.created",
        target_type="maintenance_window",
        target_id=str(window.id),
        metadata={"project_id": str(project.id), "title": window.title},
        request_ctx=request_ctx,
    )
    return window


def delete_maintenance_window(
    db: Session,
    project: Project,
    window_id: UUID,
    user: User,
    *,
    request_ctx: AuditRequestContext | None = None,
) -> None:
    """Delete a scheduled maintenance window belonging to the project."""
    window = db.scalar(
        select(MaintenanceWindow).where(
            MaintenanceWindow.id == window_id,
            MaintenanceWindow.project_id == project.id,
        )
    )
    if window is None:
        raise NotFoundError("Maintenance window not found.")

    title = window.title
    audit_service.record(
        db,
        organization_id=project.organization_id,
        actor_type=ActorType.USER,
        actor_user_id=user.id,
        action="maintenance_window.deleted",
        target_type="maintenance_window",
        target_id=str(window_id),
        metadata={"project_id": str(project.id), "title": title},
        request_ctx=request_ctx,
    )
    db.delete(window)
    db.flush()
