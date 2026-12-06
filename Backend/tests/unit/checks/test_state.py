"""Table-driven unit tests for monitor state machine transitions."""

from __future__ import annotations

import pytest

from app.modules.checks.enums import CheckErrorKind
from app.modules.checks.state import apply_check_outcome
from app.modules.monitors.enums import MonitorState


@pytest.mark.parametrize(
    (
        "current_state",
        "failures",
        "successes",
        "failure_threshold",
        "recovery_threshold",
        "latency_threshold",
        "success",
        "response_ms",
        "error_kind",
        "expected_state",
        "expected_failures",
        "expected_successes",
        "expected_recheck",
        "expected_action",
    ),
    [
        # Internal errors never alter state or counters
        (
            MonitorState.UP,
            0,
            3,
            2,
            2,
            None,
            False,
            None,
            CheckErrorKind.INTERNAL_ERROR,
            MonitorState.UP,
            0,
            3,
            False,
            "none",
        ),
        # Healthy fast check
        (
            MonitorState.UNKNOWN,
            0,
            0,
            2,
            2,
            500,
            True,
            120,
            None,
            MonitorState.UP,
            0,
            1,
            False,
            "none",
        ),
        # Healthy slow check -> degraded
        (
            MonitorState.UP,
            0,
            2,
            2,
            2,
            500,
            True,
            750,
            None,
            MonitorState.DEGRADED,
            0,
            3,
            False,
            "none",
        ),
        # First failure below threshold -> stays UP and requests confirmation recheck
        (
            MonitorState.UP,
            0,
            5,
            2,
            2,
            None,
            False,
            100,
            CheckErrorKind.HTTP_STATUS,
            MonitorState.UP,
            1,
            0,
            True,
            "none",
        ),
        # Failure reaches threshold -> transitions to DOWN and opens incident
        (
            MonitorState.UP,
            1,
            0,
            2,
            2,
            None,
            False,
            100,
            CheckErrorKind.TIMEOUT,
            MonitorState.DOWN,
            2,
            0,
            False,
            "open",
        ),
        # Subsequent failure while already DOWN -> appends failure
        (
            MonitorState.DOWN,
            2,
            0,
            2,
            2,
            None,
            False,
            100,
            CheckErrorKind.TIMEOUT,
            MonitorState.DOWN,
            3,
            0,
            False,
            "append_failure",
        ),
        # First success while DOWN below recovery threshold -> stays DOWN
        (
            MonitorState.DOWN,
            2,
            0,
            2,
            2,
            None,
            True,
            150,
            None,
            MonitorState.DOWN,
            0,
            1,
            False,
            "none",
        ),
        # Recovery threshold met -> transitions to UP and resolves incident
        (
            MonitorState.DOWN,
            0,
            1,
            2,
            2,
            None,
            True,
            150,
            None,
            MonitorState.UP,
            0,
            2,
            False,
            "resolve",
        ),
    ],
)
def test_apply_check_outcome_table(
    current_state: MonitorState,
    failures: int,
    successes: int,
    failure_threshold: int,
    recovery_threshold: int,
    latency_threshold: int | None,
    success: bool,
    response_ms: int | None,
    error_kind: CheckErrorKind | None,
    expected_state: MonitorState,
    expected_failures: int,
    expected_successes: int,
    expected_recheck: bool,
    expected_action: str,
) -> None:
    res = apply_check_outcome(
        current_state=current_state,
        consecutive_failures=failures,
        consecutive_successes=successes,
        failure_threshold=failure_threshold,
        recovery_threshold=recovery_threshold,
        latency_threshold_ms=latency_threshold,
        success=success,
        response_time_ms=response_ms,
        error_kind=error_kind,
    )
    assert res.next_state == expected_state
    assert res.consecutive_failures == expected_failures
    assert res.consecutive_successes == expected_successes
    assert res.should_recheck is expected_recheck
    assert res.incident_action == expected_action
