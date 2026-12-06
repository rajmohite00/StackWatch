"""Pydantic schemas for deployment comparisons and monitor baselines."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field

from app.modules.comparisons.enums import ComparisonPhase, ComparisonVerdict


class ComparisonMonitorRef(BaseModel):
    """Minimal monitor reference inside a comparison row."""

    id: UUID
    name: str


class ComparisonWindowRange(BaseModel):
    """ISO timestamp bounds of a before or after comparison window."""

    start: datetime
    end: datetime


class ComparisonStatsRead(BaseModel):
    """Serialized check metrics for a comparison window."""

    samples: int
    failed_count: int = 0
    uptime_pct: float | None = None
    error_rate: float = 0.0
    avg_ms: int | None = None
    p50_ms: int | None = None
    p95_ms: int | None = None
    p99_ms: int | None = None
    status_codes: dict[str, int] = Field(default_factory=dict)


class ComparisonReasonRead(BaseModel):
    """Rule firing or truncation explanation attached to a comparison."""

    rule: str
    message: str


class DeploymentComparisonRead(BaseModel):
    """Comparison row returned by GET /deployments/{id}/comparisons."""

    id: UUID
    deployment_id: UUID
    monitor: ComparisonMonitorRef
    phase: ComparisonPhase
    before_window: ComparisonWindowRange
    after_window: ComparisonWindowRange
    before: ComparisonStatsRead
    after: ComparisonStatsRead
    verdict: ComparisonVerdict
    reasons: list[ComparisonReasonRead] = Field(default_factory=list)
    evaluated_at: datetime


class MonitorBaselineRead(BaseModel):
    """7-day rolling baseline metrics for a monitor."""

    monitor_id: UUID
    samples: int
    error_rate: float | None = None
    p50_ms: int | None = None
    p95_ms: int | None = None
    learning: bool = False
    computed_at: datetime
