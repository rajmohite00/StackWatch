"""Read-only query helpers for organizations and memberships."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.organizations.enums import MembershipRole
from app.modules.organizations.models import Invitation, Membership, Organization
from app.modules.users.models import User


def list_orgs_for_user(db: Session, user_id: UUID) -> list[tuple[Organization, MembershipRole]]:
    """Return active organizations and roles for a user."""
    stmt = (
        select(Organization, Membership.role)
        .join(Membership, Membership.organization_id == Organization.id)
        .where(Membership.user_id == user_id, Organization.deleted_at.is_(None))
        .order_by(Organization.created_at.asc())
    )
    return list(db.execute(stmt).tuples().all())


def get_org_membership(
    db: Session, *, organization_id: UUID, user_id: UUID
) -> tuple[Organization, Membership] | None:
    """Return (Organization, Membership) for an active org if user is a member."""
    stmt = (
        select(Organization, Membership)
        .join(Membership, Membership.organization_id == Organization.id)
        .where(
            Organization.id == organization_id,
            Organization.deleted_at.is_(None),
            Membership.user_id == user_id,
        )
    )
    row = db.execute(stmt).first()
    if row is None:
        return None
    return row[0], row[1]


def list_members(db: Session, organization_id: UUID) -> list[tuple[Membership, User]]:
    """List all active members of an organization."""
    stmt = (
        select(Membership, User)
        .join(User, User.id == Membership.user_id)
        .where(
            Membership.organization_id == organization_id,
            User.deleted_at.is_(None),
        )
        .order_by(Membership.created_at.asc())
    )
    return list(db.execute(stmt).tuples().all())


def list_pending_invitations(db: Session, organization_id: UUID) -> list[Invitation]:
    """List unaccepted, unrevoked invitations for an organization."""
    stmt = (
        select(Invitation)
        .where(
            Invitation.organization_id == organization_id,
            Invitation.accepted_at.is_(None),
            Invitation.revoked_at.is_(None),
        )
        .order_by(Invitation.created_at.desc())
    )
    return list(db.scalars(stmt).all())


def count_user_organizations(db: Session, user_id: UUID) -> int:
    """Count active organizations a user belongs to."""
    stmt = (
        select(func.count())
        .select_from(Membership)
        .join(Organization, Organization.id == Membership.organization_id)
        .where(Membership.user_id == user_id, Organization.deleted_at.is_(None))
    )
    return int(db.scalar(stmt) or 0)


def count_org_members(db: Session, organization_id: UUID) -> int:
    """Count members in an organization."""
    stmt = (
        select(func.count())
        .select_from(Membership)
        .where(Membership.organization_id == organization_id)
    )
    return int(db.scalar(stmt) or 0)


def count_org_owners(db: Session, organization_id: UUID) -> int:
    """Count owners in an organization."""
    stmt = (
        select(func.count())
        .select_from(Membership)
        .where(
            Membership.organization_id == organization_id,
            Membership.role == MembershipRole.OWNER,
        )
    )
    return int(db.scalar(stmt) or 0)


def user_owns_multi_member_org(db: Session, user_id: UUID) -> bool:
    """Return True if user is the sole owner of any active org with other members."""
    owned_orgs = db.scalars(
        select(Organization.id)
        .join(Membership, Membership.organization_id == Organization.id)
        .where(
            Membership.user_id == user_id,
            Membership.role == MembershipRole.OWNER,
            Organization.deleted_at.is_(None),
        )
    ).all()
    for org_id in owned_orgs:
        if count_org_owners(db, org_id) == 1 and count_org_members(db, org_id) > 1:
            return True
    return False
