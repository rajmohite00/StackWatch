"""HTTP middleware: request ID/logging context, security headers, and CSRF checks."""

from __future__ import annotations

import secrets
import time
from collections.abc import Awaitable, Callable
from urllib.parse import urlsplit

import structlog
from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse

from app.core.config import get_settings
from app.core.security import constant_time_compare

logger = structlog.get_logger(__name__)

UNSAFE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})

CSRF_EXEMPT_PREFIXES = (
    "/api/v1/webhooks/",
    "/api/v1/ingest/",
    "/api/v1/billing/stripe/",
    "/api/v1/flows/runner/",
)

CSRF_EXEMPT_EXACT = frozenset(
    {
        "/api/v1/auth/login",
        "/api/v1/auth/2fa/verify",
        "/api/v1/auth/signup",
        "/api/v1/auth/forgot-password",
        "/api/v1/auth/reset-password",
        "/api/v1/auth/verify-email",
        "/api/v1/notification-recipients/confirm",
    }
)


_LOOPBACK_HOSTS = frozenset({"localhost", "127.0.0.1", "[::1]", "::1"})


def _origin_matches(
    header_value: str | None,
    expected_origin: str,
    *,
    allow_loopback_alias: bool = False,
) -> bool:
    if not header_value:
        return False
    parsed = urlsplit(header_value)
    expected = urlsplit(expected_origin)
    if parsed.scheme.lower() != expected.scheme.lower():
        return False
    if parsed.netloc.lower() == expected.netloc.lower():
        return True
    if not allow_loopback_alias:
        return False
    p_host = (parsed.hostname or "").lower()
    e_host = (expected.hostname or "").lower()
    p_port = parsed.port or (443 if parsed.scheme.lower() == "https" else 80)
    e_port = expected.port or (443 if expected.scheme.lower() == "https" else 80)
    return p_port == e_port and p_host in _LOOPBACK_HOSTS and e_host in _LOOPBACK_HOSTS


class RequestContextMiddleware(BaseHTTPMiddleware):
    """Attach X-Request-ID and bind structured logging context per request."""

    async def dispatch(
        self, request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        request_id = request.headers.get("X-Request-ID") or f"req_{secrets.token_hex(8)}"
        request.state.request_id = request_id

        structlog.contextvars.clear_contextvars()
        structlog.contextvars.bind_contextvars(
            request_id=request_id,
            method=request.method,
            path=request.url.path,
        )

        started = time.perf_counter()
        try:
            response = await call_next(request)
        finally:
            duration_ms = round((time.perf_counter() - started) * 1000, 2)
            logger.info("api.request_finished", duration_ms=duration_ms)
            structlog.contextvars.clear_contextvars()

        response.headers["X-Request-ID"] = request_id
        return response


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Add baseline security response headers."""

    async def dispatch(
        self, request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault(
            "Permissions-Policy", "camera=(), microphone=(), geolocation=()"
        )
        return response


class CSRFMiddleware(BaseHTTPMiddleware):
    """Enforce Origin/Referer and double-submit CSRF cookie for unsafe browser requests."""

    async def dispatch(
        self, request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        if request.method not in UNSAFE_METHODS:
            return await call_next(request)

        path = request.url.path
        if any(path.startswith(prefix) for prefix in CSRF_EXEMPT_PREFIXES):
            return await call_next(request)

        settings = get_settings()
        if path.startswith("/api/v1/test-support/") and settings.app_env == "test":
            return await call_next(request)

        # Origin/Referer check for cookie-backed endpoints (skip if absent in non-browser tests)
        allow_loopback = settings.app_env == "development"
        origin = request.headers.get("Origin")
        referer = request.headers.get("Referer")
        if origin is not None:
            if not _origin_matches(
                origin, settings.public_app_url, allow_loopback_alias=allow_loopback
            ):
                return self._csrf_error(request, "Origin mismatch.")
        elif referer is not None and not _origin_matches(
            referer, settings.public_app_url, allow_loopback_alias=allow_loopback
        ):
            return self._csrf_error(request, "Referer mismatch.")

        if path in CSRF_EXEMPT_EXACT:
            return await call_next(request)

        # Require double-submit CSRF only when a session cookie is present; unauthenticated
        # requests without a session cookie are handled by auth dependencies (401).
        if "sw_session" in request.cookies:
            cookie_token = request.cookies.get("sw_csrf", "")
            header_token = request.headers.get("X-CSRF-Token", "")
            if (
                not cookie_token
                or not header_token
                or not constant_time_compare(cookie_token, header_token)
            ):
                return self._csrf_error(request, "CSRF token missing or invalid.")

        return await call_next(request)

    @staticmethod
    def _csrf_error(request: Request, message: str) -> JSONResponse:
        request_id = getattr(request.state, "request_id", None)
        return JSONResponse(
            status_code=403,
            content={
                "error": {
                    "code": "csrf_failed",
                    "message": message,
                    "details": None,
                    "request_id": request_id,
                }
            },
        )
