"""Pydantic schemas for monitors."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, model_validator

from app.modules.monitors.enums import HttpMethod, MonitorState, MonitorStatus, MonitorType

ALLOWED_INTERVALS = frozenset({60, 300, 900, 1800, 3600})
DEFAULT_CHECK_REGION = "us-east"
ALLOWED_CHECK_REGIONS = ("us-east", "us-west", "eu-west", "ap-south", "ap-northeast")
_ALLOWED_REGIONS_SET = frozenset(ALLOWED_CHECK_REGIONS)


def normalize_check_regions(regions: list[str]) -> list[str]:
    """Validate and deduplicate 1..5 probe worker regions."""
    if not regions or len(regions) > 5:
        raise ValueError("Select between 1 and 5 check worker regions.")
    cleaned: list[str] = []
    seen: set[str] = set()
    for raw in regions:
        val = raw.strip().lower()
        if val not in _ALLOWED_REGIONS_SET:
            raise ValueError(
                f"Unsupported region '{raw}'. Allowed: {', '.join(ALLOWED_CHECK_REGIONS)}."
            )
        if val not in seen:
            seen.add(val)
            cleaned.append(val)
    return cleaned


def _validate_status_codes_expr(expr: str) -> None:
    parts = [p.strip() for p in expr.split(",") if p.strip()]
    if not parts or len(parts) > 20:
        raise ValueError("Expected status codes must contain 1 to 20 comma-separated parts.")
    for part in parts:
        if "-" in part:
            bounds = part.split("-", 1)
            if len(bounds) != 2 or not bounds[0].isdigit() or not bounds[1].isdigit():
                raise ValueError(f"Invalid status range '{part}'.")
            start, end = int(bounds[0]), int(bounds[1])
            if not (100 <= start <= end <= 599):
                raise ValueError(f"Status range '{part}' must be within 100-599.")
        else:
            if not part.isdigit() or not (100 <= int(part) <= 599):
                raise ValueError(f"Invalid status code '{part}'.")


def _validate_jsonpath_syntax(path: str) -> None:
    if not path.startswith("$") or "*" in path or "?" in path:
        raise ValueError("JSONPath must start with '$' and not use wildcards or filters.")


class MonitorHeaderInput(BaseModel):
    """Custom HTTP header submitted on create/update (value null preserves existing on PATCH)."""

    name: str = Field(min_length=1, max_length=100)
    value: str | None = Field(default=None, max_length=2000)


class MonitorHeaderMasked(BaseModel):
    """Masked header representation returned by API responses."""

    name: str
    value: str = "••••••"


class MonitorAssertion(BaseModel):
    """Validated API monitor assertion rule."""

    type: Literal[
        "body_contains",
        "body_not_contains",
        "json_path_exists",
        "json_path_equals",
        "header_equals",
        "response_time_below",
    ]
    path: str | None = Field(default=None, max_length=200)
    name: str | None = Field(default=None, max_length=100)
    value: str | int | float | bool | None = None

    @model_validator(mode="after")
    def validate_fields(self) -> MonitorAssertion:
        if self.type in ("body_contains", "body_not_contains"):
            if not isinstance(self.value, str) or not self.value or len(self.value) > 200:
                raise ValueError("Body assertion requires a non-empty string value <= 200 chars.")
        elif self.type in ("json_path_exists", "json_path_equals"):
            if not self.path:
                raise ValueError("JSONPath assertion requires 'path'.")
            _validate_jsonpath_syntax(self.path)
        elif self.type == "header_equals":
            if not self.name or not isinstance(self.value, str):
                raise ValueError("header_equals requires 'name' and string 'value'.")
        elif self.type == "response_time_below" and (
            not isinstance(self.value, int) or isinstance(self.value, bool) or self.value <= 0
        ):
            raise ValueError("response_time_below requires a positive integer ms value.")
        return self


class MonitorCreate(BaseModel):
    """Payload to create or test a synthetic monitor."""

    name: str = Field(min_length=1, max_length=80)
    type: MonitorType = MonitorType.HTTP
    url: str = Field(min_length=8, max_length=2048)
    method: HttpMethod = HttpMethod.GET
    headers: list[MonitorHeaderInput] = Field(default_factory=list, max_length=20)
    body: str | None = Field(default=None, max_length=10240)
    expected_status_codes: str | None = Field(default=None, max_length=100)
    assertions: list[MonitorAssertion] = Field(default_factory=list, max_length=10)
    interval_seconds: int = Field(default=60)
    timeout_ms: int = Field(default=10000, ge=1000, le=30000)
    failure_threshold: int = Field(default=2, ge=1, le=5)
    recovery_threshold: int = Field(default=2, ge=1, le=5)
    latency_threshold_ms: int | None = Field(default=None, ge=1, le=60000)
    follow_redirects: bool = True
    ssl_check_enabled: bool = True
    regions: list[str] = Field(
        default_factory=lambda: [DEFAULT_CHECK_REGION], min_length=1, max_length=5
    )

    @model_validator(mode="after")
    def validate_monitor_rules(self) -> MonitorCreate:
        self.regions = normalize_check_regions(self.regions)
        if self.interval_seconds not in ALLOWED_INTERVALS:
            raise ValueError("interval_seconds must be one of 60, 300, 900, 1800, 3600.")
        if self.type == MonitorType.HTTP and self.method not in (HttpMethod.GET, HttpMethod.HEAD):
            raise ValueError("HTTP monitors only support GET and HEAD methods.")
        if self.type == MonitorType.HTTP and self.assertions:
            raise ValueError("Assertions are only supported on API monitors.")
        if self.expected_status_codes is None:
            self.expected_status_codes = "200-399" if self.type == MonitorType.HTTP else "200-299"
        else:
            _validate_status_codes_expr(self.expected_status_codes)
        return self


class MonitorUpdate(BaseModel):
    """Partial payload to update an existing monitor."""

    name: str | None = Field(default=None, min_length=1, max_length=80)
    type: MonitorType | None = None
    url: str | None = Field(default=None, min_length=8, max_length=2048)
    method: HttpMethod | None = None
    headers: list[MonitorHeaderInput] | None = Field(default=None, max_length=20)
    body: str | None = Field(default=None, max_length=10240)
    expected_status_codes: str | None = Field(default=None, max_length=100)
    assertions: list[MonitorAssertion] | None = Field(default=None, max_length=10)
    interval_seconds: int | None = None
    timeout_ms: int | None = Field(default=None, ge=1000, le=30000)
    failure_threshold: int | None = Field(default=None, ge=1, le=5)
    recovery_threshold: int | None = Field(default=None, ge=1, le=5)
    latency_threshold_ms: int | None = Field(default=None, ge=1, le=60000)
    follow_redirects: bool | None = None
    ssl_check_enabled: bool | None = None
    regions: list[str] | None = Field(default=None, min_length=1, max_length=5)

    @model_validator(mode="after")
    def validate_partial(self) -> MonitorUpdate:
        if self.regions is not None:
            self.regions = normalize_check_regions(self.regions)
        if self.interval_seconds is not None and self.interval_seconds not in ALLOWED_INTERVALS:
            raise ValueError("interval_seconds must be one of 60, 300, 900, 1800, 3600.")
        if self.expected_status_codes is not None:
            _validate_status_codes_expr(self.expected_status_codes)
        return self


class MonitorRead(BaseModel):
    """Monitor details returned by the API (headers masked, body omitted)."""

    id: UUID
    project_id: UUID
    name: str
    type: MonitorType
    url: str
    method: HttpMethod
    headers: list[MonitorHeaderMasked]
    expected_status_codes: str
    assertions: list[MonitorAssertion]
    interval_seconds: int
    timeout_ms: int
    failure_threshold: int
    recovery_threshold: int
    latency_threshold_ms: int | None
    follow_redirects: bool
    ssl_check_enabled: bool
    regions: list[str] = Field(default_factory=lambda: [DEFAULT_CHECK_REGION])
    status: MonitorStatus
    current_state: MonitorState
    last_checked_at: datetime | None
    next_check_at: datetime
    created_at: datetime


class MonitorDiscoverRequest(BaseModel):
    """Payload to scan a website URL for discoverable subpages."""

    url: str = Field(min_length=8, max_length=2048)
    max_pages: int = Field(default=25, ge=1, le=50)


class DiscoveredMonitorCandidate(BaseModel):
    """Single candidate page returned by website route discovery."""

    name: str
    url: str
    path: str
    source: str
    already_monitored: bool


class MonitorDiscoverRead(BaseModel):
    """Response from scanning a website for monitorable pages."""

    base_url: str
    source_summary: str
    candidates: list[DiscoveredMonitorCandidate]


class MonitorBulkCreateItem(BaseModel):
    """Name and URL for one monitor in a bulk creation batch."""

    name: str = Field(min_length=1, max_length=80)
    url: str = Field(min_length=8, max_length=2048)


class MonitorBulkCreateRequest(BaseModel):
    """Batch request to create multiple monitors sharing check defaults."""

    items: list[MonitorBulkCreateItem] = Field(min_length=1, max_length=50)
    type: MonitorType = MonitorType.HTTP
    method: HttpMethod = HttpMethod.GET
    expected_status_codes: str | None = Field(default=None, max_length=100)
    interval_seconds: int = Field(default=60)
    timeout_ms: int = Field(default=10000, ge=1000, le=30000)
    failure_threshold: int = Field(default=2, ge=1, le=5)
    recovery_threshold: int = Field(default=2, ge=1, le=5)
    latency_threshold_ms: int | None = Field(default=None, ge=1, le=60000)
    follow_redirects: bool = True
    ssl_check_enabled: bool = True
    regions: list[str] = Field(
        default_factory=lambda: [DEFAULT_CHECK_REGION], min_length=1, max_length=5
    )
    skip_duplicates: bool = True

    @model_validator(mode="after")
    def validate_bulk_rules(self) -> MonitorBulkCreateRequest:
        self.regions = normalize_check_regions(self.regions)
        if self.interval_seconds not in ALLOWED_INTERVALS:
            raise ValueError("interval_seconds must be one of 60, 300, 900, 1800, 3600.")
        if self.type == MonitorType.HTTP and self.method not in (HttpMethod.GET, HttpMethod.HEAD):
            raise ValueError("HTTP monitors only support GET and HEAD methods.")
        if self.expected_status_codes is None:
            self.expected_status_codes = "200-399" if self.type == MonitorType.HTTP else "200-299"
        else:
            _validate_status_codes_expr(self.expected_status_codes)
        return self


class MonitorBulkCreateRead(BaseModel):
    """Result summary after bulk monitor creation."""

    created: list[MonitorRead]
    skipped_urls: list[str]
