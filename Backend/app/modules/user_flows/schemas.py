"""Pydantic v2 schemas for User Flow Monitoring API."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.core.netguard import validate_url
from app.modules.user_flows.enums import (
    FlowRunStatus,
    FlowStatus,
    FlowStepStatus,
    FlowStepType,
    FlowTriggerType,
)

ALLOWED_FLOW_INTERVALS: frozenset[int] = frozenset({300, 900, 1800, 3600, 7200, 21600, 86400})
_SECRET_KEY_RE = re.compile(r"^[A-Z][A-Z0-9_]{1,47}$")

_STEPS_REQUIRING_SELECTOR: frozenset[FlowStepType] = frozenset(
    {
        FlowStepType.CLICK,
        FlowStepType.ENTER_TEXT,
        FlowStepType.SELECT_OPTION,
        FlowStepType.WAIT_FOR_ELEMENT,
        FlowStepType.VERIFY_ELEMENT_EXISTS,
    }
)
_STEPS_REQUIRING_VALUE: frozenset[FlowStepType] = frozenset(
    {
        FlowStepType.ENTER_TEXT,
        FlowStepType.SELECT_OPTION,
    }
)
_STEPS_REQUIRING_EXPECTED: frozenset[FlowStepType] = frozenset(
    {
        FlowStepType.VERIFY_TEXT,
        FlowStepType.VERIFY_URL,
    }
)


class FlowStepInput(BaseModel):
    """Input definition for a single user flow step."""

    model_config = ConfigDict(str_strip_whitespace=True)

    name: str = Field(..., min_length=1, max_length=120)
    step_type: FlowStepType
    selector: str | None = Field(default=None, max_length=512)
    value: str | None = Field(default=None, max_length=2048)
    expected_value: str | None = Field(default=None, max_length=1024)
    timeout_ms: int = Field(default=10_000, ge=1_000, le=30_000)
    config: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_step_fields(self) -> FlowStepInput:
        if self.step_type in _STEPS_REQUIRING_SELECTOR and not (self.selector or "").strip():
            raise ValueError(f"Step '{self.name}' ({self.step_type.value}) requires a selector.")
        if self.step_type in _STEPS_REQUIRING_VALUE and self.value is None:
            raise ValueError(f"Step '{self.name}' ({self.step_type.value}) requires a value.")
        if (
            self.step_type in _STEPS_REQUIRING_EXPECTED
            and not (self.expected_value or "").strip()
        ):
            raise ValueError(
                f"Step '{self.name}' ({self.step_type.value}) requires an expected_value."
            )
        return self


class FlowStepRead(BaseModel):
    """Serialized flow step."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    step_order: int
    name: str
    step_type: FlowStepType
    selector: str | None
    value: str | None
    expected_value: str | None
    timeout_ms: int
    config: dict[str, Any]


def _validate_base_url(value: str) -> str:
    validated = validate_url(value, allow_private=True)
    return validated.url


def _validate_secrets_map(secrets: dict[str, str] | None) -> dict[str, str] | None:
    if secrets is None:
        return None
    if len(secrets) > 20:
        raise ValueError("A maximum of 20 secret variables are allowed per flow.")
    cleaned: dict[str, str] = {}
    for raw_key, raw_val in secrets.items():
        key = raw_key.strip().upper()
        if not _SECRET_KEY_RE.match(key):
            raise ValueError(
                f"Invalid secret key '{raw_key}'. Use uppercase letters, digits, and underscores."
            )
        if not isinstance(raw_val, str) or len(raw_val) > 512:
            raise ValueError(f"Secret value for '{key}' must be a string <= 512 characters.")
        cleaned[key] = raw_val
    return cleaned


class UserFlowCreate(BaseModel):
    """Request payload for creating a new user flow."""

    model_config = ConfigDict(str_strip_whitespace=True)

    name: str = Field(..., min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=500)
    base_url: str = Field(..., min_length=8, max_length=2048)
    start_path: str = Field(default="/", min_length=1, max_length=1024)
    is_test_environment_confirmed: bool = True
    schedule_enabled: bool = True
    interval_seconds: int = 1800
    timeout_ms: int = Field(default=60_000, ge=5_000, le=120_000)
    block_heavy_assets: bool = True
    # Write-only encrypted test credentials. Values are never returned.
    secrets: dict[str, str] | None = None
    steps: list[FlowStepInput] = Field(..., min_length=1, max_length=25)

    @field_validator("base_url")
    @classmethod
    def check_base_url(cls, value: str) -> str:
        return _validate_base_url(value)

    @field_validator("start_path")
    @classmethod
    def check_start_path(cls, value: str) -> str:
        if not value.startswith("/"):
            return f"/{value}"
        return value

    @field_validator("interval_seconds")
    @classmethod
    def check_interval(cls, value: int) -> int:
        if value not in ALLOWED_FLOW_INTERVALS:
            allowed = ", ".join(str(x) for x in sorted(ALLOWED_FLOW_INTERVALS))
            raise ValueError(f"interval_seconds must be one of: {allowed}")
        return value

    @field_validator("secrets")
    @classmethod
    def check_secrets(cls, value: dict[str, str] | None) -> dict[str, str] | None:
        return _validate_secrets_map(value)


class UserFlowUpdate(BaseModel):
    """Request payload for updating an existing user flow."""

    model_config = ConfigDict(str_strip_whitespace=True)

    name: str | None = Field(default=None, min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=500)
    base_url: str | None = Field(default=None, min_length=8, max_length=2048)
    start_path: str | None = Field(default=None, min_length=1, max_length=1024)
    is_test_environment_confirmed: bool | None = None
    status: FlowStatus | None = None
    schedule_enabled: bool | None = None
    interval_seconds: int | None = None
    timeout_ms: int | None = Field(default=None, ge=5_000, le=120_000)
    block_heavy_assets: bool | None = None
    # Merge/update secret values; omit keys to keep existing values.
    secrets: dict[str, str] | None = None
    remove_secret_keys: list[str] | None = None
    steps: list[FlowStepInput] | None = Field(default=None, min_length=1, max_length=25)

    @field_validator("base_url")
    @classmethod
    def check_base_url(cls, value: str | None) -> str | None:
        return _validate_base_url(value) if value is not None else None

    @field_validator("start_path")
    @classmethod
    def check_start_path(cls, value: str | None) -> str | None:
        if value is not None and not value.startswith("/"):
            return f"/{value}"
        return value

    @field_validator("interval_seconds")
    @classmethod
    def check_interval(cls, value: int | None) -> int | None:
        if value is not None and value not in ALLOWED_FLOW_INTERVALS:
            allowed = ", ".join(str(x) for x in sorted(ALLOWED_FLOW_INTERVALS))
            raise ValueError(f"interval_seconds must be one of: {allowed}")
        return value

    @field_validator("secrets")
    @classmethod
    def check_secrets(cls, value: dict[str, str] | None) -> dict[str, str] | None:
        return _validate_secrets_map(value)


class UserFlowSummaryRead(BaseModel):
    """Lightweight flow row for list views (never includes secret values)."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    project_id: UUID
    name: str
    description: str | None
    base_url: str
    start_path: str
    secret_keys: list[str]
    is_test_environment_confirmed: bool
    status: FlowStatus
    schedule_enabled: bool
    interval_seconds: int
    timeout_ms: int
    block_heavy_assets: bool
    last_status: FlowRunStatus | None
    last_duration_ms: int | None
    last_error_summary: str | None
    last_failed_step_name: str | None
    last_run_at: datetime | None
    next_run_at: datetime | None
    consecutive_failures: int
    step_count: int = 0
    created_at: datetime
    updated_at: datetime


class UserFlowDetailRead(UserFlowSummaryRead):
    """Full flow definition including ordered steps (never includes secret values)."""

    steps: list[FlowStepRead] = Field(default_factory=list)


class UserFlowDashboardStats(BaseModel):
    """Aggregate KPI counts for the User Flow Monitoring dashboard header."""

    total_flows: int
    active_flows: int
    passing_flows: int
    failing_flows: int
    never_run_flows: int


class UserFlowListResponse(BaseModel):
    """List response pairing dashboard KPIs with flow items."""

    stats: UserFlowDashboardStats
    items: list[UserFlowSummaryRead]


class FlowStepResultRead(BaseModel):
    """Per-step live status and timing result."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    step_order: int
    step_name: str
    step_type: FlowStepType
    status: FlowStepStatus
    duration_ms: int | None
    error_message: str | None
    page_url: str | None
    started_at: datetime | None
    finished_at: datetime | None


class FlowExecutionRead(BaseModel):
    """Execution record with live step-by-step progress."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    project_id: UUID
    flow_id: UUID
    flow_name: str | None = None
    trigger: FlowTriggerType
    status: FlowRunStatus
    runner_mode: str
    total_steps: int
    completed_steps: int
    current_step_order: int | None
    current_step_name: str | None
    failed_step_order: int | None
    failed_step_name: str | None
    error_message: str | None
    diagnostics: dict[str, Any]
    ai_analysis: dict[str, Any] | None
    duration_ms: int | None
    started_at: datetime | None
    finished_at: datetime | None
    created_at: datetime
    steps: list[FlowStepResultRead] = Field(default_factory=list)


class RunnerStepProgressPayload(BaseModel):
    """Callback payload sent by an external runner (e.g. GitHub Actions)."""

    step_order: int | None = None
    step_status: FlowStepStatus | None = None
    step_duration_ms: int | None = None
    step_error: str | None = None
    page_url: str | None = None
    run_status: FlowRunStatus | None = None
    run_error: str | None = None
    run_duration_ms: int | None = None
    diagnostics: dict[str, Any] | None = None
