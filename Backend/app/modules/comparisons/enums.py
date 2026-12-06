"""Enums for deployment comparison phases and health verdicts."""

from __future__ import annotations

from enum import StrEnum


class ComparisonPhase(StrEnum):
    """Scheduled evaluation checkpoints after a deployment finishes."""

    EARLY = "early"
    FINAL = "final"


class ComparisonVerdict(StrEnum):
    """Evaluated health outcome for a monitor following a deployment."""

    IMPROVED = "improved"
    UNCHANGED = "unchanged"
    REGRESSED = "regressed"
    INSUFFICIENT_DATA = "insufficient_data"
