"""Pydantic schemas for asynchronous project reports."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

from pydantic import BaseModel, model_validator

from app.modules.reports.enums import ReportFormat, ReportJobStatus, ReportType

MAX_REPORT_RANGE = timedelta(days=366)


class ReportCreateRequest(BaseModel):
    """Request body for POST /projects/{project_id}/reports."""

    type: ReportType
    format: ReportFormat = ReportFormat.CSV
    range_start: datetime
    range_end: datetime

    @model_validator(mode="after")
    def validate_range(self) -> ReportCreateRequest:
        if self.range_end <= self.range_start:
            raise ValueError("range_end must be after range_start.")
        if (self.range_end - self.range_start) > MAX_REPORT_RANGE:
            raise ValueError("Report range cannot exceed 366 days.")
        return self


class ReportRead(BaseModel):
    """Public metadata view of a generated or queued report (never returns raw bytes)."""

    id: UUID
    organization_id: UUID
    project_id: UUID
    type: ReportType
    format: ReportFormat
    range_start: datetime
    range_end: datetime
    status: ReportJobStatus
    content_type: str | None = None
    size_bytes: int | None = None
    requested_by_user_id: UUID | None = None
    expired: bool = False
    expires_at: datetime
    created_at: datetime
    completed_at: datetime | None = None


class ReportPreviewRead(BaseModel):
    """Structured dataset representation used by printable report pages."""

    report: ReportRead
    project_name: str
    headers: list[str]
    rows: list[dict[str, Any]]
    summary: dict[str, Any]
