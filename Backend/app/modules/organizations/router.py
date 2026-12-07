"""Organizations, members, and invitations API routes."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Header, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.deps import OrgContext, get_current_user, get_request_context, require_org_role
from app.core.errors import ForbiddenError, NotFoundError
from app.core.pagination import SingleResponse
from app.modules.audit.schemas import AuditRequestContext
from app.modules.organizations import queries as org_queries
from app.modules.organizations import service as org_service
from app.modules.organizations.enums import MembershipRole, has_min_role
from app.modules.organizations.models import Invitation
from app.modules.organizations.schemas import (
    BillingPlanUpdateRequest,
    InvitationAcceptRequest,
    InvitationCreate,
    InvitationRead,
    MembershipRead,
    MembershipRoleUpdate,
    MemberUserRead,
    OrganizationBillingRead,
    OrganizationCreate,
    OrganizationDeleteRequest,
    OrganizationRead,
    OrganizationUpdate,
    OrgWithRoleRead,
    TransferOwnershipRequest,
)
from app.modules.users.models import User

router = APIRouter(tags=["organizations"])


@router.get("/organizations", response_model=SingleResponse[list[OrgWithRoleRead]])
def list_organizations(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> SingleResponse[list[OrgWithRoleRead]]:
    """List all organizations the current user belongs to."""
    rows = org_queries.list_orgs_for_user(db, user.id)
    return SingleResponse(
        data=[
            OrgWithRoleRead(
                id=org.id,
                name=org.name,
                slug=org.slug,
                is_personal=org.is_personal,
                plan_tier=org.plan_tier,
                created_at=org.created_at,
                role=role,
            )
            for org, role in rows
        ]
    )


@router.post(
    "/organizations",
    status_code=status.HTTP_201_CREATED,
    response_model=SingleResponse[OrganizationRead],
)
def create_organization(
    payload: OrganizationCreate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    request_ctx: AuditRequestContext = Depends(get_request_context),
) -> SingleResponse[OrganizationRead]:
    """Create a new organization owned by the current user."""
    org = org_service.create_organization(db, user, payload, request_ctx=request_ctx)
    return SingleResponse(
        data=OrganizationRead(
            id=org.id,
            name=org.name,
            slug=org.slug,
            is_personal=org.is_personal,
            plan_tier=org.plan_tier,
            created_at=org.created_at,
        )
    )


@router.get("/organizations/{org_id}", response_model=SingleResponse[OrganizationRead])
def get_organization(
    ctx: OrgContext = Depends(require_org_role(MembershipRole.VIEWER)),
) -> SingleResponse[OrganizationRead]:
    """Return organization details."""
    org = ctx.organization
    return SingleResponse(
        data=OrganizationRead(
            id=org.id,
            name=org.name,
            slug=org.slug,
            is_personal=org.is_personal,
            plan_tier=org.plan_tier,
            created_at=org.created_at,
        )
    )


@router.patch("/organizations/{org_id}", response_model=SingleResponse[OrganizationRead])
def update_organization(
    payload: OrganizationUpdate,
    ctx: OrgContext = Depends(require_org_role(MembershipRole.ADMIN)),
    db: Session = Depends(get_db),
    request_ctx: AuditRequestContext = Depends(get_request_context),
) -> SingleResponse[OrganizationRead]:
    """Update organization name or slug."""
    org = org_service.update_organization(
        db, ctx.organization, ctx.user, payload, request_ctx=request_ctx
    )
    return SingleResponse(
        data=OrganizationRead(
            id=org.id,
            name=org.name,
            slug=org.slug,
            is_personal=org.is_personal,
            plan_tier=org.plan_tier,
            created_at=org.created_at,
        )
    )


@router.delete("/organizations/{org_id}", status_code=status.HTTP_202_ACCEPTED)
def delete_organization(
    payload: OrganizationDeleteRequest,
    ctx: OrgContext = Depends(require_org_role(MembershipRole.OWNER)),
    db: Session = Depends(get_db),
    request_ctx: AuditRequestContext = Depends(get_request_context),
) -> dict[str, str]:
    """Delete an organization after confirming its slug."""
    org_service.delete_organization(
        db,
        ctx.organization,
        ctx.user,
        confirm_slug=payload.confirm_slug,
        request_ctx=request_ctx,
    )
    return {"status": "accepted"}


@router.get("/organizations/{org_id}/members", response_model=SingleResponse[list[MembershipRead]])
def list_members(
    ctx: OrgContext = Depends(require_org_role(MembershipRole.VIEWER)),
    db: Session = Depends(get_db),
) -> SingleResponse[list[MembershipRead]]:
    """List organization members."""
    rows = org_queries.list_members(db, ctx.organization.id)
    return SingleResponse(
        data=[
            MembershipRead(
                id=m.id,
                user=MemberUserRead(id=u.id, email=u.email, full_name=u.full_name),
                role=m.role,
                created_at=m.created_at,
            )
            for m, u in rows
        ]
    )


@router.patch(
    "/organizations/{org_id}/members/{membership_id}",
    response_model=SingleResponse[MembershipRead],
)
def update_member_role(
    membership_id: UUID,
    payload: MembershipRoleUpdate,
    ctx: OrgContext = Depends(require_org_role(MembershipRole.ADMIN)),
    db: Session = Depends(get_db),
    request_ctx: AuditRequestContext = Depends(get_request_context),
) -> SingleResponse[MembershipRead]:
    """Change a member's role."""
    membership, member_user = org_service.change_member_role(
        db,
        ctx.organization,
        membership_id,
        payload.role,
        ctx.user,
        ctx.membership.role,
        request_ctx=request_ctx,
    )
    return SingleResponse(
        data=MembershipRead(
            id=membership.id,
            user=MemberUserRead(
                id=member_user.id, email=member_user.email, full_name=member_user.full_name
            ),
            role=membership.role,
            created_at=membership.created_at,
        )
    )


@router.delete(
    "/organizations/{org_id}/members/{membership_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def remove_member(
    membership_id: UUID,
    ctx: OrgContext = Depends(require_org_role(MembershipRole.VIEWER)),
    db: Session = Depends(get_db),
    request_ctx: AuditRequestContext = Depends(get_request_context),
) -> None:
    """Remove a member (admin+) or leave the organization (self)."""
    org_service.remove_member(
        db,
        ctx.organization,
        membership_id,
        ctx.user,
        ctx.membership.role,
        request_ctx=request_ctx,
    )


@router.post(
    "/organizations/{org_id}/transfer-ownership",
    response_model=SingleResponse[MembershipRead],
)
def transfer_ownership(
    payload: TransferOwnershipRequest,
    ctx: OrgContext = Depends(require_org_role(MembershipRole.OWNER)),
    db: Session = Depends(get_db),
    request_ctx: AuditRequestContext = Depends(get_request_context),
) -> SingleResponse[MembershipRead]:
    """Transfer organization ownership to another member."""
    updated = org_service.transfer_ownership(
        db,
        ctx.organization,
        payload.membership_id,
        ctx.user,
        request_ctx=request_ctx,
    )
    rows = org_queries.list_members(db, ctx.organization.id)
    target_user = next((u for m, u in rows if m.id == updated.id), ctx.user)
    return SingleResponse(
        data=MembershipRead(
            id=updated.id,
            user=MemberUserRead(
                id=target_user.id, email=target_user.email, full_name=target_user.full_name
            ),
            role=updated.role,
            created_at=updated.created_at,
        )
    )


@router.get(
    "/organizations/{org_id}/invitations",
    response_model=SingleResponse[list[InvitationRead]],
)
def list_invitations(
    ctx: OrgContext = Depends(require_org_role(MembershipRole.ADMIN)),
    db: Session = Depends(get_db),
) -> SingleResponse[list[InvitationRead]]:
    """List pending invitations for an organization."""
    invites = org_queries.list_pending_invitations(db, ctx.organization.id)
    return SingleResponse(
        data=[
            InvitationRead(
                id=inv.id,
                email=inv.email,
                role=inv.role,
                expires_at=inv.expires_at,
                created_at=inv.created_at,
            )
            for inv in invites
        ]
    )


@router.post(
    "/organizations/{org_id}/invitations",
    status_code=status.HTTP_201_CREATED,
    response_model=SingleResponse[InvitationRead],
)
def create_invitation(
    payload: InvitationCreate,
    ctx: OrgContext = Depends(require_org_role(MembershipRole.ADMIN)),
    db: Session = Depends(get_db),
    request_ctx: AuditRequestContext = Depends(get_request_context),
) -> SingleResponse[InvitationRead]:
    """Send an organization invitation."""
    inv = org_service.invite_member(
        db, ctx.organization, ctx.user, payload, request_ctx=request_ctx
    )
    return SingleResponse(
        data=InvitationRead(
            id=inv.id,
            email=inv.email,
            role=inv.role,
            expires_at=inv.expires_at,
            created_at=inv.created_at,
        )
    )


@router.delete("/invitations/{invitation_id}", status_code=status.HTTP_204_NO_CONTENT)
def revoke_invitation(
    invitation_id: UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    """Revoke a pending invitation (admin+ of the invitation's organization)."""
    inv = db.scalar(select(Invitation).where(Invitation.id == invitation_id))
    if inv is None:
        raise NotFoundError("Invitation not found.")
    resolved = org_queries.get_org_membership(
        db, organization_id=inv.organization_id, user_id=user.id
    )
    if resolved is None:
        raise NotFoundError("Invitation not found.")
    org, membership = resolved
    if not has_min_role(membership.role, MembershipRole.ADMIN):
        raise ForbiddenError()
    org_service.revoke_invitation(db, org, invitation_id, user)


@router.post("/invitations/accept", response_model=SingleResponse[OrgWithRoleRead])
def accept_invitation(
    payload: InvitationAcceptRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    request_ctx: AuditRequestContext = Depends(get_request_context),
) -> SingleResponse[OrgWithRoleRead]:
    """Accept an invitation token for the authenticated user."""
    org, role = org_service.accept_invitation(db, user, payload.token, request_ctx=request_ctx)
    return SingleResponse(
        data=OrgWithRoleRead(
            id=org.id,
            name=org.name,
            slug=org.slug,
            is_personal=org.is_personal,
            plan_tier=org.plan_tier,
            created_at=org.created_at,
            role=role,
        )
    )


@router.get(
    "/organizations/{org_id}/billing",
    response_model=SingleResponse[OrganizationBillingRead],
)
def get_organization_billing(
    ctx: OrgContext = Depends(require_org_role(MembershipRole.VIEWER)),
    db: Session = Depends(get_db),
) -> SingleResponse[OrganizationBillingRead]:
    """Return current plan tier, quota limits, live usage counters, and plan catalog."""
    return SingleResponse(data=org_service.get_organization_billing(db, ctx.organization))


@router.put(
    "/organizations/{org_id}/billing/plan",
    response_model=SingleResponse[OrganizationBillingRead],
)
def update_organization_billing_plan(
    payload: BillingPlanUpdateRequest,
    ctx: OrgContext = Depends(require_org_role(MembershipRole.OWNER)),
    db: Session = Depends(get_db),
    request_ctx: AuditRequestContext = Depends(get_request_context),
) -> SingleResponse[OrganizationBillingRead]:
    """Update organization plan tier and billing email (owner only)."""
    return SingleResponse(
        data=org_service.change_organization_plan(
            db,
            ctx.organization,
            ctx.user,
            payload,
            request_ctx=request_ctx,
        )
    )


@router.post("/billing/stripe/webhook", status_code=status.HTTP_202_ACCEPTED)
async def stripe_billing_webhook(
    request: Request,
    stripe_signature: str | None = Header(default=None, alias="Stripe-Signature"),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    """Receive signed Stripe subscription lifecycle webhook events."""
    raw_body = await request.body()
    result = org_service.handle_stripe_webhook(
        db,
        raw_body=raw_body,
        signature_header=stripe_signature,
    )
    return {"data": result}
