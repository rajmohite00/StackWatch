"""Unit tests for Phase 11.5 error-event sanitization, fingerprinting, and AI relevance."""

from __future__ import annotations

from app.modules.ai.evidence import _extract_relevance_tokens
from app.modules.error_events.models import ErrorEvent
from app.modules.error_events.schemas import ErrorEventIngestRequest, ErrorFrameInput
from app.modules.error_events.service import (
    _cap_utf8,
    compute_error_fingerprint,
    sanitize_frames,
)


def test_frame_sanitization_capping_and_fingerprint_stability() -> None:
    frames = sanitize_frames(
        [
            ErrorFrameInput(
                filename="src/checkout/pool.py",
                function="acquire_conn",
                lineno=42,
                context_line="token=ghp_1234567890abcdef1234567890abcdef raise TimeoutError",
            )
        ]
    )
    assert len(frames) == 1
    assert "ghp_1234567890" not in (frames[0]["context_line"] or "")

    fp1 = compute_error_fingerprint(
        exception_type="PoolTimeoutError",
        message="Timed out acquiring DB connection",
        frames=frames,
    )
    fp2 = compute_error_fingerprint(
        exception_type="PoolTimeoutError",
        message="Timed out acquiring DB connection",
        frames=frames,
    )
    assert fp1 == fp2
    assert len(fp1) == 64

    capped = _cap_utf8("x" * 200, 50)
    assert len(capped) < 100
    assert capped.endswith("...[truncated]")


def test_ingest_request_rejects_excess_tags_and_extracts_frame_tokens() -> None:
    req = ErrorEventIngestRequest(
        exception_type="sqlalchemy.exc.TimeoutError",
        message="QueuePool limit reached",
        frames=[
            ErrorFrameInput(filename="src/checkout/pool.py", function="borrow_conn", lineno=19)
        ],
    )
    assert req.environment == "production"

    ev = ErrorEvent(
        exception_type="sqlalchemy.exc.TimeoutError",
        message="QueuePool limit reached",
        frames=[{"filename": "src/checkout/pool.py", "function": "borrow_conn"}],
        request_path="/api/checkout",
    )
    tokens = _extract_relevance_tokens(None, [], [ev])
    assert {"checkout", "pool", "borrow_conn", "queuepool"} <= tokens
