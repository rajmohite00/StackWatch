"""Billing plan catalog, quota resolution, and Stripe webhook verification helpers."""

from __future__ import annotations

import hashlib
import hmac
from dataclasses import dataclass

from app.core.config import Settings
from app.modules.organizations.enums import PlanTier
from app.modules.organizations.models import Organization


@dataclass(frozen=True, slots=True)
class PlanSpec:
    """Definition of a subscription plan tier and its resource quotas."""

    tier: PlanTier
    name: str
    price_monthly_usd: int
    description: str
    limits: dict[str, int]


PLAN_CATALOG: dict[PlanTier, PlanSpec] = {
    PlanTier.FREE: PlanSpec(
        tier=PlanTier.FREE,
        name="Free",
        price_monthly_usd=0,
        description="Starter tier for small services, hobby apps, and evaluation.",
        limits={
            "members_per_organization": 25,
            "projects_per_organization": 20,
            "monitors_per_organization": 50,
            "min_check_interval_seconds": 60,
            "notification_channels_per_organization": 10,
            "ai_analyses_per_day": 20,
            "code_suggestions_per_day": 10,
            "reports_per_day": 20,
        },
    ),
    PlanTier.PRO: PlanSpec(
        tier=PlanTier.PRO,
        name="Pro",
        price_monthly_usd=29,
        description="Production tier for growing teams with higher monitor and AI quotas.",
        limits={
            "members_per_organization": 100,
            "projects_per_organization": 100,
            "monitors_per_organization": 250,
            "min_check_interval_seconds": 60,
            "notification_channels_per_organization": 50,
            "ai_analyses_per_day": 200,
            "code_suggestions_per_day": 100,
            "reports_per_day": 200,
        },
    ),
    PlanTier.TEAM: PlanSpec(
        tier=PlanTier.TEAM,
        name="Team",
        price_monthly_usd=99,
        description="Scale tier for multi-service engineering organizations.",
        limits={
            "members_per_organization": 500,
            "projects_per_organization": 500,
            "monitors_per_organization": 1000,
            "min_check_interval_seconds": 30,
            "notification_channels_per_organization": 200,
            "ai_analyses_per_day": 1000,
            "code_suggestions_per_day": 500,
            "reports_per_day": 1000,
        },
    ),
}


def get_effective_org_limits(org: Organization | None, settings: Settings) -> dict[str, int]:
    """Resolve effective resource quotas by combining settings, plan tier, and org.limits."""
    tier = org.plan_tier if org is not None else PlanTier.FREE
    plan_limits = dict(PLAN_CATALOG.get(tier, PLAN_CATALOG[PlanTier.FREE]).limits)
    if tier == PlanTier.FREE:
        plan_limits.update(
            {
                "members_per_organization": settings.limit_members_per_org,
                "projects_per_organization": settings.limit_projects_per_org,
                "monitors_per_organization": settings.limit_monitors_per_org,
                "min_check_interval_seconds": settings.limit_min_check_interval_seconds,
                "notification_channels_per_organization": (
                    settings.limit_notification_channels_per_org
                ),
                "ai_analyses_per_day": settings.ai_daily_analysis_limit_per_org,
                "code_suggestions_per_day": settings.ai_daily_suggestion_limit_per_org,
                "reports_per_day": settings.limit_reports_per_org_per_day,
            }
        )
    if org is not None and isinstance(org.limits, dict):
        for key, value in org.limits.items():
            if (
                key in plan_limits
                and isinstance(value, int | float)
                and not isinstance(value, bool)
            ):
                plan_limits[key] = int(value)
    return plan_limits


def verify_stripe_signature(payload: bytes, signature_header: str | None, secret: str) -> bool:
    """Verify a Stripe `Stripe-Signature` header (`t=...,v1=...`) using HMAC-SHA256."""
    if not secret or not signature_header:
        return False

    timestamp: str | None = None
    v1_sigs: list[str] = []
    for part in signature_header.split(","):
        key, _, val = part.strip().partition("=")
        if key == "t" and val:
            timestamp = val
        elif key == "v1" and val:
            v1_sigs.append(val)

    if not timestamp or not v1_sigs:
        return False

    signed_payload = f"{timestamp}.".encode() + payload
    expected = hmac.new(secret.encode("utf-8"), signed_payload, hashlib.sha256).hexdigest()
    return any(hmac.compare_digest(expected, sig) for sig in v1_sigs)
