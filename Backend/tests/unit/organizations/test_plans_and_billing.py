"""Unit tests for plan catalog, effective limit precedence, and Stripe signature validation."""

from __future__ import annotations

import hashlib
import hmac

from app.core.config import Settings
from app.modules.organizations.enums import PlanTier
from app.modules.organizations.models import Organization
from app.modules.organizations.plans import (
    PLAN_CATALOG,
    get_effective_org_limits,
    verify_stripe_signature,
)


def test_plan_catalog_and_effective_limits_precedence() -> None:
    settings = Settings()
    free_org = Organization(name="Starter", slug="starter", plan_tier=PlanTier.FREE, limits={})
    resolved_free = get_effective_org_limits(free_org, settings)
    assert resolved_free["monitors_per_organization"] == settings.limit_monitors_per_org
    assert resolved_free["ai_analyses_per_day"] == settings.ai_daily_analysis_limit_per_org

    pro_org = Organization(name="ProOrg", slug="pro-org", plan_tier=PlanTier.PRO, limits={})
    resolved_pro = get_effective_org_limits(pro_org, settings)
    assert (
        resolved_pro["monitors_per_organization"]
        == PLAN_CATALOG[PlanTier.PRO].limits["monitors_per_organization"]
    )
    assert resolved_pro["ai_analyses_per_day"] == 200

    override_org = Organization(
        name="Override",
        slug="override",
        plan_tier=PlanTier.FREE,
        limits={"notification_channels_per_organization": 2, "reports_per_day": 5},
    )
    resolved_override = get_effective_org_limits(override_org, settings)
    assert resolved_override["notification_channels_per_organization"] == 2
    assert resolved_override["reports_per_day"] == 5


def test_verify_stripe_signature() -> None:
    secret = "whsec_test_secret_value"
    payload = b'{"type":"checkout.session.completed"}'
    ts = "1733560000"
    sig = hmac.new(secret.encode("utf-8"), f"{ts}.".encode() + payload, hashlib.sha256).hexdigest()

    assert verify_stripe_signature(payload, f"t={ts},v1={sig}", secret) is True
    assert verify_stripe_signature(payload, f"t={ts},v1=deadbeef", secret) is False
    assert verify_stripe_signature(payload, None, secret) is False
    assert verify_stripe_signature(payload, f"t={ts},v1={sig}", "") is False
