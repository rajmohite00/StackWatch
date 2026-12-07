"""Pure before/after comparison windows, threshold rules (R1-R4), and verdict aggregation."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from app.modules.comparisons.enums import ComparisonPhase, ComparisonVerdict
from app.modules.projects.schemas import RegressionThresholdsRead

EARLY_AFTER_MINUTES = 15
FINAL_AFTER_MINUTES = 60
EARLY_EVAL_DELAY_MINUTES = 16
FINAL_EVAL_DELAY_MINUTES = 61
MAX_EVAL_AGE_HOURS = 48
BEFORE_WINDOW_HOURS = 24
SHORT_PREV_DEPLOYMENT_HOURS = 1

MIN_BEFORE_SAMPLES = 20
MIN_AFTER_SAMPLES_EARLY = 10
MIN_AFTER_SAMPLES_FINAL = 20

R1_ERROR_RATE_DELTA = 0.02
R1_MIN_FAILED_CHECKS = 3
R2_P95_RATIO = 1.30
R2_P95_MIN_DIFF_MS = 100
R3_P50_RATIO = 1.25
R3_P50_MIN_DIFF_MS = 50
R4_AFTER_MIN_SHARE = 0.05
R4_BEFORE_MAX_SHARE = 0.01

IMPROVED_P95_RATIO = 0.80
IMPROVED_ERROR_RATE_DELTA = 0.02

_FLOAT_EPS = 1e-9

_VERDICT_PRIORITY: dict[ComparisonVerdict, int] = {
    ComparisonVerdict.REGRESSED: 4,
    ComparisonVerdict.UNCHANGED: 3,
    ComparisonVerdict.IMPROVED: 2,
    ComparisonVerdict.INSUFFICIENT_DATA: 1,
}


@dataclass(frozen=True, slots=True)
class WindowStats:
    """Aggregated check statistics for a single comparison time window."""

    samples: int
    failed_count: int
    uptime_pct: float | None
    error_rate: float
    avg_ms: int | None
    p50_ms: int | None
    p95_ms: int | None
    p99_ms: int | None
    status_codes: dict[str, int] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Serialize window statistics for JSONB storage and API responses."""
        return {
            "samples": self.samples,
            "failed_count": self.failed_count,
            "uptime_pct": self.uptime_pct,
            "error_rate": round(self.error_rate, 4),
            "avg_ms": self.avg_ms,
            "p50_ms": self.p50_ms,
            "p95_ms": self.p95_ms,
            "p99_ms": self.p99_ms,
            "status_codes": dict(self.status_codes),
        }


def compute_comparison_windows(
    *,
    finished_at: datetime,
    phase: ComparisonPhase,
    prev_finished_at: datetime | None = None,
    prev_window_samples_if_short: int | None = None,
    next_finished_at: datetime | None = None,
    min_before_samples: int = MIN_BEFORE_SAMPLES,
) -> tuple[datetime, datetime, datetime, datetime, bool]:
    """Compute (before_start, before_end, after_start, after_end, truncated)."""
    after_minutes = EARLY_AFTER_MINUTES if phase == ComparisonPhase.EARLY else FINAL_AFTER_MINUTES
    default_after_end = finished_at + timedelta(minutes=after_minutes)

    truncated = False
    after_end = default_after_end
    if next_finished_at is not None and finished_at < next_finished_at < default_after_end:
        after_end = next_finished_at
        truncated = True

    before_end = finished_at
    before_start = finished_at - timedelta(hours=BEFORE_WINDOW_HOURS)
    if (
        prev_finished_at is not None
        and prev_finished_at < finished_at
        and (finished_at - prev_finished_at) < timedelta(hours=SHORT_PREV_DEPLOYMENT_HOURS)
        and prev_window_samples_if_short is not None
        and prev_window_samples_if_short >= min_before_samples
    ):
        before_start = prev_finished_at

    return before_start, before_end, finished_at, after_end, truncated


def evaluate_rules(
    *,
    phase: ComparisonPhase,
    before: WindowStats,
    after: WindowStats,
    truncated: bool = False,
    thresholds: RegressionThresholdsRead | None = None,
) -> tuple[ComparisonVerdict, list[dict[str, str]]]:
    """Evaluate regression and improvement rules in deterministic order."""
    cfg = thresholds or RegressionThresholdsRead()
    reasons: list[dict[str, str]] = []
    if truncated:
        reasons.append(
            {
                "rule": "truncated",
                "message": "After window ended early because a newer deployment finished.",
            }
        )

    min_after = (
        cfg.min_after_samples_early
        if phase == ComparisonPhase.EARLY
        else cfg.min_after_samples_final
    )
    if before.samples < cfg.min_before_samples or after.samples < min_after:
        reasons.append(
            {
                "rule": "insufficient_data",
                "message": (
                    f"Need at least {cfg.min_before_samples} before samples and {min_after} after "
                    f"samples (got {before.samples} before, {after.samples} after)."
                ),
            }
        )
        return ComparisonVerdict.INSUFFICIENT_DATA, reasons

    fired_regression = False

    # R1: Error rate regression (early & final)
    error_delta = after.error_rate - before.error_rate
    if (
        error_delta + _FLOAT_EPS
    ) >= cfg.error_rate_delta and after.failed_count >= cfg.error_rate_min_failed_checks:
        fired_regression = True
        reasons.append(
            {
                "rule": "R1_error_rate",
                "message": (
                    f"Error rate rose from {before.error_rate * 100:.2f}% to "
                    f"{after.error_rate * 100:.2f}% ({after.failed_count} failed checks)."
                ),
            }
        )

    # R2: p95 latency regression (final only)
    if (
        phase == ComparisonPhase.FINAL
        and before.p95_ms is not None
        and after.p95_ms is not None
        and before.p95_ms > 0
        and after.p95_ms >= (cfg.p95_ratio * before.p95_ms - _FLOAT_EPS)
        and (after.p95_ms - before.p95_ms) >= cfg.p95_min_diff_ms
    ):
        fired_regression = True
        reasons.append(
            {
                "rule": "R2_p95_latency",
                "message": f"p95 latency rose from {before.p95_ms} ms to {after.p95_ms} ms.",
            }
        )

    # R3: p50 latency regression (final only)
    if (
        phase == ComparisonPhase.FINAL
        and before.p50_ms is not None
        and after.p50_ms is not None
        and before.p50_ms > 0
        and after.p50_ms >= (cfg.p50_ratio * before.p50_ms - _FLOAT_EPS)
        and (after.p50_ms - before.p50_ms) >= cfg.p50_min_diff_ms
    ):
        fired_regression = True
        reasons.append(
            {
                "rule": "R3_p50_latency",
                "message": f"p50 latency rose from {before.p50_ms} ms to {after.p50_ms} ms.",
            }
        )

    # R4: New 5xx status codes (early & final)
    for code, after_count in sorted(after.status_codes.items()):
        if not code.isdigit():
            continue
        code_int = int(code)
        if code_int < 500 or code_int > 599:
            continue
        after_share = after_count / after.samples
        before_share = before.status_codes.get(code, 0) / before.samples
        if (after_share + _FLOAT_EPS) >= cfg.new_5xx_after_min_share and before_share < (
            R4_BEFORE_MAX_SHARE - _FLOAT_EPS
        ):
            fired_regression = True
            reasons.append(
                {
                    "rule": "R4_new_status_codes",
                    "message": (
                        f"HTTP {code} appeared in {after_share * 100:.1f}% of after checks "
                        f"(vs {before_share * 100:.1f}% before)."
                    ),
                }
            )

    if fired_regression:
        return ComparisonVerdict.REGRESSED, reasons

    # Check for measurable improvement
    p95_improved = (
        before.p95_ms is not None
        and after.p95_ms is not None
        and before.p95_ms > 0
        and after.p95_ms <= (IMPROVED_P95_RATIO * before.p95_ms + _FLOAT_EPS)
    )
    error_improved = (
        before.error_rate - after.error_rate + _FLOAT_EPS
    ) >= IMPROVED_ERROR_RATE_DELTA
    if p95_improved or error_improved:
        if p95_improved:
            reasons.append(
                {
                    "rule": "improved_p95",
                    "message": (
                        f"p95 latency improved from {before.p95_ms} ms to {after.p95_ms} ms."
                    ),
                }
            )
        if error_improved:
            reasons.append(
                {
                    "rule": "improved_error_rate",
                    "message": (
                        f"Error rate dropped from {before.error_rate * 100:.2f}% "
                        f"to {after.error_rate * 100:.2f}%."
                    ),
                }
            )
        return ComparisonVerdict.IMPROVED, reasons

    return ComparisonVerdict.UNCHANGED, reasons


def aggregate_deployment_verdict(verdicts: list[ComparisonVerdict]) -> ComparisonVerdict:
    """Return worst final verdict across monitors for a deployment."""
    if not verdicts:
        return ComparisonVerdict.INSUFFICIENT_DATA
    return max(verdicts, key=lambda v: _VERDICT_PRIORITY.get(v, 0))
