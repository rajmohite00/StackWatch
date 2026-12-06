"""Domain error hierarchy and FastAPI exception handlers."""

from __future__ import annotations

from typing import Any

import structlog
from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel

logger = structlog.get_logger(__name__)


class ErrorDetailField(BaseModel):
    """Field-level validation error entry."""

    field: str
    message: str


class ErrorBody(BaseModel):
    """Inner error payload matching 08-API-DOCUMENTATION §4."""

    code: str
    message: str
    details: dict[str, Any] | None = None
    request_id: str | None = None


class ErrorEnvelope(BaseModel):
    """Standard API error envelope."""

    error: ErrorBody


class AppError(Exception):
    """Base application error mapped to a stable HTTP status and error code."""

    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        details: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.details = details
        self.headers = headers


class BadRequestError(AppError):
    def __init__(
        self,
        code: str = "bad_request",
        message: str = "Bad request.",
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(status.HTTP_400_BAD_REQUEST, code, message, details)


class UnauthenticatedError(AppError):
    def __init__(
        self,
        code: str = "unauthenticated",
        message: str = "Authentication required.",
    ) -> None:
        super().__init__(status.HTTP_401_UNAUTHORIZED, code, message)


class ForbiddenError(AppError):
    def __init__(
        self,
        code: str = "forbidden",
        message: str = "You do not have permission to perform this action.",
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(status.HTTP_403_FORBIDDEN, code, message, details)


class NotFoundError(AppError):
    def __init__(self, message: str = "Resource not found.") -> None:
        super().__init__(status.HTTP_404_NOT_FOUND, "not_found", message)


class ConflictError(AppError):
    def __init__(
        self,
        code: str = "conflict",
        message: str = "Resource state conflict.",
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(status.HTTP_409_CONFLICT, code, message, details)


class LimitReachedError(ConflictError):
    def __init__(self, message: str = "Organization limit reached.") -> None:
        super().__init__(code="limit_reached", message=message)


class PayloadTooLargeError(AppError):
    def __init__(self, message: str = "Request payload too large.") -> None:
        super().__init__(status.HTTP_413_CONTENT_TOO_LARGE, "payload_too_large", message)


class ValidationFailedError(AppError):
    def __init__(
        self,
        code: str = "validation_error",
        message: str = "Request validation failed.",
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(status.HTTP_422_UNPROCESSABLE_CONTENT, code, message, details)


class BlockedTargetError(ValidationFailedError):
    def __init__(self, message: str = "Target URL is blocked by security policy.") -> None:
        super().__init__(code="blocked_target", message=message)


class RateLimitedError(AppError):
    def __init__(
        self,
        retry_after: int,
        code: str = "rate_limited",
        message: str = "Too many requests. Please try again later.",
        headers: dict[str, str] | None = None,
    ) -> None:
        merged_headers = {"Retry-After": str(max(1, retry_after))}
        if headers:
            merged_headers.update(headers)
        super().__init__(
            status.HTTP_429_TOO_MANY_REQUESTS,
            code,
            message,
            details={"retry_after": max(1, retry_after)},
            headers=merged_headers,
        )


class ExternalServiceError(AppError):
    def __init__(
        self,
        message: str = "An upstream service failed or timed out.",
        status_code: int = status.HTTP_502_BAD_GATEWAY,
    ) -> None:
        super().__init__(status_code, "upstream_error", message)


class ServiceUnavailableError(AppError):
    def __init__(self, message: str = "Service temporarily unavailable.") -> None:
        super().__init__(status.HTTP_503_SERVICE_UNAVAILABLE, "service_unavailable", message)


def _get_request_id(request: Request) -> str | None:
    return getattr(request.state, "request_id", None)


def _error_response(
    request: Request,
    status_code: int,
    code: str,
    message: str,
    details: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    body = ErrorEnvelope(
        error=ErrorBody(
            code=code,
            message=message,
            details=details,
            request_id=_get_request_id(request),
        )
    )
    return JSONResponse(status_code=status_code, content=body.model_dump(), headers=headers)


def register_exception_handlers(app: FastAPI) -> None:
    """Attach global error handlers to the FastAPI application."""

    @app.exception_handler(AppError)
    def handle_app_error(request: Request, exc: AppError) -> JSONResponse:
        return _error_response(
            request=request,
            status_code=exc.status_code,
            code=exc.code,
            message=exc.message,
            details=exc.details,
            headers=exc.headers,
        )

    @app.exception_handler(RequestValidationError)
    def handle_validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        fields: list[dict[str, str]] = []
        for err in exc.errors():
            loc = [
                str(part) for part in err.get("loc", ()) if part not in ("body", "query", "path")
            ]
            field_name = ".".join(loc) if loc else "request"
            fields.append({"field": field_name, "message": str(err.get("msg", "Invalid value."))})
        return _error_response(
            request=request,
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            code="validation_error",
            message="Request validation failed.",
            details={"fields": fields},
        )

    @app.exception_handler(Exception)
    def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("api.unhandled_exception", exc_info=exc)
        return _error_response(
            request=request,
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            code="internal_error",
            message="Something went wrong.",
        )
