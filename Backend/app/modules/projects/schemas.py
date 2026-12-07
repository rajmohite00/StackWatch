"""Pydantic schemas for projects, deploy tokens, summary, and organization overview."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field, field_validator, model_validator

from app.modules.organizations.constants import ORG_SLUG_RE
from app.modules.projects.enums import DeploymentSourceMode

_PUBLIC_STATUS_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,62}[a-z0-9]$")


class RegressionThresholdsRead(BaseModel):
    """Resolved deployment regression thresholds (platform defaults or project overrides)."""

    error_rate_delta: float = Field(default=0.02, ge=0.001, le=0.50)
    error_rate_min_failed_checks: int = Field(default=3, ge=1, le=100)
    p95_ratio: float = Field(default=1.30, ge=1.05, le=5.0)
    p95_min_diff_ms: int = Field(default=100, ge=10, le=10000)
    p50_ratio: float = Field(default=1.25, ge=1.05, le=5.0)
    p50_min_diff_ms: int = Field(default=50, ge=10, le=10000)
    new_5xx_after_min_share: float = Field(default=0.05, ge=0.005, le=0.50)
    min_before_samples: int = Field(default=20, ge=5, le=500)
    min_after_samples_early: int = Field(default=10, ge=3, le=200)
    min_after_samples_final: int = Field(default=20, ge=5, le=500)
    is_custom: bool = False


class RegressionThresholdsUpdate(BaseModel):
    """Partial per-project overrides for deployment regression detection."""

    error_rate_delta: float | None = Field(default=None, ge=0.001, le=0.50)
    error_rate_min_failed_checks: int | None = Field(default=None, ge=1, le=100)
    p95_ratio: float | None = Field(default=None, ge=1.05, le=5.0)
    p95_min_diff_ms: int | None = Field(default=None, ge=10, le=10000)
    p50_ratio: float | None = Field(default=None, ge=1.05, le=5.0)
    p50_min_diff_ms: int | None = Field(default=None, ge=10, le=10000)
    new_5xx_after_min_share: float | None = Field(default=None, ge=0.005, le=0.50)
    min_before_samples: int | None = Field(default=None, ge=5, le=500)
    min_after_samples_early: int | None = Field(default=None, ge=3, le=200)
    min_after_samples_final: int | None = Field(default=None, ge=5, le=500)


_THRESHOLD_KEYS = frozenset(RegressionThresholdsUpdate.model_fields.keys())


def resolve_regression_thresholds(raw: dict[str, Any] | None) -> RegressionThresholdsRead:
    """Resolve stored JSONB overrides into full threshold config with platform defaults."""
    if not raw:
        return RegressionThresholdsRead(is_custom=False)
    filtered = {k: v for k, v in raw.items() if k in _THRESHOLD_KEYS and v is not None}
    if not filtered:
        return RegressionThresholdsRead(is_custom=False)
    return RegressionThresholdsRead(**filtered, is_custom=True)


class ProjectCreate(BaseModel):
    """Payload to create a project."""

    name: str = Field(min_length=1, max_length=80)
    slug: str | None = Field(default=None, min_length=3, max_length=48)
    description: str | None = Field(default=None, max_length=500)
    production_url: str | None = Field(default=None, max_length=2048)
    environment: str = Field(default="production", min_length=1, max_length=40)

    @field_validator("slug")
    @classmethod
    def validate_slug(cls, v: str | None) -> str | None:
        if v is None:
            return None
        normalized = v.strip().lower()
        if not ORG_SLUG_RE.match(normalized):
            raise ValueError(
                "Slug must be 3-48 lowercase alphanumeric characters or hyphens, "
                "starting and ending with a letter or digit."
            )
        return normalized


class ProjectUpdate(BaseModel):
    """Payload to update a project."""

    name: str | None = Field(default=None, min_length=1, max_length=80)
    description: str | None = Field(default=None, max_length=500)
    production_url: str | None = Field(default=None, max_length=2048)
    environment: str | None = Field(default=None, min_length=1, max_length=40)
    deployment_source: DeploymentSourceMode | None = None
    deployment_branch: str | None = Field(default=None, max_length=255)
    deployment_workflow_name: str | None = Field(default=None, max_length=255)
    ai_enabled: bool | None = None
    public_status_enabled: bool | None = None
    public_status_slug: str | None = Field(default=None, max_length=64)
    public_status_title: str | None = Field(default=None, max_length=120)
    public_status_description: str | None = Field(default=None, max_length=500)
    regression_thresholds: RegressionThresholdsUpdate | None = None

    @field_validator("public_status_slug")
    @classmethod
    def validate_public_status_slug(cls, v: str | None) -> str | None:
        if v is None:
            return None
        normalized = v.strip().lower()
        if not normalized:
            return None
        if not _PUBLIC_STATUS_SLUG_RE.match(normalized):
            raise ValueError(
                "Public status slug must be 3-64 lowercase alphanumeric characters or hyphens, "
                "starting and ending with a letter or digit."
            )
        return normalized


class ProjectRead(BaseModel):
    """Public project representation."""

    id: UUID
    organization_id: UUID
    name: str
    slug: str
    description: str | None
    production_url: str | None
    environment: str
    repository: dict[str, Any] | None = None
    deployment_source: DeploymentSourceMode = DeploymentSourceMode.API_ONLY
    deployment_branch: str | None = None
    deployment_workflow_name: str | None = None
    ai_enabled: bool
    public_status_enabled: bool = False
    public_status_slug: str | None = None
    public_status_title: str | None = None
    public_status_description: str | None = None
    regression_thresholds: RegressionThresholdsRead = Field(
        default_factory=RegressionThresholdsRead
    )
    code_access: dict[str, Any] | None = None
    created_at: datetime


class PublicMonitorStatusRead(BaseModel):
    """Sanitized monitor status exposed on a public status page (no target URL/headers)."""

    id: UUID
    name: str
    type: str
    current_state: str


class PublicIncidentRead(BaseModel):
    """Sanitized incident entry exposed on a public status page."""

    id: UUID
    title: str
    severity: str
    status: str
    opened_at: datetime
    resolved_at: datetime | None = None


class PublicProjectStatusRead(BaseModel):
    """Public read-only status summary for a project."""

    slug: str
    title: str
    description: str | None = None
    environment: str
    status: str = "unknown"
    uptime: ProjectUptimeRead
    uptime_days: list[UptimeDayRead]
    monitors: list[PublicMonitorStatusRead]
    recent_incidents: list[PublicIncidentRead]
    generated_at: datetime


class ProjectUptimeRead(BaseModel):
    """Project uptime percentages over standard windows."""

    h24: float | None = None
    d7: float | None = None
    d30: float | None = None


class UptimeDayRead(BaseModel):
    """Single day entry in the 90-day uptime bar."""

    date: str
    uptime_pct: float | None = None
    incident_count: int = 0


class ProjectSummaryRead(BaseModel):
    """Aggregated project status summary."""

    status: str = "unknown"
    uptime: ProjectUptimeRead
    uptime_days: list[UptimeDayRead]
    monitors: list[dict[str, Any]]
    latest_deployment: dict[str, Any] | None = None
    open_incident_count: int = 0


class ProjectStatusSummaryRead(BaseModel):
    """Project row inside the organization overview."""

    id: UUID
    name: str
    slug: str
    environment: str
    status: str = "unknown"
    uptime_30d: float | None = None
    p95_24h_ms: int | None = None
    sparkline: list[int] = Field(default_factory=list)
    last_deployment: dict[str, Any] | None = None


class OverviewKpisRead(BaseModel):
    """Top-level organization overview KPIs."""

    projects_total: int
    projects_operational: int
    open_incidents: int
    avg_response_ms_24h: int | None = None
    ssl_expiring_count: int = 0


class OrganizationOverviewRead(BaseModel):
    """Organization overview payload."""

    projects: list[ProjectStatusSummaryRead]
    open_incidents: list[dict[str, Any]]
    recent_deployments: list[dict[str, Any]]
    ssl_expiring: list[dict[str, Any]]
    kpis: OverviewKpisRead


class DeployTokenCreate(BaseModel):
    """Payload to create a project deploy token."""

    name: str = Field(min_length=1, max_length=80)


class DeployTokenRead(BaseModel):
    """Deploy token metadata (secret never returned after creation)."""

    id: UUID
    name: str
    token_prefix: str
    created_at: datetime
    last_used_at: datetime | None = None
    revoked_at: datetime | None = None


class DeployTokenCreatedRead(BaseModel):
    """One-time response containing the plaintext deploy token."""

    id: UUID
    name: str
    token: str


class MaintenanceWindowCreate(BaseModel):
    """Payload to schedule a project or monitor-scoped maintenance window."""

    title: str = Field(min_length=1, max_length=120)
    reason: str | None = Field(default=None, max_length=500)
    monitor_ids: list[UUID] | None = Field(default=None, max_length=50)
    starts_at: datetime
    ends_at: datetime

    @field_validator("title")
    @classmethod
    def clean_title(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Maintenance title cannot be blank.")
        return cleaned

    @model_validator(mode="after")
    def validate_window(self) -> MaintenanceWindowCreate:
        if self.ends_at <= self.starts_at:
            raise ValueError("ends_at must be strictly after starts_at.")
        return self


class MaintenanceWindowRead(BaseModel):
    """Public representation of a scheduled maintenance window."""

    id: UUID
    organization_id: UUID
    project_id: UUID
    title: str
    reason: str | None
    monitor_ids: list[UUID] | None
    starts_at: datetime
    ends_at: datetime
    active: bool
    created_by_user_id: UUID | None
    created_at: datetime
