"""PostgreSQL-backed integration tests for Phase 11.11 billing and plan quotas (AC-32.1)."""

from __future__ import annotations

import hashlib
import hmac
import json
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.modules.organizations.enums import MembershipRole, PlanTier
from tests.factories import make_membership, make_org, make_project, make_user


@pytest.mark.db
def test_ac_32_1_billing_plan_switch_quota_enforcement_and_stripe_webhook(
    pg_client: TestClient,
    db_session: Session,
) -> None:
    password = "StrongPassphrase#2026"
    owner = make_user(
        db_session, email=f"bill-own-{uuid4().hex[:6]}@example.com", password=password
    )
    admin = make_user(
        db_session, email=f"bill-adm-{uuid4().hex[:6]}@example.com", password=password
    )
    org = make_org(
        db_session,
        owner=owner,
        name="Billing Org",
        limits={"notification_channels_per_organization": 1},
    )
    make_membership(db_session, org=org, user=admin, role=MembershipRole.ADMIN)
    make_project(db_session, org=org, name="Billing API")
    db_session.flush()

    # 1. Admin cannot switch plan (owner only -> 403), and tight quota blocks 2nd channel.
    adm_login = pg_client.post(
        "/api/v1/auth/login",
        json={"email": admin.email, "password": password},
        headers={"Origin": "http://localhost:3000"},
    )
    assert adm_login.status_code == 200
    adm_headers = {
        "X-CSRF-Token": pg_client.cookies.get("sw_csrf") or "",
        "Origin": "http://localhost:3000",
    }

    get_bill = pg_client.get(f"/api/v1/organizations/{org.id}/billing")
    assert get_bill.status_code == 200
    bill_data = get_bill.json()["data"]
    assert bill_data["plan_tier"] == "free"
    assert bill_data["usage"]["projects"] == 1
    assert bill_data["limits"]["notification_channels_per_organization"] == 1
    assert [p["tier"] for p in bill_data["available_plans"]] == ["free", "pro", "team"]

    forbidden_plan = pg_client.put(
        f"/api/v1/organizations/{org.id}/billing/plan",
        json={"plan_tier": "pro"},
        headers=adm_headers,
    )
    assert forbidden_plan.status_code == 403

    ch1 = pg_client.post(
        f"/api/v1/organizations/{org.id}/notification-channels",
        json={
            "type": "slack",
            "name": "Slack #1",
            "webhook_url": "https://hooks.slack.com/services/T1/B1/secretone",
            "events": ["incident.opened"],
        },
        headers=adm_headers,
    )
    assert ch1.status_code == 201

    ch2_blocked = pg_client.post(
        f"/api/v1/organizations/{org.id}/notification-channels",
        json={
            "type": "slack",
            "name": "Slack #2",
            "webhook_url": "https://hooks.slack.com/services/T1/B2/secrettwo",
            "events": ["incident.opened"],
        },
        headers=adm_headers,
    )
    assert ch2_blocked.status_code == 409

    # 2. Owner upgrades to Pro -> plan limits updated and 2nd notification channel now succeeds.
    own_login = pg_client.post(
        "/api/v1/auth/login",
        json={"email": owner.email, "password": password},
        headers={"Origin": "http://localhost:3000"},
    )
    assert own_login.status_code == 200
    own_headers = {
        "X-CSRF-Token": pg_client.cookies.get("sw_csrf") or "",
        "Origin": "http://localhost:3000",
    }

    up_resp = pg_client.put(
        f"/api/v1/organizations/{org.id}/billing/plan",
        json={"plan_tier": "pro", "billing_email": "finance@acme.example"},
        headers=own_headers,
    )
    assert up_resp.status_code == 200
    up_data = up_resp.json()["data"]
    assert up_data["plan_tier"] == "pro"
    assert up_data["billing_email"] == "finance@acme.example"
    assert up_data["limits"]["notification_channels_per_organization"] == 50

    ch2_ok = pg_client.post(
        f"/api/v1/organizations/{org.id}/notification-channels",
        json={
            "type": "slack",
            "name": "Slack #2",
            "webhook_url": "https://hooks.slack.com/services/T1/B2/secrettwo",
            "events": ["incident.opened"],
        },
        headers=own_headers,
    )
    assert ch2_ok.status_code == 201

    # 3. Stripe webhook rejects invalid signature (401) and handles signed update (202).
    bad_wh = pg_client.post(
        "/api/v1/billing/stripe/webhook",
        content=b"{}",
        headers={"Stripe-Signature": "t=123,v1=bad"},
    )
    assert bad_wh.status_code == 401

    settings = get_settings()
    orig_secret = settings.stripe_webhook_secret
    from pydantic import SecretStr

    settings.stripe_webhook_secret = SecretStr("whsec_phase11_billing_test")
    try:
        wh_body = json.dumps(
            {
                "type": "customer.subscription.updated",
                "data": {
                    "object": {
                        "id": "sub_12345",
                        "customer": "cus_98765",
                        "status": "active",
                        "metadata": {"organization_id": str(org.id), "plan_tier": "team"},
                    }
                },
            }
        ).encode("utf-8")
        ts = "1733560100"
        sig = hmac.new(
            b"whsec_phase11_billing_test",
            f"{ts}.".encode() + wh_body,
            hashlib.sha256,
        ).hexdigest()
        ok_wh = pg_client.post(
            "/api/v1/billing/stripe/webhook",
            content=wh_body,
            headers={"Stripe-Signature": f"t={ts},v1={sig}"},
        )
        assert ok_wh.status_code == 202
        assert ok_wh.json()["data"]["handled"] is True
        db_session.refresh(org)
        assert org.plan_tier == PlanTier.TEAM
        assert org.stripe_customer_id == "cus_98765"
    finally:
        settings.stripe_webhook_secret = orig_secret
