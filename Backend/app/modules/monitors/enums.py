"""Monitor configuration and state machine enums."""

from __future__ import annotations

from enum import StrEnum


class MonitorType(StrEnum):
    """Supported synthetic monitor types."""

    HTTP = "http"
    API = "api"


class HttpMethod(StrEnum):
    """Allowed HTTP request methods for synthetic checks."""

    GET = "GET"
    HEAD = "HEAD"
    POST = "POST"
    PUT = "PUT"
    PATCH = "PATCH"
    OPTIONS = "OPTIONS"


class MonitorStatus(StrEnum):
    """Administrative scheduling status of a monitor."""

    ACTIVE = "active"
    PAUSED = "paused"


class MonitorState(StrEnum):
    """Observed health state of a monitor."""

    UP = "up"
    DOWN = "down"
    DEGRADED = "degraded"
    UNKNOWN = "unknown"
