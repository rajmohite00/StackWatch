"""GitHub App integration enums."""

from __future__ import annotations

from enum import StrEnum


class GithubAppKind(StrEnum):
    """Dual GitHub App architecture kinds."""

    CORE = "core"
    CODE_ACCESS = "code_access"


class WebhookDeliveryStatus(StrEnum):
    """Processing status of an incoming GitHub webhook delivery."""

    RECEIVED = "received"
    PROCESSED = "processed"
    IGNORED = "ignored"
    FAILED = "failed"
