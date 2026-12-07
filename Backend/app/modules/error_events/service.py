"""Error-event ingestion, secret/PII redaction, and serialization."""

from __future__ import annotations

import hashlib
from typing import Any

from sqlalchemy.orm import Session

from app.core.redaction import redact_mapping, redact_text, strip_url_secrets
from app.core.time import utcnow
from app.modules.error_events.models import ErrorEvent
from app.modules.error_events.schemas import (
    ErrorEventIngestRequest,
    ErrorEventRead,
    ErrorFrameInput,
)
from app.modules.projects.models import Project

_MAX_STACKTRACE_BYTES = 16_384


def _cap_utf8(text: str, max_bytes: int) -> str:
    encoded = text.encode("utf-8", errors="ignore")
    if len(encoded) <= max_bytes:
        return text
    return encoded[:max_bytes].decode("utf-8", errors="ignore") + "\n...[truncated]"


def sanitize_frames(frames: list[ErrorFrameInput]) -> list[dict[str, Any]]:
    """Redact and normalize stack frames before persistence."""
    cleaned: list[dict[str, Any]] = []
    for frame in frames[:50]:
        cleaned.append(
            {
                "filename": redact_text(frame.filename.strip())[:255],
                "function": (
                    redact_text(frame.function.strip())[:160]
                    if frame.function and frame.function.strip()
                    else None
                ),
                "lineno": frame.lineno,
                "context_line": (
                    redact_text(frame.context_line.strip())[:500]
                    if frame.context_line and frame.context_line.strip()
                    else None
                ),
            }
        )
    return cleaned


def compute_error_fingerprint(
    *,
    exception_type: str,
    message: str,
    frames: list[dict[str, Any]],
) -> str:
    """Derive a stable SHA-256 fingerprint from exception type, message, and top frame."""
    top_frame = ""
    if frames:
        last_frame = frames[-1]
        top_frame = f"{last_frame.get('filename', '')}:{last_frame.get('function', '')}"
    raw = f"{exception_type}:{message[:120]}:{top_frame}".encode()
    return hashlib.sha256(raw).hexdigest()


def to_error_event_read(event: ErrorEvent) -> ErrorEventRead:
    """Serialize ErrorEvent ORM row to ErrorEventRead."""
    return ErrorEventRead(
        id=event.id,
        organization_id=event.organization_id,
        project_id=event.project_id,
        environment=event.environment,
        release_sha=event.release_sha,
        exception_type=event.exception_type,
        message=event.message,
        stacktrace=event.stacktrace,
        frames=list(event.frames) if isinstance(event.frames, list) else [],
        tags=dict(event.tags) if isinstance(event.tags, dict) else {},
        request_path=event.request_path,
        fingerprint=event.fingerprint,
        occurred_at=event.occurred_at,
        created_at=event.created_at,
    )


def ingest_error_event(
    db: Session,
    *,
    project: Project,
    payload: ErrorEventIngestRequest,
) -> ErrorEvent:
    """Redact secrets/PII from an error event and store it for AI root-cause analysis."""
    clean_exception = redact_text(payload.exception_type)[:120]
    clean_message = redact_text(payload.message)[:1000]
    clean_stacktrace = (
        _cap_utf8(redact_text(payload.stacktrace), _MAX_STACKTRACE_BYTES)
        if payload.stacktrace
        else None
    )
    clean_frames = sanitize_frames(payload.frames)
    clean_tags = redact_mapping(payload.tags) if payload.tags else {}
    clean_path = (
        strip_url_secrets(redact_text(payload.request_path.strip()))[:500]
        if payload.request_path and payload.request_path.strip()
        else None
    )
    fingerprint = compute_error_fingerprint(
        exception_type=clean_exception,
        message=clean_message,
        frames=clean_frames,
    )

    row = ErrorEvent(
        organization_id=project.organization_id,
        project_id=project.id,
        environment=payload.environment.strip()[:40],
        release_sha=payload.release_sha.strip()[:64] if payload.release_sha else None,
        exception_type=clean_exception,
        message=clean_message,
        stacktrace=clean_stacktrace,
        frames=clean_frames,
        tags=clean_tags,
        request_path=clean_path,
        fingerprint=fingerprint,
        occurred_at=payload.occurred_at or utcnow(),
    )
    db.add(row)
    db.flush()
    return row
