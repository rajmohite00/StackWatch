"""Audit log actor type enum."""

from __future__ import annotations

from enum import StrEnum


class ActorType(StrEnum):
    """Actor classification for audit log entries."""

    USER = "user"
    SYSTEM = "system"
    GITHUB = "github"
    DEPLOY_TOKEN = "deploy_token"  # noqa: S105
