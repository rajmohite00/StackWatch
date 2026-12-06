"""Database queries for code suggestions and tenant ownership."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.organizations.models import Membership, Organization
from app.modules.suggestions.models import CodeSuggestion


def get_suggestion_for_user(
    db: Session,
    *,
    suggestion_id: UUID,
    user_id: UUID,
) -> tuple[CodeSuggestion, Organization, Membership] | None:
    """Return (suggestion, organization, membership) if user belongs to the owning org."""
    row = db.execute(
        select(CodeSuggestion, Organization, Membership)
        .join(Organization, Organization.id == CodeSuggestion.organization_id)
        .join(
            Membership,
            (Membership.organization_id == Organization.id) & (Membership.user_id == user_id),
        )
        .where(CodeSuggestion.id == suggestion_id, Organization.deleted_at.is_(None))
    ).first()
    if row is None:
        return None
    return row[0], row[1], row[2]


def list_incident_suggestions(
    db: Session,
    *,
    incident_id: UUID,
    limit: int = 25,
) -> list[CodeSuggestion]:
    """Return code suggestions for an incident ordered newest-first."""
    return list(
        db.scalars(
            select(CodeSuggestion)
            .where(CodeSuggestion.incident_id == incident_id)
            .order_by(CodeSuggestion.created_at.desc(), CodeSuggestion.id.desc())
            .limit(limit)
        ).all()
    )


def count_org_suggestions_since(
    db: Session,
    *,
    organization_id: UUID,
    since: datetime,
) -> int:
    """Count code suggestions created for an organization since the given UTC timestamp."""
    count = db.scalar(
        select(func.count(CodeSuggestion.id)).where(
            CodeSuggestion.organization_id == organization_id,
            CodeSuggestion.created_at >= since,
        )
    )
    return int(count or 0)
