"""Incident type, severity, status, and resolution enums."""

from __future__ import annotations

from enum import StrEnum


class IncidentType(StrEnum):
    """Kinds of tracked incidents."""

    MONITOR_DOWN = "monitor_down"
    PERFORMANCE_REGRESSION = "performance_regression"
    SSL_EXPIRING = "ssl_expiring"
    SSL_INVALID = "ssl_invalid"
    DEPLOYMENT_FAILED = "deployment_failed"


class IncidentSeverity(StrEnum):
    """Incident severity levels."""

    CRITICAL = "critical"
    MAJOR = "major"
    MINOR = "minor"


class IncidentStatus(StrEnum):
    """Incident lifecycle states."""

    OPEN = "open"
    ACKNOWLEDGED = "acknowledged"
    RESOLVED = "resolved"


class IncidentResolution(StrEnum):
    """How an incident was resolved."""

    AUTO = "auto"
    MANUAL = "manual"
