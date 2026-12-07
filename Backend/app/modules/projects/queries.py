"""Read-only query helpers for projects and deploy tokens."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.organizations.models import Membership
from app.modules.projects.models import MaintenanceWindow, Project, ProjectDeployToken


def get_project_for_user(
    db: Session, *, project_id: UUID, user_id: UUID
) -> tuple[Project, Membership] | None:
    """Load an active project joined with the current user's membership."""
    stmt = (
        select(Project, Membership)
        .join(Membership, Membership.organization_id == Project.organization_id)
        .where(
            Project.id == project_id,
            Project.deleted_at.is_(None),
            Membership.user_id == user_id,
        )
    )
    row = db.execute(stmt).first()
    if row is None:
        return None
    return row[0], row[1]


def list_projects_for_org(
    db: Session,
    *,
    organization_id: UUID,
    limit: int = 25,
    after_id: UUID | None = None,
) -> list[Project]:
    """List active projects in an organization, ordered by creation time and ID."""
    stmt = select(Project).where(
        Project.organization_id == organization_id,
        Project.deleted_at.is_(None),
    )
    if after_id is not None:
        stmt = stmt.where(Project.id > after_id)
    stmt = stmt.order_by(Project.created_at.asc(), Project.id.asc()).limit(limit + 1)
    return list(db.scalars(stmt).all())


def count_org_projects(db: Session, organization_id: UUID) -> int:
    """Count active projects belonging to an organization."""
    stmt = (
        select(func.count())
        .select_from(Project)
        .where(Project.organization_id == organization_id, Project.deleted_at.is_(None))
    )
    return int(db.scalar(stmt) or 0)


def list_deploy_tokens(db: Session, project_id: UUID) -> list[ProjectDeployToken]:
    """List deploy tokens for a project, newest first."""
    stmt = (
        select(ProjectDeployToken)
        .where(ProjectDeployToken.project_id == project_id)
        .order_by(ProjectDeployToken.created_at.desc())
    )
    return list(db.scalars(stmt).all())


def list_maintenance_windows(db: Session, project_id: UUID) -> list[MaintenanceWindow]:
    """List maintenance windows for a project, latest start time first."""
    stmt = (
        select(MaintenanceWindow)
        .where(MaintenanceWindow.project_id == project_id)
        .order_by(MaintenanceWindow.starts_at.desc(), MaintenanceWindow.created_at.desc())
    )
    return list(db.scalars(stmt).all())


def is_monitor_in_maintenance(
    db: Session,
    *,
    project_id: UUID,
    monitor_id: UUID,
    at: datetime,
) -> bool:
    """Return True if any active maintenance window covers monitor_id at timestamp `at`."""
    windows = db.scalars(
        select(MaintenanceWindow).where(
            MaintenanceWindow.project_id == project_id,
            MaintenanceWindow.starts_at <= at,
            MaintenanceWindow.ends_at > at,
        )
    ).all()
    return any(not win.monitor_ids or monitor_id in win.monitor_ids for win in windows)
