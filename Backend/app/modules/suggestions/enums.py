"""Code suggestion lifecycle and risk enums."""

from __future__ import annotations

from enum import StrEnum


class SuggestionStatus(StrEnum):
    """Lifecycle states for a generated code suggestion."""

    GENERATING = "generating"
    READY = "ready"
    REJECTED = "rejected"
    PR_CREATED = "pr_created"
    FAILED = "failed"
    STALE = "stale"


class RiskLevel(StrEnum):
    """Estimated change risk assigned by the suggestion model."""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
