"""Database queries for deployments and tenant scoping."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import Select, and_, func, or_, select
from sqlalchemy.orm import Session

from app.modules.deployments.enums import DeploymentStatus
from app.modules.deployments.models import Deployment
from app.modules.organizations.models import Membership, Organization
from app.modules.projects.models import Project


def get_deployment_for_user(
    db: Session, *, deployment_id: UUID, user_id: UUID
) -> tuple[Deployment, Organization, Membership] | None:
    """Return (deployment, organization, membership) if user is an active org member."""
    stmt = (
        select(Deployment, Organization, Membership)
        .join(Organization, Organization.id == Deployment.organization_id)
        .join(Membership, Membership.organization_id == Organization.id)
        .join(Project, Project.id == Deployment.project_id)
        .where(
            Deployment.id == deployment_id,
            Membership.user_id == user_id,
            Organization.deleted_at.is_(None),
            Project.deleted_at.is_(None),
        )
    )
    row = db.execute(stmt).first()
    if row is None:
        return None
    return row[0], row[1], row[2]


def list_deployments_for_project(
    db: Session,
    *,
    project_id: UUID,
    status: DeploymentStatus | None = None,
    from_dt: datetime | None = None,
    to_dt: datetime | None = None,
    cursor_sort_at: datetime | None = None,
    cursor_id: UUID | None = None,
    limit: int = 25,
) -> list[Deployment]:
    """List deployments for a project ordered newest first by effective timestamp."""
    sort_col = func.coalesce(Deployment.finished_at, Deployment.started_at)
    stmt: Select[Deployment] = select(Deployment).where(Deployment.project_id == project_id)
    if status is not None:
        stmt = stmt.where(Deployment.status == status)
    if from_dt is not None:
        stmt = stmt.where(sort_col >= from_dt)
    if to_dt is not None:
        stmt = stmt.where(sort_col <= to_dt)
    if cursor_sort_at is not None and cursor_id is not None:
        stmt = stmt.where(
            or_(
                sort_col < cursor_sort_at,
                and_(
                    sort_col == cursor_sort_at,
                    Deployment.id < cursor_id,
                ),
            )
        )
    stmt = stmt.order_by(sort_col.desc(), Deployment.id.desc()).limit(limit + 1)
    return list(db.scalars(stmt).all())
