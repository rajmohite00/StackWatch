"""Pydantic schemas for check results, metrics, and test check responses."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field

from app.modules.checks.enums import CheckErrorKind


class CheckTimingsRead(BaseModel):
    """Timing phase breakdown in milliseconds."""

    dns_ms: int | None = None
    connect_ms: int | None = None
    tls_ms: int | None = None
    ttfb_ms: int | None = None


class CheckResultRead(BaseModel):
    """Single check execution result."""

    id: int
    checked_at: datetime
    region: str = "us-east"
    attempt: int
    in_maintenance: bool = False
    success: bool
    status_code: int | None = None
    response_time_ms: int | None = None
    timings: CheckTimingsRead
    response_size_bytes: int | None = None
    error_kind: CheckErrorKind | None = None
    error_message: str | None = None
    assertion_failures: list[dict[str, Any]] | None = None
    response_snippet: str | None = None


class MetricPointRead(BaseModel):
    """Aggregated time-series bucket for response time and uptime charts."""

    t: datetime
    avg_ms: int | None = None
    p50_ms: int | None = None
    p95_ms: int | None = None
    success_count: int
    total_count: int


class DeploymentMarkerRead(BaseModel):
    """Deployment marker overlay for response-time charts."""

    id: UUID
    commit_sha: str | None = None
    commit_message: str | None = None
    commit_author: str | None = None
    finished_at: datetime


class MonitorMetricsRead(BaseModel):
    """Time-series response metrics and uptime percentage for a monitor."""

    bucket_seconds: int
    points: list[MetricPointRead]
    uptime_pct: float | None = None
    deployments: list[DeploymentMarkerRead] = Field(default_factory=list)


class MonitorRegionSummaryRead(BaseModel):
    """Per-region health and 24-hour latency summary for a monitor."""

    region: str
    latest_checked_at: datetime | None = None
    latest_success: bool | None = None
    latest_status_code: int | None = None
    latest_response_time_ms: int | None = None
    uptime_24h: float | None = None
    avg_response_ms_24h: int | None = None
    total_checks_24h: int = 0


class SslCheckRead(BaseModel):
    """Latest TLS certificate inspection result for an HTTPS monitor."""

    id: UUID
    monitor_id: UUID
    hostname: str
    checked_at: datetime
    is_valid: bool
    validation_error: str | None = None
    issuer: str | None = None
    subject: str | None = None
    san: list[str] | None = None
    serial_number: str | None = None
    not_before: datetime | None = None
    not_after: datetime | None = None
    days_remaining: int | None = None
