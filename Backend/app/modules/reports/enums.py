"""Report type, export format, and job status enums."""

from __future__ import annotations

from enum import StrEnum


class ReportType(StrEnum):
    """Dataset covered by a generated report."""

    UPTIME = "uptime"
    INCIDENTS = "incidents"
    DEPLOYMENTS = "deployments"


class ReportFormat(StrEnum):
    """Downloadable file format for a generated report."""

    CSV = "csv"
    JSON = "json"
    PDF = "pdf"


class ReportJobStatus(StrEnum):
    """Async execution status mapped to PostgreSQL job_status enum."""

    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
