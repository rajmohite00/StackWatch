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


class PullRequestStatus(StrEnum):
    """Lifecycle states for an approval-based PullRequestProposal."""

    CREATING = "creating"
    OPEN = "open"
    MERGED = "merged"
    CLOSED = "closed"
    FAILED = "failed"


class PrChecksStatus(StrEnum):
    """Aggregated GitHub CI check status on a PR head SHA."""

    NONE = "none"
    PENDING = "pending"
    SUCCESS = "success"
    FAILURE = "failure"


class VerificationStatus(StrEnum):
    """Post-merge live monitoring verification status."""

    NOT_STARTED = "not_started"
    PENDING = "pending"
    VERIFIED = "verified"
    NOT_VERIFIED = "not_verified"
    INCONCLUSIVE = "inconclusive"
