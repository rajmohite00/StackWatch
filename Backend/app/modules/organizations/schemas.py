"""Pydantic schemas for organizations, memberships, and invitations."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

from app.modules.organizations.constants import ORG_SLUG_RE
from app.modules.organizations.enums import MembershipRole, PlanTier


class OrganizationCreate(BaseModel):
    """Payload to create an organization."""

    name: str = Field(min_length=1, max_length=80)
    slug: str = Field(min_length=3, max_length=48)

    @field_validator("slug")
    @classmethod
    def validate_slug(cls, v: str) -> str:
        normalized = v.strip().lower()
        if not ORG_SLUG_RE.match(normalized):
            raise ValueError(
                "Slug must be 3-48 lowercase alphanumeric characters or hyphens, "
                "starting and ending with a letter or digit."
            )
        return normalized


class OrganizationUpdate(BaseModel):
    """Payload to update an organization."""

    name: str | None = Field(default=None, min_length=1, max_length=80)
    slug: str | None = Field(default=None, min_length=3, max_length=48)

    @field_validator("slug")
    @classmethod
    def validate_slug(cls, v: str | None) -> str | None:
        if v is None:
            return None
        normalized = v.strip().lower()
        if not ORG_SLUG_RE.match(normalized):
            raise ValueError(
                "Slug must be 3-48 lowercase alphanumeric characters or hyphens, "
                "starting and ending with a letter or digit."
            )
        return normalized


class OrganizationDeleteRequest(BaseModel):
    """Typed confirmation payload for deleting an organization."""

    confirm_slug: str = Field(min_length=1, max_length=48)


class OrganizationRead(BaseModel):
    """Organization summary."""

    id: UUID
    name: str
    slug: str
    is_personal: bool
    plan_tier: PlanTier = PlanTier.FREE
    created_at: datetime


class OrgWithRoleRead(OrganizationRead):
    """Organization summary including the current user's role."""

    role: MembershipRole


class MemberUserRead(BaseModel):
    """Minimal user info displayed inside a membership entry."""

    id: UUID
    email: str
    full_name: str


class MembershipRead(BaseModel):
    """Organization member entry."""

    id: UUID
    user: MemberUserRead
    role: MembershipRole
    created_at: datetime


class MembershipRoleUpdate(BaseModel):
    """Payload to update a member's role."""

    role: MembershipRole


class TransferOwnershipRequest(BaseModel):
    """Payload to transfer organization ownership to another member."""

    membership_id: UUID


class InvitationCreate(BaseModel):
    """Payload to invite a user to an organization."""

    email: str = Field(min_length=3, max_length=320)
    role: MembershipRole

    @field_validator("email")
    @classmethod
    def normalize_email(cls, v: str) -> str:
        cleaned = v.strip().lower()
        if "@" not in cleaned or "." not in cleaned.split("@", 1)[1]:
            raise ValueError("Invalid email address.")
        return cleaned

    @field_validator("role")
    @classmethod
    def disallow_owner_invite(cls, v: MembershipRole) -> MembershipRole:
        if v == MembershipRole.OWNER:
            raise ValueError("Cannot invite a member directly as owner.")
        return v


class InvitationRead(BaseModel):
    """Pending organization invitation."""

    id: UUID
    email: str
    role: MembershipRole
    expires_at: datetime
    created_at: datetime


class InvitationAcceptRequest(BaseModel):
    """Token payload to accept an organization invitation."""

    token: str = Field(min_length=10, max_length=256)


class PlanLimitsRead(BaseModel):
    """Effective resource quotas for a plan or organization."""

    members_per_organization: int
    projects_per_organization: int
    monitors_per_organization: int
    min_check_interval_seconds: int
    notification_channels_per_organization: int
    ai_analyses_per_day: int
    code_suggestions_per_day: int
    reports_per_day: int


class PlanDefinitionRead(BaseModel):
    """Billing plan catalog entry."""

    tier: PlanTier
    name: str
    price_monthly_usd: int
    description: str
    limits: PlanLimitsRead


class BillingUsageRead(BaseModel):
    """Live resource consumption counters for an organization."""

    members: int
    projects: int
    monitors: int
    notification_channels: int
    ai_analyses_today: int
    code_suggestions_today: int
    reports_today: int


class OrganizationBillingRead(BaseModel):
    """Organization billing status, quota usage, effective limits, and plan catalog."""

    organization_id: UUID
    plan_tier: PlanTier
    billing_status: str
    billing_email: str | None = None
    stripe_customer_configured: bool = False
    current_period_end: datetime | None = None
    limits: PlanLimitsRead
    usage: BillingUsageRead
    available_plans: list[PlanDefinitionRead]


class BillingPlanUpdateRequest(BaseModel):
    """Payload to change an organization's billing plan tier and billing email."""

    plan_tier: PlanTier
    billing_email: str | None = Field(default=None, max_length=254)

    @field_validator("billing_email")
    @classmethod
    def clean_billing_email(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = v.strip().lower()
        if not cleaned:
            return None
        if "@" not in cleaned or "." not in cleaned.split("@", 1)[1]:
            raise ValueError("Invalid billing email address.")
        return cleaned
