"""Organization, membership, and invitation business logic."""

from __future__ import annotations

import re
import secrets
from datetime import timedelta
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import after_commit
from app.core.errors import (
    BadRequestError,
    ConflictError,
    ForbiddenError,
    LimitReachedError,
    NotFoundError,
    ValidationFailedError,
)
from app.core.security import generate_token, hash_token
from app.core.time import utcnow
from app.modules.audit import service as audit_service
from app.modules.audit.enums import ActorType
from app.modules.audit.schemas import AuditRequestContext
from app.modules.organizations import queries as org_queries
from app.modules.organizations.constants import INVITATION_EXPIRY_DAYS
from app.modules.organizations.enums import MembershipRole
from app.modules.organizations.models import Invitation, Membership, Organization
from app.modules.organizations.schemas import (
    InvitationCreate,
    OrganizationCreate,
    OrganizationUpdate,
)
from app.modules.users import service as users_service
from app.modules.users.models import User
from app.workers.celery_app import celery_app


def _build_unique_slug(db: Session, seed: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", seed.lower()).strip("-")
    if len(base) < 3:
        base = "workspace"
    base = base[:38].strip("-") or "workspace"

    candidate = base
    for _ in range(5):
        exists = db.scalar(
            select(Organization.id).where(
                Organization.slug == candidate, Organization.deleted_at.is_(None)
            )
        )
        if exists is None:
            return candidate
        candidate = f"{base[:39]}-{secrets.token_hex(3)}"
    return f"org-{secrets.token_hex(6)}"


def create_personal_organization(
    db: Session,
    user: User,
    *,
    request_ctx: AuditRequestContext | None = None,
) -> tuple[Organization, Membership]:
    """Create the personal workspace for a newly signed-up user."""
    raw_name = f"{user.full_name}'s workspace"
    name = raw_name[:80]
    slug = _build_unique_slug(db, user.full_name)

    org = Organization(
        name=name,
        slug=slug,
        is_personal=True,
        created_by_user_id=user.id,
    )
    db.add(org)
    db.flush()

    membership = Membership(
        organization_id=org.id,
        user_id=user.id,
        role=MembershipRole.OWNER,
    )
    db.add(membership)
    db.flush()

    audit_service.record(
        db,
        organization_id=org.id,
        actor_type=ActorType.USER,
        actor_user_id=user.id,
        action="organization.created",
        target_type="organization",
        target_id=str(org.id),
        metadata={"is_personal": True, "slug": org.slug},
        request_ctx=request_ctx,
    )
    return org, membership


def create_organization(
    db: Session,
    user: User,
    data: OrganizationCreate,
    *,
    request_ctx: AuditRequestContext | None = None,
) -> Organization:
    """Create a new organization and make the creator owner."""
    settings = get_settings()
    if org_queries.count_user_organizations(db, user.id) >= settings.limit_orgs_per_user:
        raise LimitReachedError("Maximum number of organizations per user reached.")

    existing = db.scalar(
        select(Organization.id).where(
            Organization.slug == data.slug, Organization.deleted_at.is_(None)
        )
    )
    if existing is not None:
        raise ConflictError(code="slug_taken", message="Organization slug is already taken.")

    org = Organization(
        name=data.name.strip(),
        slug=data.slug,
        is_personal=False,
        created_by_user_id=user.id,
    )
    db.add(org)
    db.flush()

    db.add(
        Membership(
            organization_id=org.id,
            user_id=user.id,
            role=MembershipRole.OWNER,
        )
    )
    db.flush()

    audit_service.record(
        db,
        organization_id=org.id,
        actor_type=ActorType.USER,
        actor_user_id=user.id,
        action="organization.created",
        target_type="organization",
        target_id=str(org.id),
        metadata={"is_personal": False, "slug": org.slug},
        request_ctx=request_ctx,
    )
    return org


def update_organization(
    db: Session,
    org: Organization,
    actor: User,
    data: OrganizationUpdate,
    *,
    request_ctx: AuditRequestContext | None = None,
) -> Organization:
    """Update organization name or slug. Caller has verified role >= admin."""
    changed: list[str] = []
    if data.name is not None and data.name.strip() != org.name:
        org.name = data.name.strip()
        changed.append("name")

    if data.slug is not None and data.slug != org.slug:
        conflict = db.scalar(
            select(Organization.id).where(
                Organization.slug == data.slug,
                Organization.id != org.id,
                Organization.deleted_at.is_(None),
            )
        )
        if conflict is not None:
            raise ConflictError(code="slug_taken", message="Organization slug is already taken.")
        org.slug = data.slug
        changed.append("slug")

    db.flush()
    if changed:
        audit_service.record(
            db,
            organization_id=org.id,
            actor_type=ActorType.USER,
            actor_user_id=actor.id,
            action="organization.updated",
            target_type="organization",
            target_id=str(org.id),
            metadata={"changed_fields": changed},
            request_ctx=request_ctx,
        )
    return org


def delete_organization(
    db: Session,
    org: Organization,
    actor: User,
    *,
    confirm_slug: str,
    request_ctx: AuditRequestContext | None = None,
) -> None:
    """Soft-delete an organization and schedule cleanup. Caller verified role == owner."""
    if confirm_slug.strip() != org.slug:
        raise ValidationFailedError(
            message="Confirmation slug does not match organization slug.",
            details={"fields": [{"field": "confirm_slug", "message": "Slug does not match."}]},
        )

    org.deleted_at = utcnow()
    db.flush()

    audit_service.record(
        db,
        organization_id=org.id,
        actor_type=ActorType.USER,
        actor_user_id=actor.id,
        action="organization.deleted",
        target_type="organization",
        target_id=str(org.id),
        metadata={"slug": org.slug},
        request_ctx=request_ctx,
    )

    org_id_str = str(org.id)
    after_commit(
        db,
        lambda: celery_app.send_task("organizations.delete_organization", args=[org_id_str]),
    )


def invite_member(
    db: Session,
    org: Organization,
    actor: User,
    data: InvitationCreate,
    *,
    request_ctx: AuditRequestContext | None = None,
) -> Invitation:
    """Invite an email to an organization. Caller verified role >= admin."""
    settings = get_settings()
    max_members = int(org.limits.get("members_per_organization", settings.limit_members_per_org))
    if org_queries.count_org_members(db, org.id) >= max_members:
        raise LimitReachedError("Organization member limit reached.")

    existing_user = users_service.get_user_by_email(db, data.email)
    if existing_user is not None:
        existing_membership = db.scalar(
            select(Membership.id).where(
                Membership.organization_id == org.id,
                Membership.user_id == existing_user.id,
            )
        )
        if existing_membership is not None:
            raise ConflictError(
                code="already_member", message="User is already a member of this organization."
            )

    now = utcnow()
    old_invites = db.scalars(
        select(Invitation).where(
            Invitation.organization_id == org.id,
            Invitation.email == data.email,
            Invitation.accepted_at.is_(None),
            Invitation.revoked_at.is_(None),
        )
    ).all()
    for old in old_invites:
        old.revoked_at = now
    db.flush()

    raw_token = generate_token(32)
    invitation = Invitation(
        organization_id=org.id,
        email=data.email,
        role=data.role,
        token_hash=hash_token(raw_token),
        invited_by_user_id=actor.id,
        expires_at=now + timedelta(days=INVITATION_EXPIRY_DAYS),
    )
    db.add(invitation)
    db.flush()

    audit_service.record(
        db,
        organization_id=org.id,
        actor_type=ActorType.USER,
        actor_user_id=actor.id,
        action="member.invited",
        target_type="invitation",
        target_id=str(invitation.id),
        metadata={"role": data.role.value},
        request_ctx=request_ctx,
    )

    invite_url = f"{settings.public_app_url.rstrip('/')}/invite/{raw_token}"
    after_commit(
        db,
        lambda: celery_app.send_task(
            "auth.send_email",
            args=["invitation", data.email, {"org_name": org.name, "invite_url": invite_url}],
        ),
    )
    return invitation


def revoke_invitation(
    db: Session,
    org: Organization,
    invitation_id: UUID,
    actor: User,
) -> None:
    """Revoke a pending invitation. Caller verified role >= admin."""
    invitation = db.scalar(
        select(Invitation).where(
            Invitation.id == invitation_id,
            Invitation.organization_id == org.id,
            Invitation.accepted_at.is_(None),
            Invitation.revoked_at.is_(None),
        )
    )
    if invitation is None:
        raise NotFoundError("Invitation not found.")
    invitation.revoked_at = utcnow()
    db.flush()


def accept_invitation(
    db: Session,
    user: User,
    raw_token: str,
    *,
    request_ctx: AuditRequestContext | None = None,
) -> tuple[Organization, MembershipRole]:
    """Accept an invitation token for the currently authenticated user."""
    token_digest = hash_token(raw_token)
    invitation = db.scalar(select(Invitation).where(Invitation.token_hash == token_digest))
    now = utcnow()
    if (
        invitation is None
        or invitation.accepted_at is not None
        or invitation.revoked_at is not None
        or invitation.expires_at <= now
    ):
        raise BadRequestError(
            code="invalid_token", message="Invitation token is invalid or expired."
        )

    if user.email.strip().lower() != invitation.email.strip().lower():
        raise BadRequestError(
            code="invitation_email_mismatch",
            message="This invitation was sent to a different email address.",
        )

    org = db.scalar(
        select(Organization).where(
            Organization.id == invitation.organization_id,
            Organization.deleted_at.is_(None),
        )
    )
    if org is None:
        raise NotFoundError("Organization not found.")

    existing = db.scalar(
        select(Membership).where(
            Membership.organization_id == org.id,
            Membership.user_id == user.id,
        )
    )
    if existing is not None:
        invitation.accepted_at = now
        db.flush()
        return org, existing.role

    settings = get_settings()
    max_members = int(org.limits.get("members_per_organization", settings.limit_members_per_org))
    if org_queries.count_org_members(db, org.id) >= max_members:
        raise LimitReachedError("Organization member limit reached.")

    membership = Membership(
        organization_id=org.id,
        user_id=user.id,
        role=invitation.role,
    )
    db.add(membership)
    invitation.accepted_at = now
    db.flush()

    audit_service.record(
        db,
        organization_id=org.id,
        actor_type=ActorType.USER,
        actor_user_id=user.id,
        action="member.joined",
        target_type="membership",
        target_id=str(membership.id),
        metadata={"role": invitation.role.value},
        request_ctx=request_ctx,
    )
    return org, membership.role


def change_member_role(
    db: Session,
    org: Organization,
    membership_id: UUID,
    new_role: MembershipRole,
    actor: User,
    actor_role: MembershipRole,
    *,
    request_ctx: AuditRequestContext | None = None,
) -> tuple[Membership, User]:
    """Change a member's role. Caller verified role >= admin."""
    row = db.execute(
        select(Membership, User)
        .join(User, User.id == Membership.user_id)
        .where(
            Membership.id == membership_id,
            Membership.organization_id == org.id,
            User.deleted_at.is_(None),
        )
    ).first()
    if row is None:
        raise NotFoundError("Member not found.")
    target_membership: Membership = row[0]
    target_user: User = row[1]

    if actor_role != MembershipRole.OWNER and (
        target_membership.role == MembershipRole.OWNER or new_role == MembershipRole.OWNER
    ):
        raise ForbiddenError(message="Admins cannot modify owner roles.")

    if (
        target_membership.role == MembershipRole.OWNER
        and new_role != MembershipRole.OWNER
        and org_queries.count_org_owners(db, org.id) <= 1
    ):
        raise ConflictError(code="last_owner", message="Organization must have at least one owner.")

    old_role = target_membership.role
    target_membership.role = new_role
    db.flush()

    audit_service.record(
        db,
        organization_id=org.id,
        actor_type=ActorType.USER,
        actor_user_id=actor.id,
        action="member.role_changed",
        target_type="membership",
        target_id=str(target_membership.id),
        metadata={"old_role": old_role.value, "new_role": new_role.value},
        request_ctx=request_ctx,
    )
    return target_membership, target_user


def remove_member(
    db: Session,
    org: Organization,
    membership_id: UUID,
    actor: User,
    actor_role: MembershipRole,
    *,
    request_ctx: AuditRequestContext | None = None,
) -> None:
    """Remove a member (admin+ or self). Cannot remove last owner."""
    target = db.scalar(
        select(Membership).where(
            Membership.id == membership_id,
            Membership.organization_id == org.id,
        )
    )
    if target is None:
        raise NotFoundError("Member not found.")

    is_self = target.user_id == actor.id
    if not is_self and actor_role not in (MembershipRole.OWNER, MembershipRole.ADMIN):
        raise ForbiddenError()

    if not is_self and actor_role == MembershipRole.ADMIN and target.role == MembershipRole.OWNER:
        raise ForbiddenError(message="Admins cannot remove an owner.")

    if target.role == MembershipRole.OWNER and org_queries.count_org_owners(db, org.id) <= 1:
        raise ConflictError(code="last_owner", message="Organization must have at least one owner.")

    target_id_str = str(target.id)
    db.delete(target)
    db.flush()

    audit_service.record(
        db,
        organization_id=org.id,
        actor_type=ActorType.USER,
        actor_user_id=actor.id,
        action="member.removed",
        target_type="membership",
        target_id=target_id_str,
        metadata={"self": is_self},
        request_ctx=request_ctx,
    )


def transfer_ownership(
    db: Session,
    org: Organization,
    target_membership_id: UUID,
    actor: User,
    *,
    request_ctx: AuditRequestContext | None = None,
) -> Membership:
    """Transfer owner role to another member and demote current owner to admin."""
    actor_membership = db.scalar(
        select(Membership).where(
            Membership.organization_id == org.id,
            Membership.user_id == actor.id,
        )
    )
    if actor_membership is None or actor_membership.role != MembershipRole.OWNER:
        raise ForbiddenError()

    target_membership = db.scalar(
        select(Membership).where(
            Membership.id == target_membership_id,
            Membership.organization_id == org.id,
        )
    )
    if target_membership is None:
        raise NotFoundError("Member not found.")

    if target_membership.id != actor_membership.id:
        actor_membership.role = MembershipRole.ADMIN
        target_membership.role = MembershipRole.OWNER
        db.flush()

    audit_service.record(
        db,
        organization_id=org.id,
        actor_type=ActorType.USER,
        actor_user_id=actor.id,
        action="ownership.transferred",
        target_type="membership",
        target_id=str(target_membership.id),
        metadata={"new_owner_user_id": str(target_membership.user_id)},
        request_ctx=request_ctx,
    )
    return target_membership
