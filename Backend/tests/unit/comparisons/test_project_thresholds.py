"""Unit tests for per-project regression thresholds resolution and rule overrides."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.modules.comparisons.enums import ComparisonPhase, ComparisonVerdict
from app.modules.comparisons.rules import (
    R2_P95_MIN_DIFF_MS,
    R2_P95_RATIO,
    WindowStats,
    evaluate_rules,
)
from app.modules.projects.schemas import (
    RegressionThresholdsRead,
    RegressionThresholdsUpdate,
    resolve_regression_thresholds,
)


def test_resolve_regression_thresholds_defaults_and_bounds() -> None:
    defaults = resolve_regression_thresholds(None)
    assert defaults.is_custom is False
    assert defaults.p95_ratio == R2_P95_RATIO
    assert defaults.p95_min_diff_ms == R2_P95_MIN_DIFF_MS

    empty = resolve_regression_thresholds({})
    assert empty.is_custom is False

    custom = resolve_regression_thresholds({"p95_ratio": 1.15, "p95_min_diff_ms": 30})
    assert custom.is_custom is True
    assert custom.p95_ratio == 1.15
    assert custom.p95_min_diff_ms == 30
    assert custom.p50_ratio == 1.25

    with pytest.raises(ValidationError):
        RegressionThresholdsUpdate(p95_ratio=1.0)
    with pytest.raises(ValidationError):
        RegressionThresholdsUpdate(error_rate_delta=0.9)
    with pytest.raises(ValidationError):
        RegressionThresholdsUpdate(min_before_samples=2)


def test_evaluate_rules_respects_custom_project_thresholds() -> None:
    before = WindowStats(
        samples=25,
        failed_count=0,
        uptime_pct=100.0,
        error_rate=0.0,
        avg_ms=150,
        p50_ms=100,
        p95_ms=200,
        p99_ms=220,
        status_codes={"200": 25},
    )
    after = WindowStats(
        samples=25,
        failed_count=0,
        uptime_pct=100.0,
        error_rate=0.0,
        avg_ms=170,
        p50_ms=110,
        p95_ms=240,
        p99_ms=260,
        status_codes={"200": 25},
    )

    # Under platform defaults (1.30x / 100ms), 200 -> 240ms is UNCHANGED.
    verdict_default, _ = evaluate_rules(
        phase=ComparisonPhase.FINAL,
        before=before,
        after=after,
    )
    assert verdict_default == ComparisonVerdict.UNCHANGED

    # Under strict project thresholds (1.15x / 30ms), 200 -> 240ms triggers R2_p95_latency.
    strict = RegressionThresholdsRead(p95_ratio=1.15, p95_min_diff_ms=30, is_custom=True)
    verdict_strict, reasons = evaluate_rules(
        phase=ComparisonPhase.FINAL,
        before=before,
        after=after,
        thresholds=strict,
    )
    assert verdict_strict == ComparisonVerdict.REGRESSED
    assert any(r["rule"] == "R2_p95_latency" for r in reasons)

    # Custom sample minimums also apply cleanly.
    small_before = WindowStats(
        samples=10,
        failed_count=0,
        uptime_pct=100.0,
        error_rate=0.0,
        avg_ms=150,
        p50_ms=100,
        p95_ms=200,
        p99_ms=210,
        status_codes={"200": 10},
    )
    small_after = WindowStats(
        samples=6,
        failed_count=3,
        uptime_pct=50.0,
        error_rate=0.5,
        avg_ms=150,
        p50_ms=100,
        p95_ms=200,
        p99_ms=210,
        status_codes={"200": 3, "500": 3},
    )
    low_sample_cfg = RegressionThresholdsRead(
        min_before_samples=10,
        min_after_samples_early=5,
        is_custom=True,
    )
    verdict_early, _ = evaluate_rules(
        phase=ComparisonPhase.EARLY,
        before=small_before,
        after=small_after,
        thresholds=low_sample_cfg,
    )
    assert verdict_early == ComparisonVerdict.REGRESSED
