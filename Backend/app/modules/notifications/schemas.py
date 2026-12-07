"""Pydantic schemas and payload definitions for notifications."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from urllib.parse import urlsplit
from uuid import UUID

from pydantic import BaseModel, Field, field_validator, model_validator

from app.core.config import get_settings
from app.core.errors import BlockedTargetError, ValidationFailedError
from app.core.netguard import validate_url
from app.modules.notifications.enums import ChannelType, DeliveryStatus

DISCORD_WEBHOOK_RE = re.compile(r"^https://(discord\.com|discordapp\.com)/api/webhooks/\d+/[\w-]+$")
SLACK_WEBHOOK_RE = re.compile(
    r"^https://hooks\.slack\.com/services/[A-Za-z0-9]+/[A-Za-z0-9]+/[A-Za-z0-9]+$"
)
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

ALLOWED_NOTIFICATION_EVENTS: frozenset[str] = frozenset(
    {
        "incident.opened",
        "incident.resolved",
        "ssl.expiring",
        "deployment.failed",
        "analysis.completed",
        "pull_request.created",
    }
)

ALWAYS_DELIVER_EVENTS: frozenset[str] = frozenset(
    {
        "incident.opened",
        "incident.resolved",
        "channel.test",
    }
)

THROTTLE_WINDOW_SECONDS = 15 * 60


def is_valid_discord_webhook_url(url: str) -> bool:
    """Return True if url matches the strict Discord webhook URL pattern."""
    return bool(DISCORD_WEBHOOK_RE.fullmatch(url.strip()))


def is_valid_slack_webhook_url(url: str) -> bool:
    """Return True if url matches the strict Slack incoming webhook URL pattern."""
    return bool(SLACK_WEBHOOK_RE.fullmatch(url.strip()))


def normalize_generic_webhook_url(url: str) -> str:
    """Validate an external webhook URL against scheme and SSRF allow/block rules."""
    cleaned = url.strip()
    parts = urlsplit(cleaned)
    allow_private = get_settings().check_allow_private_targets
    if parts.scheme != "https" and not (allow_private and parts.scheme == "http"):
        raise ValueError("Webhook URL must use https://.")
    try:
        validate_url(cleaned, allow_private=allow_private)
    except (BlockedTargetError, ValidationFailedError) as exc:
        raise ValueError(exc.message) from exc
    return cleaned


def normalize_emails(raw_emails: list[str]) -> list[str]:
    """Validate, lowercase, and deduplicate 1..10 email addresses."""
    if not raw_emails or len(raw_emails) > 10:
        raise ValueError("Email channels must configure between 1 and 10 recipients.")
    seen: set[str] = set()
    cleaned: list[str] = []
    for item in raw_emails:
        addr = item.strip().lower()
        if len(addr) > 320 or not EMAIL_RE.fullmatch(addr):
            raise ValueError(f"Invalid email address: {item}")
        if addr not in seen:
            seen.add(addr)
            cleaned.append(addr)
    return cleaned


def normalize_events(events: list[str]) -> list[str]:
    """Validate and deduplicate subscribed notification events."""
    if not events:
        raise ValueError("At least one notification event must be selected.")
    seen: set[str] = set()
    cleaned: list[str] = []
    for ev in events:
        val = ev.strip()
        if val not in ALLOWED_NOTIFICATION_EVENTS:
            raise ValueError(f"Unsupported notification event: {val}")
        if val not in seen:
            seen.add(val)
            cleaned.append(val)
    return cleaned


@dataclass(frozen=True, slots=True)
class NotificationPayload:
    """Sanitized alert payload containing zero secrets or target credentials."""

    event_type: str
    organization_name: str
    organization_slug: str
    project_name: str
    monitor_name: str
    incident_id: str | None
    title: str
    severity: str
    status: str
    summary: str
    occurred_at: str
    incident_url: str


class ChannelCreate(BaseModel):
    """Payload to create an email, Discord, Slack, or generic webhook notification channel."""

    type: ChannelType
    name: str = Field(min_length=1, max_length=80)
    events: list[str] = Field(min_length=1, max_length=10)
    project_ids: list[UUID] | None = Field(default=None, max_length=50)
    enabled: bool = True
    recipients: list[str] | None = None
    webhook_url: str | None = Field(default=None, max_length=500)
    signing_secret: str | None = Field(default=None, min_length=8, max_length=256)

    @field_validator("name")
    @classmethod
    def clean_name(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Channel name cannot be blank.")
        return cleaned

    @field_validator("events")
    @classmethod
    def validate_events(cls, v: list[str]) -> list[str]:
        return normalize_events(v)

    @model_validator(mode="after")
    def validate_channel_config(self) -> ChannelCreate:
        if self.type == ChannelType.EMAIL:
            if not self.recipients:
                raise ValueError("Email channels require 1 to 10 recipients.")
            self.recipients = normalize_emails(self.recipients)
            if self.webhook_url:
                raise ValueError("webhook_url is not valid for email channels.")
            if self.signing_secret:
                raise ValueError("signing_secret is only valid for generic webhook channels.")
        elif self.type == ChannelType.DISCORD:
            if not self.webhook_url or not is_valid_discord_webhook_url(self.webhook_url):
                raise ValueError(
                    "Discord webhook_url must match https://discord.com/api/webhooks/<id>/<token>."
                )
            self.webhook_url = self.webhook_url.strip()
            if self.recipients:
                raise ValueError("recipients is only valid for email channels.")
            if self.signing_secret:
                raise ValueError("signing_secret is only valid for generic webhook channels.")
        elif self.type == ChannelType.SLACK:
            if not self.webhook_url or not is_valid_slack_webhook_url(self.webhook_url):
                raise ValueError(
                    "Slack webhook_url must match https://hooks.slack.com/services/<T>/<B>/<token>."
                )
            self.webhook_url = self.webhook_url.strip()
            if self.recipients:
                raise ValueError("recipients is only valid for email channels.")
            if self.signing_secret:
                raise ValueError("signing_secret is only valid for generic webhook channels.")
        elif self.type == ChannelType.WEBHOOK:
            if not self.webhook_url:
                raise ValueError("Generic webhook channels require a webhook_url.")
            self.webhook_url = normalize_generic_webhook_url(self.webhook_url)
            if self.recipients:
                raise ValueError("recipients is only valid for email channels.")
            if self.signing_secret is not None:
                cleaned_secret = self.signing_secret.strip()
                if len(cleaned_secret) < 8:
                    raise ValueError("signing_secret must be at least 8 characters.")
                self.signing_secret = cleaned_secret
        return self


class ChannelUpdate(BaseModel):
    """Payload to update an existing notification channel."""

    name: str | None = Field(default=None, min_length=1, max_length=80)
    events: list[str] | None = Field(default=None, min_length=1, max_length=10)
    project_ids: list[UUID] | None = Field(default=None, max_length=50)
    enabled: bool | None = None
    recipients: list[str] | None = None
    webhook_url: str | None = Field(default=None, max_length=500)
    signing_secret: str | None = Field(default=None, max_length=256)

    @field_validator("name")
    @classmethod
    def clean_name(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Channel name cannot be blank.")
        return cleaned

    @field_validator("events")
    @classmethod
    def validate_events(cls, v: list[str] | None) -> list[str] | None:
        if v is None:
            return None
        return normalize_events(v)

    @field_validator("recipients")
    @classmethod
    def validate_recipients(cls, v: list[str] | None) -> list[str] | None:
        if v is None:
            return None
        return normalize_emails(v)

    @field_validator("webhook_url")
    @classmethod
    def validate_webhook_url(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = v.strip()
        if not cleaned.startswith(("https://", "http://")):
            raise ValueError("webhook_url must start with https:// or http://.")
        return cleaned

    @field_validator("signing_secret")
    @classmethod
    def validate_signing_secret(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = v.strip()
        if not cleaned:
            return None
        if len(cleaned) < 8:
            raise ValueError("signing_secret must be at least 8 characters.")
        return cleaned


class ChannelRead(BaseModel):
    """Public representation of a notification channel (encrypted secrets omitted)."""

    id: UUID
    organization_id: UUID
    type: ChannelType
    name: str
    config_preview: str
    events: list[str]
    project_ids: list[UUID] | None
    enabled: bool
    created_by_user_id: UUID | None
    created_at: datetime
    updated_at: datetime


class DeliveryRead(BaseModel):
    """Notification delivery history record."""

    id: UUID
    organization_id: UUID
    channel_id: UUID
    event_type: str
    incident_id: UUID | None
    dedup_key: str
    status: DeliveryStatus
    attempts: int
    last_error: str | None
    sent_at: datetime | None
    created_at: datetime


class ConfirmRecipientRequest(BaseModel):
    """Token payload for confirming a non-member email notification recipient."""

    token: str = Field(min_length=10, max_length=512)


class ConfirmRecipientResponse(BaseModel):
    """Confirmation result for an email notification recipient."""

    confirmed: bool
    email: str
    channel_id: UUID


class TestNotificationResponse(BaseModel):
    """Result of triggering a channel test notification."""

    delivery_id: UUID
    status: DeliveryStatus
