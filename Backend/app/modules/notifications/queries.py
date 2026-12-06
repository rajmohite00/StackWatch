"""Database query helpers for notification channels and delivery logs."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import Select, and_, or_, select
from sqlalchemy.orm import Session

from app.modules.notifications.enums import DeliveryStatus
from app.modules.notifications.models import NotificationChannel, NotificationDelivery
from app.modules.organizations.models import Membership


def list_channels_for_org(db: Session, organization_id: UUID) -> list[NotificationChannel]:
    """Return all notification channels configured for an organization."""
    stmt = (
        select(NotificationChannel)
        .where(NotificationChannel.organization_id == organization_id)
        .order_by(NotificationChannel.created_at.asc(), NotificationChannel.id.asc())
    )
    return list(db.scalars(stmt).all())


def count_channels_for_org(db: Session, organization_id: UUID) -> int:
    """Count notification channels in an organization."""
    stmt = select(NotificationChannel.id).where(
        NotificationChannel.organization_id == organization_id
    )
    return len(list(db.scalars(stmt).all()))


def get_channel_for_user(
    db: Session, *, channel_id: UUID, user_id: UUID
) -> tuple[NotificationChannel, Membership] | None:
    """Return (channel, membership) if the user belongs to the channel's organization."""
    stmt = (
        select(NotificationChannel, Membership)
        .join(
            Membership,
            Membership.organization_id == NotificationChannel.organization_id,
        )
        .where(
            NotificationChannel.id == channel_id,
            Membership.user_id == user_id,
        )
    )
    row = db.execute(stmt).first()
    if row is None:
        return None
    return row[0], row[1]


def list_deliveries_for_org(
    db: Session,
    *,
    organization_id: UUID,
    channel_id: UUID | None = None,
    status: DeliveryStatus | None = None,
    cursor_created_at: datetime | None = None,
    cursor_id: UUID | None = None,
    limit: int = 25,
) -> list[NotificationDelivery]:
    """List notification delivery attempts for an organization, newest first."""
    stmt: Select[NotificationDelivery] = select(NotificationDelivery).where(
        NotificationDelivery.organization_id == organization_id
    )
    if channel_id is not None:
        stmt = stmt.where(NotificationDelivery.channel_id == channel_id)
    if status is not None:
        stmt = stmt.where(NotificationDelivery.status == status)
    if cursor_created_at is not None and cursor_id is not None:
        stmt = stmt.where(
            or_(
                NotificationDelivery.created_at < cursor_created_at,
                and_(
                    NotificationDelivery.created_at == cursor_created_at,
                    NotificationDelivery.id < cursor_id,
                ),
            )
        )
    stmt = stmt.order_by(
        NotificationDelivery.created_at.desc(), NotificationDelivery.id.desc()
    ).limit(limit + 1)
    return list(db.scalars(stmt).all())
