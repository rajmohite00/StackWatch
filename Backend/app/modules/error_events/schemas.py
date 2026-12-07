"""Pydantic schemas for application error-event ingestion and reads."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field, field_validator


class ErrorFrameInput(BaseModel):
    """Single stack-trace frame attached to an error event."""

    filename: str = Field(min_length=1, max_length=255)
    function: str | None = Field(default=None, max_length=160)
    lineno: int | None = Field(default=None, ge=1, le=1_000_000)
    context_line: str | None = Field(default=None, max_length=500)


class ErrorEventIngestRequest(BaseModel):
    """Deploy-token authenticated error-event payload ingested from customer apps."""

    exception_type: str = Field(min_length=1, max_length=120)
    message: str = Field(min_length=1, max_length=2000)
    stacktrace: str | None = Field(default=None, max_length=32_000)
    frames: list[ErrorFrameInput] = Field(default_factory=list, max_length=50)
    environment: str = Field(default="production", min_length=1, max_length=40)
    release_sha: str | None = Field(default=None, max_length=64)
    request_path: str | None = Field(default=None, max_length=500)
    tags: dict[str, Any] = Field(default_factory=dict)
    occurred_at: datetime | None = None

    @field_validator("exception_type", "message", "environment")
    @classmethod
    def strip_required_text(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Field cannot be blank.")
        return cleaned

    @field_validator("tags")
    @classmethod
    def limit_tags_size(cls, v: dict[str, Any]) -> dict[str, Any]:
        if len(v) > 30:
            raise ValueError("At most 30 tags are permitted per error event.")
        return v


class ErrorEventRead(BaseModel):
    """Sanitized representation of a persisted application error event."""

    id: UUID
    organization_id: UUID
    project_id: UUID
    environment: str
    release_sha: str | None
    exception_type: str
    message: str
    stacktrace: str | None
    frames: list[dict[str, Any]]
    tags: dict[str, Any]
    request_path: str | None
    fingerprint: str
    occurred_at: datetime
    created_at: datetime
