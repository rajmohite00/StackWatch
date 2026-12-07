"""PostgreSQL-backed integration tests for Phase 11.4 Slack & generic webhook channels."""

from __future__ import annotations

from unittest.mock import patch
from uuid import UUID, uuid4

import httpx
import pytest
import respx
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.db import get_db
from app.core.netguard import ResolvedTarget, validate_url
from app.main import create_app
from app.modules.notifications.enums import ChannelType, DeliveryStatus
from app.modules.notifications.models import NotificationDelivery
from app.modules.notifications.service import deliver_notification
from tests.conftest import FakeRedis
from tests.factories import make_org, make_user


@pytest.mark.db
def test_ac_22_2_slack_and_webhook_channel_crud_ssrf_and_delivery(
    monkeypatch: pytest.MonkeyPatch,
    fake_redis: FakeRedis,
    db_session: Session,
) -> None:
    strict_settings = Settings(
        app_env="test",
        secret_key=SecretStr("test-secret-key-at-least-32-characters-long"),
        encryption_keys=SecretStr("dGVzdC1lbmNyeXB0aW9uLWtleS0zMi1ieXRlcy1sb25nPQ=="),
        llm_provider="fake",
        check_allow_private_targets=False,
        rate_limit_enabled=True,
    )
    monkeypatch.setattr("app.modules.notifications.schemas.get_settings", lambda: strict_settings)
    monkeypatch.setattr("app.modules.notifications.service.get_settings", lambda: strict_settings)

    password = "StrongPassphrase#2026"
    owner = make_user(
        db_session, email=f"slack-wh-{uuid4().hex[:6]}@example.com", password=password
    )
    org = make_org(db_session, owner=owner, name="Alerts Phase 11.4 Org")
    db_session.flush()

    app = create_app(strict_settings)
    app.dependency_overrides[get_db] = lambda: db_session

    with TestClient(app) as client:
        app.state.redis = fake_redis
        login_resp = client.post(
            "/api/v1/auth/login",
            json={"email": owner.email, "password": password},
            headers={"Origin": "http://localhost:3000"},
        )
        assert login_resp.status_code == 200
        headers = {
            "X-CSRF-Token": client.cookies.get("sw_csrf") or "",
            "Origin": "http://localhost:3000",
        }

        # 1. Invalid Slack webhook URL and private SSRF generic webhook fail with 422.
        bad_slack = client.post(
            f"/api/v1/organizations/{org.id}/notification-channels",
            json={
                "type": "slack",
                "name": "Bad Slack",
                "events": ["incident.opened"],
                "webhook_url": "https://evil.example.com/services/T1/B1/tok",
            },
            headers=headers,
        )
        assert bad_slack.status_code == 422

        ssrf_webhook = client.post(
            f"/api/v1/organizations/{org.id}/notification-channels",
            json={
                "type": "webhook",
                "name": "Localhost SSRF",
                "events": ["incident.opened"],
                "webhook_url": "https://127.0.0.1/hook",
            },
            headers=headers,
        )
        assert ssrf_webhook.status_code == 422

        # 2. Valid Slack channel creates cleanly with masked preview.
        slack_url = "https://hooks.slack.com/services/T0001/B0002/secretTokenABCD"
        slack_resp = client.post(
            f"/api/v1/organizations/{org.id}/notification-channels",
            json={
                "type": "slack",
                "name": "#ops-slack",
                "events": ["incident.opened", "incident.resolved"],
                "webhook_url": slack_url,
            },
            headers=headers,
        )
        assert slack_resp.status_code == 201
        slack_id = slack_resp.json()["data"]["id"]
        assert slack_resp.json()["data"]["type"] == ChannelType.SLACK.value
        assert slack_resp.json()["data"]["config_preview"].endswith("••••ABCD")
        assert "secretTokenABCD" not in slack_resp.text

        # 3. Valid generic webhook with HMAC signing secret creates cleanly without leaking secret.
        wh_url = "https://alerts.example.com/webhooks/stackwatch"
        wh_secret = "signing-secret-token-2026"
        wh_resp = client.post(
            f"/api/v1/organizations/{org.id}/notification-channels",
            json={
                "type": "webhook",
                "name": "PagerDuty Webhook",
                "events": ["incident.opened"],
                "webhook_url": wh_url,
                "signing_secret": wh_secret,
            },
            headers=headers,
        )
        assert wh_resp.status_code == 201
        wh_id = wh_resp.json()["data"]["id"]
        assert "[signed]" in wh_resp.json()["data"]["config_preview"]
        assert wh_secret not in wh_resp.text

        # 4. Trigger queued test deliveries and run deliver_notification with mocked HTTP transport.
        with patch("app.modules.notifications.service.after_commit"):
            test_slack = client.post(
                f"/api/v1/notification-channels/{slack_id}/test",
                headers=headers,
            )
            test_wh = client.post(
                f"/api/v1/notification-channels/{wh_id}/test",
                headers=headers,
            )
        assert test_slack.status_code == 200
        assert test_wh.status_code == 200
        slack_delivery_id = test_slack.json()["data"]["delivery_id"]
        wh_delivery_id = test_wh.json()["data"]["delivery_id"]

    db_session.flush()
    fake_resolved = ResolvedTarget(
        validated=validate_url(wh_url, allow_private=False),
        pinned_ip="93.184.216.34",
        all_ips=("93.184.216.34",),
    )
    payload_dict = {
        "event_type": "channel.test",
        "organization_name": org.name,
        "organization_slug": org.slug,
        "project_name": "Workspace",
        "monitor_name": "Test notification",
        "title": "Test alert",
        "severity": "info",
        "status": "test",
        "summary": "Phase 11.4 test delivery",
    }

    with (
        patch.object(db_session, "commit", side_effect=db_session.flush),
        patch("app.modules.notifications.webhook.resolve_and_check", return_value=fake_resolved),
        respx.mock(assert_all_called=True) as mock,
    ):
        slack_route = mock.post(slack_url).mock(return_value=httpx.Response(200, text="ok"))
        wh_route = mock.post("https://93.184.216.34/webhooks/stackwatch").mock(
            return_value=httpx.Response(200, json={"received": True})
        )
        deliver_notification(
            db_session,
            delivery_id=UUID(slack_delivery_id),
            payload_data=payload_dict,
        )
        deliver_notification(
            db_session,
            delivery_id=UUID(wh_delivery_id),
            payload_data=payload_dict,
        )
        assert slack_route.called
        assert wh_route.called
        assert "X-StackWatch-Signature" in wh_route.calls[0].request.headers

    slack_deliv = db_session.get(NotificationDelivery, UUID(slack_delivery_id))
    wh_deliv = db_session.get(NotificationDelivery, UUID(wh_delivery_id))
    assert slack_deliv is not None and slack_deliv.status == DeliveryStatus.SENT
    assert wh_deliv is not None and wh_deliv.status == DeliveryStatus.SENT
