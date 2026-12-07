"""Read-only SQLAlchemy queries for application error events."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.modules.error_events.models import ErrorEvent


def list_error_events_for_project(
    db: Session,
    *,
    project_id: UUID,
    cursor_occurred_at: datetime | None = None,
    cursor_id: UUID | None = None,
    limit: int = 25,
) -> list[ErrorEvent]:
    """List error events for a project ordered newest-first with cursor pagination."""
    stmt = select(ErrorEvent).where(ErrorEvent.project_id == project_id)
    if cursor_occurred_at is not None and cursor_id is not None:
        stmt = stmt.where(
            or_(
                ErrorEvent.occurred_at < cursor_occurred_at,
                and_(
                    ErrorEvent.occurred_at == cursor_occurred_at,
                    ErrorEvent.id < cursor_id,
                ),
            )
        )
    stmt = stmt.order_by(ErrorEvent.occurred_at.desc(), ErrorEvent.id.desc()).limit(limit + 1)
    return list(db.scalars(stmt).all())


def list_error_events_near_window(
    db: Session,
    *,
    project_id: UUID,
    start: datetime,
    end: datetime,
    limit: int = 10,
) -> list[ErrorEvent]:
    """Return error events occurring within [start, end] for AI incident correlation."""
    stmt = (
        select(ErrorEvent)
        .where(
            ErrorEvent.project_id == project_id,
            ErrorEvent.occurred_at >= start,
            ErrorEvent.occurred_at <= end,
        )
        .order_by(ErrorEvent.occurred_at.desc(), ErrorEvent.id.desc())
        .limit(limit)
    )
    return list(db.scalars(stmt).all())
