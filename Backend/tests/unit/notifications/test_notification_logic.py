"""Unit tests for notification validation, masking, recipient opt-in, and throttling."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.modules.notifications.discord import (
    build_discord_embed_payload,
    mask_discord_webhook_url,
)
from app.modules.notifications.email import (
    build_incident_email_body,
    format_email_preview,
    get_confirmed_emails,
    mask_email,
)
from app.modules.notifications.enums import ChannelType
from app.modules.notifications.schemas import (
    ChannelCreate,
    NotificationPayload,
    is_valid_discord_webhook_url,
)
from app.modules.notifications.service import channel_matches_event, should_throttle_delivery


def test_discord_webhook_url_validation_and_masking() -> None:
    valid_urls = [
        "https://discord.com/api/webhooks/123456789012345678/abcDEF_123-xyz",
        "https://discordapp.com/api/webhooks/9876543210/tokenValue-99",
    ]
    for url in valid_urls:
        assert is_valid_discord_webhook_url(url) is True

    invalid_urls = [
        "http://discord.com/api/webhooks/1234/abcd",
        "https://evil.example.com/api/webhooks/1234/abcd",
        "https://discord.com/api/v10/webhooks/1234/abcd",
        "https://discord.com/api/webhooks/notdigits/abcd",
        "https://127.0.0.1/api/webhooks/1234/abcd",
    ]
    for url in invalid_urls:
        assert is_valid_discord_webhook_url(url) is False
        with pytest.raises(ValidationError):
            ChannelCreate(
                type=ChannelType.DISCORD,
                name="Alerts",
                events=["incident.opened"],
                webhook_url=url,
            )

    masked = mask_discord_webhook_url(
        "https://discord.com/api/webhooks/123456789012345678/superSecretToken99"
    )
    assert "superSecretToken" not in masked
    assert masked.endswith("••••en99")


def test_email_channel_validation_and_preview_masking() -> None:
    ch = ChannelCreate(
        type=ChannelType.EMAIL,
        name="On-Call",
        events=["incident.opened", "incident.resolved"],
        recipients=["Alice@Example.com", "alice@example.com", "bob@vendor.io"],
    )
    assert ch.recipients == ["alice@example.com", "bob@vendor.io"]

    with pytest.raises(ValidationError):
        ChannelCreate(
            type=ChannelType.EMAIL,
            name="Too Many",
            events=["incident.opened"],
            recipients=[f"u{i}@example.com" for i in range(11)],
        )

    assert mask_email("alice@example.com") == "a***@example.com"
    preview = format_email_preview(
        [
            {"email": "alice@example.com", "confirmed": True},
            {"email": "bob@vendor.io", "confirmed": False},
        ]
    )
    assert "alice@example.com" not in preview
    assert "a***@example.com" in preview
    assert "b***@vendor.io (pending)" in preview


def test_get_confirmed_emails_filters_unconfirmed_recipients() -> None:
    confirmed = get_confirmed_emails(
        {
            "recipients": [
                {"email": "member@example.com", "confirmed": True},
                {"email": "external-pending@example.com", "confirmed": False},
                {"email": "external-confirmed@example.com", "confirmed": True},
            ]
        }
    )
    assert confirmed == ["member@example.com", "external-confirmed@example.com"]


def test_notification_throttling_and_project_matching() -> None:
    now = datetime(2026, 6, 1, 12, 0, tzinfo=UTC)
    recent = now - timedelta(minutes=5)

    # Opened and resolved always bypass throttle
    assert (
        should_throttle_delivery(event_type="incident.opened", recent_sent_at=recent, now=now)
        is False
    )
    assert (
        should_throttle_delivery(event_type="incident.resolved", recent_sent_at=recent, now=now)
        is False
    )

    # Repeated alerts within 15m are throttled; after 15m allowed
    assert (
        should_throttle_delivery(event_type="ssl.expiring", recent_sent_at=recent, now=now) is True
    )
    assert (
        should_throttle_delivery(
            event_type="ssl.expiring",
            recent_sent_at=now - timedelta(minutes=15),
            now=now,
        )
        is False
    )

    p1, p2 = uuid4(), uuid4()
    assert (
        channel_matches_event(
            ["incident.opened"],
            [p1],
            event_type="incident.opened",
            project_id=p1,
        )
        is True
    )
    assert (
        channel_matches_event(
            ["incident.opened"],
            [p1],
            event_type="incident.opened",
            project_id=p2,
        )
        is False
    )
    assert (
        channel_matches_event(
            ["incident.opened"],
            None,
            event_type="incident.opened",
            project_id=p2,
        )
        is True
    )


def test_notification_payloads_never_leak_secrets() -> None:
    payload = NotificationPayload(
        event_type="incident.opened",
        organization_name="Acme",
        organization_slug="acme",
        project_name="API",
        monitor_name="Public Health",
        incident_id="inc-1",
        title="Public Health is down",
        severity="critical",
        status="open",
        summary="HTTP 503 returned from /health",
        occurred_at="2026-06-01T12:00:00Z",
        incident_url="https://app.example.com/o/acme/incidents/inc-1",
    )
    body = build_incident_email_body(payload)
    embed = build_discord_embed_payload(payload)
    assert "Public Health is down" in body
    assert "Authorization" not in body
    assert embed["embeds"][0]["title"] == "[CRITICAL] Public Health is down"
