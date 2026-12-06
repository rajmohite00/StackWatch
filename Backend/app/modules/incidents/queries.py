"""Database queries for incidents, timeline events, and tenant scoping."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import Select, and_, or_, select
from sqlalchemy.orm import Session

from app.modules.incidents.enums import IncidentSeverity, IncidentStatus, IncidentType
from app.modules.incidents.models import Incident, IncidentEvent
from app.modules.organizations.models import Membership, Organization
from app.modules.projects.models import Project


def get_incident_for_user(
    db: Session, *, incident_id: UUID, user_id: UUID
) -> tuple[Incident, Organization, Membership] | None:
    """Return (incident, organization, membership) if user is an active org member."""
    stmt = (
        select(Incident, Organization, Membership)
        .join(Organization, Organization.id == Incident.organization_id)
        .join(Membership, Membership.organization_id == Organization.id)
        .join(Project, Project.id == Incident.project_id)
        .where(
            Incident.id == incident_id,
            Membership.user_id == user_id,
            Organization.deleted_at.is_(None),
            Project.deleted_at.is_(None),
        )
    )
    row = db.execute(stmt).first()
    if row is None:
        return None
    return row[0], row[1], row[2]


def list_incidents(
    db: Session,
    *,
    organization_id: UUID,
    project_id: UUID | None = None,
    monitor_id: UUID | None = None,
    status: IncidentStatus | None = None,
    severity: IncidentSeverity | None = None,
    incident_type: IncidentType | None = None,
    cursor_opened_at: datetime | None = None,
    cursor_id: UUID | None = None,
    limit: int = 25,
) -> list[Incident]:
    """List incidents filtered by organization/project/status/severity, newest first."""
    stmt: Select[Incident] = (
        select(Incident)
        .join(Project, Project.id == Incident.project_id)
        .where(
            Incident.organization_id == organization_id,
            Project.deleted_at.is_(None),
        )
    )
    if project_id is not None:
        stmt = stmt.where(Incident.project_id == project_id)
    if monitor_id is not None:
        stmt = stmt.where(Incident.monitor_id == monitor_id)
    if status is not None:
        stmt = stmt.where(Incident.status == status)
    if severity is not None:
        stmt = stmt.where(Incident.severity == severity)
    if incident_type is not None:
        stmt = stmt.where(Incident.type == incident_type)
    if cursor_opened_at is not None and cursor_id is not None:
        stmt = stmt.where(
            or_(
                Incident.opened_at < cursor_opened_at,
                and_(
                    Incident.opened_at == cursor_opened_at,
                    Incident.id < cursor_id,
                ),
            )
        )
    stmt = stmt.order_by(Incident.opened_at.desc(), Incident.id.desc()).limit(limit + 1)
    return list(db.scalars(stmt).all())


def list_incident_events(db: Session, incident_id: UUID) -> list[IncidentEvent]:
    """List all timeline events for an incident ordered chronologically."""
    stmt = (
        select(IncidentEvent)
        .where(IncidentEvent.incident_id == incident_id)
        .order_by(IncidentEvent.created_at.asc(), IncidentEvent.id.asc())
    )
    return list(db.scalars(stmt).all())


def get_unresolved_by_dedup_key(db: Session, dedup_key: str) -> Incident | None:
    """Return the active (open or acknowledged) incident for dedup_key, if any."""
    stmt = select(Incident).where(
        Incident.dedup_key == dedup_key,
        Incident.status != IncidentStatus.RESOLVED,
    )
    return db.scalar(stmt)
