"""Unit tests for incident transition rules and timeline failure-event throttling."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from app.core.errors import ConflictError
from app.modules.incidents.enums import IncidentStatus
from app.modules.incidents.service import (
    should_append_failure_event,
    validate_incident_transition,
)


def test_incident_valid_transitions() -> None:
    validate_incident_transition(IncidentStatus.OPEN, IncidentStatus.ACKNOWLEDGED)
    validate_incident_transition(IncidentStatus.OPEN, IncidentStatus.RESOLVED)
    validate_incident_transition(IncidentStatus.ACKNOWLEDGED, IncidentStatus.RESOLVED)


def test_incident_invalid_transitions_raise_conflict() -> None:
    invalid_pairs = [
        (IncidentStatus.OPEN, IncidentStatus.OPEN),
        (IncidentStatus.ACKNOWLEDGED, IncidentStatus.OPEN),
        (IncidentStatus.ACKNOWLEDGED, IncidentStatus.ACKNOWLEDGED),
        (IncidentStatus.RESOLVED, IncidentStatus.OPEN),
        (IncidentStatus.RESOLVED, IncidentStatus.ACKNOWLEDGED),
        (IncidentStatus.RESOLVED, IncidentStatus.RESOLVED),
    ]
    for current, target in invalid_pairs:
        with pytest.raises(ConflictError):
            validate_incident_transition(current, target)


def test_failure_event_throttled_to_five_minutes() -> None:
    base = datetime(2026, 6, 1, 12, 0, tzinfo=UTC)
    assert should_append_failure_event(last_event_at=None, now=base) is True
    assert (
        should_append_failure_event(last_event_at=base, now=base + timedelta(seconds=60)) is False
    )
    assert (
        should_append_failure_event(last_event_at=base, now=base + timedelta(seconds=299)) is False
    )
    assert (
        should_append_failure_event(last_event_at=base, now=base + timedelta(seconds=300)) is True
    )
