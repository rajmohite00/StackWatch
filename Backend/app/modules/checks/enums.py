"""Check execution error kinds."""

from __future__ import annotations

from enum import StrEnum


class CheckErrorKind(StrEnum):
    """Normalized check failure classifications."""

    TIMEOUT = "timeout"
    DNS_FAILURE = "dns_failure"
    CONNECTION_REFUSED = "connection_refused"
    CONNECTION_ERROR = "connection_error"
    TLS_ERROR = "tls_error"
    HTTP_STATUS = "http_status"
    ASSERTION_FAILED = "assertion_failed"
    BLOCKED_TARGET = "blocked_target"
    TOO_MANY_REDIRECTS = "too_many_redirects"
    RESPONSE_TOO_LARGE = "response_too_large"
    INTERNAL_ERROR = "internal_error"
