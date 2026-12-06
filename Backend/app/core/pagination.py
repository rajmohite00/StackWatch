"""Cursor pagination helpers and standard response envelopes."""

from __future__ import annotations

import base64
import binascii
import json
from typing import Any

from pydantic import BaseModel

from app.core.errors import BadRequestError


class SingleResponse[T](BaseModel):
    """Standard single-resource API envelope."""

    data: T


class Page[T](BaseModel):
    """Standard cursor-paginated list response."""

    data: list[T]
    next_cursor: str | None = None


def encode_cursor(payload: dict[str, Any]) -> str:
    """Encode a cursor dictionary into an opaque URL-safe base64 string."""
    raw = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def decode_cursor(cursor: str) -> dict[str, Any]:
    """Decode an opaque cursor string back into a dictionary."""
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        raw = base64.urlsafe_b64decode(padded.encode("ascii"))
        parsed = json.loads(raw.decode("utf-8"))
    except (ValueError, binascii.Error, json.JSONDecodeError) as exc:
        raise BadRequestError(code="bad_request", message="Invalid pagination cursor.") from exc
    if not isinstance(parsed, dict):
        raise BadRequestError(code="bad_request", message="Invalid pagination cursor.")
    return parsed
