"""Notification channel and delivery status enums."""

from __future__ import annotations

from enum import StrEnum


class ChannelType(StrEnum):
    """Supported notification channels."""

    EMAIL = "email"
    DISCORD = "discord"


class DeliveryStatus(StrEnum):
    """Notification delivery status."""

    QUEUED = "queued"
    SENT = "sent"
    FAILED = "failed"
    THROTTLED = "throttled"
