"""AI analysis, trigger, confidence, and feedback enums."""

from __future__ import annotations

from enum import StrEnum


class JobStatus(StrEnum):
    """Execution lifecycle status for async AI analysis jobs."""

    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


class AnalysisTrigger(StrEnum):
    """How an incident analysis was initiated."""

    AUTO = "auto"
    MANUAL = "manual"


class FeedbackRating(StrEnum):
    """User helpfulness rating on an AI analysis."""

    HELPFUL = "helpful"
    NOT_HELPFUL = "not_helpful"


class Confidence(StrEnum):
    """Calibrated confidence level for AI hypotheses."""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
