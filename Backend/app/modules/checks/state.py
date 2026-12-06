"""Pure monitor state machine transitions (covered >= 95%)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from app.modules.checks.enums import CheckErrorKind
from app.modules.monitors.enums import MonitorState


@dataclass(frozen=True, slots=True)
class StateTransition:
    """Result of applying one check execution to a monitor's state."""

    next_state: MonitorState
    consecutive_failures: int
    consecutive_successes: int
    should_recheck: bool
    incident_action: Literal["none", "open", "append_failure", "resolve"]


def apply_check_outcome(
    *,
    current_state: MonitorState,
    consecutive_failures: int,
    consecutive_successes: int,
    failure_threshold: int,
    recovery_threshold: int,
    latency_threshold_ms: int | None,
    success: bool,
    response_time_ms: int | None,
    error_kind: CheckErrorKind | None,
) -> StateTransition:
    """Compute next monitor state, counters, recheck flag, and incident action."""
    if error_kind == CheckErrorKind.INTERNAL_ERROR:
        return StateTransition(
            next_state=current_state,
            consecutive_failures=consecutive_failures,
            consecutive_successes=consecutive_successes,
            should_recheck=False,
            incident_action="none",
        )

    if success:
        next_successes = consecutive_successes + 1
        healthy_state = (
            MonitorState.DEGRADED
            if (
                latency_threshold_ms is not None
                and response_time_ms is not None
                and response_time_ms > latency_threshold_ms
            )
            else MonitorState.UP
        )

        if current_state == MonitorState.DOWN:
            if next_successes >= recovery_threshold:
                return StateTransition(
                    next_state=healthy_state,
                    consecutive_failures=0,
                    consecutive_successes=next_successes,
                    should_recheck=False,
                    incident_action="resolve",
                )
            return StateTransition(
                next_state=MonitorState.DOWN,
                consecutive_failures=0,
                consecutive_successes=next_successes,
                should_recheck=False,
                incident_action="none",
            )

        return StateTransition(
            next_state=healthy_state,
            consecutive_failures=0,
            consecutive_successes=next_successes,
            should_recheck=False,
            incident_action="none",
        )

    # Failed check
    next_failures = consecutive_failures + 1
    if next_failures < failure_threshold:
        return StateTransition(
            next_state=current_state,
            consecutive_failures=next_failures,
            consecutive_successes=0,
            should_recheck=True,
            incident_action="none",
        )

    action: Literal["open", "append_failure"] = (
        "append_failure" if current_state == MonitorState.DOWN else "open"
    )
    return StateTransition(
        next_state=MonitorState.DOWN,
        consecutive_failures=next_failures,
        consecutive_successes=0,
        should_recheck=False,
        incident_action=action,
    )
