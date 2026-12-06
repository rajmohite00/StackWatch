"""Database queries for AI analyses, feedback, and tenant ownership."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.ai.enums import JobStatus
from app.modules.ai.models import AiAnalysis, AiFeedback
from app.modules.organizations.models import Membership, Organization


def get_analysis_for_user(
    db: Session,
    *,
    analysis_id: UUID,
    user_id: UUID,
) -> tuple[AiAnalysis, Organization, Membership] | None:
    """Return (analysis, organization, membership) if user belongs to the owning org."""
    row = db.execute(
        select(AiAnalysis, Organization, Membership)
        .join(Organization, Organization.id == AiAnalysis.organization_id)
        .join(
            Membership,
            (Membership.organization_id == Organization.id) & (Membership.user_id == user_id),
        )
        .where(AiAnalysis.id == analysis_id, Organization.deleted_at.is_(None))
    ).first()
    if row is None:
        return None
    return row[0], row[1], row[2]


def list_incident_analyses(
    db: Session,
    *,
    incident_id: UUID,
    limit: int = 20,
) -> list[AiAnalysis]:
    """Return analyses for an incident ordered newest-first."""
    return list(
        db.scalars(
            select(AiAnalysis)
            .where(AiAnalysis.incident_id == incident_id)
            .order_by(AiAnalysis.created_at.desc(), AiAnalysis.id.desc())
            .limit(limit)
        ).all()
    )


def get_latest_completed_analysis(db: Session, *, incident_id: UUID) -> AiAnalysis | None:
    """Return the most recent completed analysis for an incident, if any."""
    return db.scalar(
        select(AiAnalysis)
        .where(AiAnalysis.incident_id == incident_id, AiAnalysis.status == JobStatus.COMPLETED)
        .order_by(AiAnalysis.completed_at.desc(), AiAnalysis.created_at.desc())
        .limit(1)
    )


def count_org_analyses_since(db: Session, *, organization_id: UUID, since: datetime) -> int:
    """Count analyses created for an organization since the given UTC timestamp."""
    count = db.scalar(
        select(func.count(AiAnalysis.id)).where(
            AiAnalysis.organization_id == organization_id,
            AiAnalysis.created_at >= since,
        )
    )
    return int(count or 0)


def get_user_feedback_map(
    db: Session,
    *,
    analysis_ids: list[UUID],
    user_id: UUID,
) -> dict[UUID, AiFeedback]:
    """Return mapping of analysis_id -> user's AiFeedback row."""
    if not analysis_ids:
        return {}
    rows = db.scalars(
        select(AiFeedback).where(
            AiFeedback.analysis_id.in_(analysis_ids),
            AiFeedback.user_id == user_id,
        )
    ).all()
    return {row.analysis_id: row for row in rows}
