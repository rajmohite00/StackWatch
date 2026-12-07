"""Table-driven boundary unit tests for comparison rules (R1-R4) and window logic."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from app.modules.comparisons.enums import ComparisonPhase, ComparisonVerdict
from app.modules.comparisons.rules import (
    WindowStats,
    aggregate_deployment_verdict,
    compute_comparison_windows,
    evaluate_rules,
)


def _stats(
    *,
    samples: int = 100,
    failed: int = 0,
    p50_ms: int | None = 120,
    p95_ms: int | None = 250,
    status_codes: dict[str, int] | None = None,
) -> WindowStats:
    ok = max(0, samples - failed)
    uptime = round((ok / samples) * 100.0, 2) if samples > 0 else None
    error_rate = failed / samples if samples > 0 else 0.0
    return WindowStats(
        samples=samples,
        failed_count=failed,
        uptime_pct=uptime,
        error_rate=error_rate,
        avg_ms=p50_ms,
        p50_ms=p50_ms,
        p95_ms=p95_ms,
        p99_ms=p95_ms,
        status_codes=status_codes or {"200": ok},
    )


def test_window_computation_and_truncation() -> None:
    t = datetime(2026, 12, 6, 14, 0, tzinfo=UTC)

    # Normal early window: T-24h -> T and T -> T+15m
    b_start, b_end, a_start, a_end, truncated = compute_comparison_windows(
        finished_at=t, phase=ComparisonPhase.EARLY
    )
    assert b_start == t - timedelta(hours=24)
    assert b_end == t
    assert a_start == t
    assert a_end == t + timedelta(minutes=15)
    assert truncated is False

    # Short prior deployment (< 1h) with >= 20 samples trims before_start
    b_start, _, _, a_end, truncated = compute_comparison_windows(
        finished_at=t,
        phase=ComparisonPhase.FINAL,
        prev_finished_at=t - timedelta(minutes=40),
        prev_window_samples_if_short=25,
        next_finished_at=t + timedelta(minutes=30),
    )
    assert b_start == t - timedelta(minutes=40)
    assert a_end == t + timedelta(minutes=30)
    assert truncated is True

    # Short prior deployment with < 20 samples keeps full 24h baseline
    b_start2, _, _, _, _ = compute_comparison_windows(
        finished_at=t,
        phase=ComparisonPhase.FINAL,
        prev_finished_at=t - timedelta(minutes=40),
        prev_window_samples_if_short=15,
    )
    assert b_start2 == t - timedelta(hours=24)


@pytest.mark.parametrize(
    ("phase", "before", "after", "expected_verdict", "expected_rule"),
    [
        # Insufficient data boundaries
        (
            ComparisonPhase.EARLY,
            _stats(samples=19),
            _stats(samples=15),
            ComparisonVerdict.INSUFFICIENT_DATA,
            "insufficient_data",
        ),
        (
            ComparisonPhase.EARLY,
            _stats(samples=20),
            _stats(samples=9),
            ComparisonVerdict.INSUFFICIENT_DATA,
            "insufficient_data",
        ),
        (
            ComparisonPhase.FINAL,
            _stats(samples=20),
            _stats(samples=19),
            ComparisonVerdict.INSUFFICIENT_DATA,
            "insufficient_data",
        ),
        # R1_error_rate: delta >= 0.02 and failed >= 3 (both early and final)
        (
            ComparisonPhase.EARLY,
            _stats(samples=100, failed=1),
            _stats(samples=100, failed=3),
            ComparisonVerdict.REGRESSED,
            "R1_error_rate",
        ),
        # Only 2 failed checks (< 3) even with >= 2% delta does NOT fire R1
        (
            ComparisonPhase.FINAL,
            _stats(samples=100, failed=0),
            _stats(samples=50, failed=2),
            ComparisonVerdict.UNCHANGED,
            None,
        ),
        # R2_p95_latency: final only, >= 1.30x AND >= +100ms
        (
            ComparisonPhase.FINAL,
            _stats(p95_ms=300),
            _stats(p95_ms=400),
            ComparisonVerdict.REGRESSED,
            "R2_p95_latency",
        ),
        # Latency jump >= 1.30x on fast endpoint (20ms -> 30ms, diff < 100ms) does NOT regress
        (
            ComparisonPhase.FINAL,
            _stats(p50_ms=10, p95_ms=20),
            _stats(p50_ms=15, p95_ms=30),
            ComparisonVerdict.UNCHANGED,
            None,
        ),
        # Latency check ignored in early phase
        (
            ComparisonPhase.EARLY,
            _stats(p95_ms=200),
            _stats(p95_ms=600),
            ComparisonVerdict.UNCHANGED,
            None,
        ),
        # R3_p50_latency: final only, >= 1.25x AND >= +50ms
        (
            ComparisonPhase.FINAL,
            _stats(p50_ms=200, p95_ms=300),
            _stats(p50_ms=250, p95_ms=320),
            ComparisonVerdict.REGRESSED,
            "R3_p50_latency",
        ),
        # R4_new_status_codes: 5xx >= 5% after and < 1% before (early & final)
        (
            ComparisonPhase.EARLY,
            _stats(samples=200, failed=0, status_codes={"200": 200}),
            _stats(samples=40, failed=2, status_codes={"200": 38, "502": 2}),
            ComparisonVerdict.REGRESSED,
            "R4_new_status_codes",
        ),
        # 5xx was already >= 1% before -> does not fire R4
        (
            ComparisonPhase.FINAL,
            _stats(samples=100, failed=2, status_codes={"200": 98, "502": 2}),
            _stats(samples=100, failed=2, status_codes={"200": 95, "502": 5}),
            ComparisonVerdict.UNCHANGED,
            None,
        ),
        # Improved p95 (<= 0.80x before)
        (
            ComparisonPhase.FINAL,
            _stats(p95_ms=500),
            _stats(p95_ms=400),
            ComparisonVerdict.IMPROVED,
            "improved_p95",
        ),
        # Improved error rate (dropped >= 2 percentage points)
        (
            ComparisonPhase.FINAL,
            _stats(samples=100, failed=5),
            _stats(samples=100, failed=1),
            ComparisonVerdict.IMPROVED,
            "improved_error_rate",
        ),
    ],
)
def test_rule_boundaries(
    phase: ComparisonPhase,
    before: WindowStats,
    after: WindowStats,
    expected_verdict: ComparisonVerdict,
    expected_rule: str | None,
) -> None:
    verdict, reasons = evaluate_rules(phase=phase, before=before, after=after)
    assert verdict == expected_verdict
    if expected_rule is not None:
        assert any(r["rule"] == expected_rule for r in reasons)


def test_aggregate_deployment_verdict_priority() -> None:
    assert aggregate_deployment_verdict([]) == ComparisonVerdict.INSUFFICIENT_DATA
    assert (
        aggregate_deployment_verdict([ComparisonVerdict.IMPROVED, ComparisonVerdict.UNCHANGED])
        == ComparisonVerdict.UNCHANGED
    )
    assert (
        aggregate_deployment_verdict([ComparisonVerdict.IMPROVED, ComparisonVerdict.REGRESSED])
        == ComparisonVerdict.REGRESSED
    )
    assert (
        aggregate_deployment_verdict(
            [ComparisonVerdict.INSUFFICIENT_DATA, ComparisonVerdict.IMPROVED]
        )
        == ComparisonVerdict.IMPROVED
    )


def test_ac_14_1_before_p95_200_to_after_p95_400_with_60_samples_regresses() -> None:
    verdict, reasons = evaluate_rules(
        phase=ComparisonPhase.FINAL,
        before=_stats(samples=60, failed=0, p50_ms=100, p95_ms=200),
        after=_stats(samples=60, failed=0, p50_ms=110, p95_ms=400),
    )
    assert verdict == ComparisonVerdict.REGRESSED
    assert any(r["rule"] == "R2_p95_latency" for r in reasons)
