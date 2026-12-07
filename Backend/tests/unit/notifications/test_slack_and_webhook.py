"""Unit tests for Phase 11.4 Slack and SSRF-guarded generic webhook notification senders."""

from __future__ import annotations

import hashlib
import hmac
from unittest.mock import patch

import httpx
import pytest
import respx
from pydantic import SecretStr

from app.core.config import Settings
from app.core.errors import BlockedTargetError, ExternalServiceError
from app.core.netguard import ResolvedTarget, validate_url
from app.modules.notifications.schemas import (
    ChannelCreate,
    NotificationPayload,
    is_valid_slack_webhook_url,
    normalize_generic_webhook_url,
)
from app.modules.notifications.slack import (
    build_slack_payload,
    mask_slack_webhook_url,
    send_slack_webhook,
)
from app.modules.notifications.webhook import (
    build_webhook_payload,
    mask_webhook_url,
    send_generic_webhook,
    sign_webhook_body,
)


def _sample_payload() -> NotificationPayload:
    return NotificationPayload(
        event_type="incident.opened",
        organization_name="Acme Corp",
        organization_slug="acme",
        project_name="Checkout",
        monitor_name="API Health",
        incident_id="inc-123",
        title="HTTP 502 on API Health",
        severity="critical",
        status="open",
        summary="Upstream returned 502 twice.",
        occurred_at="2026-12-07T08:30:00Z",
        incident_url="https://stackwatch.example.com/o/acme/incidents/inc-123",
    )


def test_slack_url_validation_masking_and_delivery() -> None:
    valid_url = "https://hooks.slack.com/services/T0123ABCD/B0456EFGH/secretToken9876"
    assert is_valid_slack_webhook_url(valid_url) is True
    assert is_valid_slack_webhook_url("https://example.com/services/a/b/c") is False

    masked = mask_slack_webhook_url(valid_url)
    assert masked.endswith("••••9876")
    assert "secretToken" not in masked

    body = build_slack_payload(_sample_payload())
    assert "[CRITICAL]" in body["text"]
    assert body["attachments"][0]["color"] == "#dc2626"

    with respx.mock(assert_all_called=True) as mock:
        route = mock.post(valid_url).mock(return_value=httpx.Response(200, text="ok"))
        send_slack_webhook(valid_url, body)
        assert route.called

    with respx.mock(assert_all_called=True) as mock:
        mock.post(valid_url).mock(return_value=httpx.Response(500, text="error"))
        with pytest.raises(ExternalServiceError):
            send_slack_webhook(valid_url, body)


def test_generic_webhook_ssrf_signing_and_delivery(monkeypatch: pytest.MonkeyPatch) -> None:
    prod_settings = Settings(
        app_env="test",
        secret_key=SecretStr("test-secret-key-at-least-32-characters-long"),
        llm_provider="fake",
        check_allow_private_targets=False,
    )
    monkeypatch.setattr("app.modules.notifications.schemas.get_settings", lambda: prod_settings)

    with pytest.raises(ValueError):
        normalize_generic_webhook_url("http://hooks.example.com/notify")
    with pytest.raises(ValueError):
        normalize_generic_webhook_url("https://127.0.0.1/internal")
    with pytest.raises(ValueError):
        normalize_generic_webhook_url("https://169.254.169.254/latest/meta-data")

    clean_url = normalize_generic_webhook_url("https://hooks.example.com/v1/alerts?token=secret123")
    masked = mask_webhook_url(clean_url)
    assert masked == "https://hooks.example.com/v1/alerts"
    assert "token=" not in masked

    channel_input = ChannelCreate(
        type="webhook",  # type: ignore[arg-type]
        name="PagerDuty Hook",
        events=["incident.opened"],
        webhook_url="https://hooks.example.com/v1/alerts",
        signing_secret="super-secret-signing-key",
    )
    assert channel_input.signing_secret == "super-secret-signing-key"

    payload_dict = build_webhook_payload(_sample_payload())
    fake_resolved = ResolvedTarget(
        validated=validate_url("https://hooks.example.com/v1/alerts", allow_private=False),
        pinned_ip="93.184.216.34",
        all_ips=("93.184.216.34",),
    )

    with (
        patch("app.modules.notifications.webhook.resolve_and_check", return_value=fake_resolved),
        respx.mock(assert_all_called=True) as mock,
    ):
        route = mock.post("https://93.184.216.34/v1/alerts").mock(
            return_value=httpx.Response(202, json={"ok": True})
        )
        send_generic_webhook(
            "https://hooks.example.com/v1/alerts",
            payload_dict,
            signing_secret="super-secret-signing-key",
        )
        assert route.called
        req = route.calls[0].request
        ts = req.headers["X-StackWatch-Timestamp"]
        sig = req.headers["X-StackWatch-Signature"]
        expected = hmac.new(
            b"super-secret-signing-key",
            f"{ts}.".encode() + req.content,
            hashlib.sha256,
        ).hexdigest()
        assert sig == f"v1={expected}"
        assert sign_webhook_body(req.content, "super-secret-signing-key", timestamp=int(ts)) == sig

    with (
        patch(
            "app.modules.notifications.webhook.resolve_and_check",
            side_effect=BlockedTargetError("Private target blocked"),
        ),
        pytest.raises(ExternalServiceError),
    ):
        send_generic_webhook("https://hooks.example.com/v1/alerts", payload_dict)
