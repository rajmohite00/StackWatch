"""Organization, membership, and invitation business logic."""

from __future__ import annotations

import json
import re
import secrets
from datetime import UTC, datetime, timedelta
from typing import Any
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
    UnauthenticatedError,
    ValidationFailedError,
)
from app.core.security import generate_token, hash_token
from app.core.time import utcnow
from app.modules.audit import service as audit_service
from app.modules.audit.enums import ActorType
from app.modules.audit.schemas import AuditRequestContext
from app.modules.organizations import queries as org_queries
from app.modules.organizations.constants import INVITATION_EXPIRY_DAYS
from app.modules.organizations.enums import MembershipRole, PlanTier
from app.modules.organizations.models import Invitation, Membership, Organization
from app.modules.organizations.plans import (
    PLAN_CATALOG,
    get_effective_org_limits,
    verify_stripe_signature,
)
from app.modules.organizations.schemas import (
    BillingPlanUpdateRequest,
    BillingUsageRead,
    InvitationCreate,
    OrganizationBillingRead,
    OrganizationCreate,
    OrganizationUpdate,
    PlanDefinitionRead,
    PlanLimitsRead,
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


def _build_plan_catalog() -> list[PlanDefinitionRead]:
    return [
        PlanDefinitionRead(
            tier=spec.tier,
            name=spec.name,
            price_monthly_usd=spec.price_monthly_usd,
            description=spec.description,
            limits=PlanLimitsRead(**spec.limits),
        )
        for spec in PLAN_CATALOG.values()
    ]


def get_organization_billing(db: Session, org: Organization) -> OrganizationBillingRead:
    """Return plan tier, billing metadata, resolved quotas, live usage, and plan catalog."""
    now = utcnow()
    day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    since_24h = now - timedelta(hours=24)
    limits = get_effective_org_limits(org, get_settings())
    usage = org_queries.count_org_billing_usage(
        db,
        organization_id=org.id,
        day_start=day_start,
        since_24h=since_24h,
    )
    return OrganizationBillingRead(
        organization_id=org.id,
        plan_tier=org.plan_tier,
        billing_status=org.billing_status,
        billing_email=org.billing_email,
        stripe_customer_configured=bool(org.stripe_customer_id),
        current_period_end=org.current_period_end,
        limits=PlanLimitsRead(**limits),
        usage=BillingUsageRead(**usage),
        available_plans=_build_plan_catalog(),
    )


def change_organization_plan(
    db: Session,
    org: Organization,
    actor: User,
    data: BillingPlanUpdateRequest,
    *,
    request_ctx: AuditRequestContext | None = None,
) -> OrganizationBillingRead:
    """Switch an organization's plan tier, sync quota limits, and record an audit entry."""
    previous_tier = org.plan_tier
    spec = PLAN_CATALOG[data.plan_tier]
    org.plan_tier = data.plan_tier
    org.billing_status = "active"
    org.limits = dict(spec.limits)
    if "billing_email" in data.model_fields_set:
        org.billing_email = data.billing_email
    db.flush()

    audit_service.record(
        db,
        organization_id=org.id,
        actor_type=ActorType.USER,
        actor_user_id=actor.id,
        action="organization.plan_updated",
        target_type="organization",
        target_id=str(org.id),
        metadata={
            "previous_plan": previous_tier.value,
            "plan_tier": data.plan_tier.value,
        },
        request_ctx=request_ctx,
    )
    return get_organization_billing(db, org)


def handle_stripe_webhook(
    db: Session,
    *,
    raw_body: bytes,
    signature_header: str | None,
) -> dict[str, Any]:
    """Verify Stripe-Signature HMAC and apply subscription lifecycle events safely."""
    secret = get_settings().stripe_webhook_secret.get_secret_value()
    if not verify_stripe_signature(raw_body, signature_header, secret):
        raise UnauthenticatedError(
            code="invalid_signature",
            message="Invalid Stripe webhook signature.",
        )

    try:
        event_obj = json.loads(raw_body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise BadRequestError(
            code="invalid_payload",
            message="Malformed JSON payload.",
        ) from exc

    if not isinstance(event_obj, dict):
        raise BadRequestError(code="invalid_payload", message="Expected JSON object.")

    event_type = str(event_obj.get("type") or "")
    data_wrap = event_obj.get("data")
    payload_obj: dict[str, Any] = (
        dict(data_wrap["object"])
        if isinstance(data_wrap, dict) and isinstance(data_wrap.get("object"), dict)
        else {}
    )
    metadata = payload_obj.get("metadata")
    meta_dict: dict[str, Any] = dict(metadata) if isinstance(metadata, dict) else {}

    org: Organization | None = None
    org_id_raw = meta_dict.get("organization_id")
    if isinstance(org_id_raw, str):
        try:
            org = db.scalar(
                select(Organization).where(
                    Organization.id == UUID(org_id_raw),
                    Organization.deleted_at.is_(None),
                )
            )
        except ValueError:
            org = None

    customer_id = payload_obj.get("customer")
    if org is None and isinstance(customer_id, str) and customer_id:
        org = db.scalar(
            select(Organization).where(
                Organization.stripe_customer_id == customer_id,
                Organization.deleted_at.is_(None),
            )
        )

    if org is None:
        return {"received": True, "handled": False, "event_type": event_type}

    if isinstance(customer_id, str) and customer_id:
        org.stripe_customer_id = customer_id

    if event_type == "customer.subscription.deleted":
        org.plan_tier = PlanTier.FREE
        org.billing_status = "canceled"
        org.stripe_subscription_id = None
        org.limits = dict(PLAN_CATALOG[PlanTier.FREE].limits)
    elif event_type in ("checkout.session.completed", "customer.subscription.updated"):
        tier_raw = str(meta_dict.get("plan_tier") or org.plan_tier.value).lower()
        target_tier = (
            PlanTier(tier_raw) if tier_raw in {t.value for t in PlanTier} else PlanTier.PRO
        )
        org.plan_tier = target_tier
        org.limits = dict(PLAN_CATALOG[target_tier].limits)
        sub_id = payload_obj.get("subscription") or payload_obj.get("id")
        if isinstance(sub_id, str) and sub_id.startswith("sub_"):
            org.stripe_subscription_id = sub_id
        status_raw = payload_obj.get("status")
        if isinstance(status_raw, str) and status_raw:
            org.billing_status = status_raw[:24]
        else:
            org.billing_status = "active"
        period_end = payload_obj.get("current_period_end")
        if isinstance(period_end, int | float) and not isinstance(period_end, bool):
            org.current_period_end = datetime.fromtimestamp(float(period_end), tz=UTC)

    db.flush()
    audit_service.record(
        db,
        organization_id=org.id,
        actor_type=ActorType.SYSTEM,
        actor_user_id=None,
        action="organization.billing_webhook_processed",
        target_type="organization",
        target_id=str(org.id),
        metadata={"event_type": event_type, "plan_tier": org.plan_tier.value},
    )
    return {"received": True, "handled": True, "event_type": event_type}
