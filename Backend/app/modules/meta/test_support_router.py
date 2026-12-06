"""E2E test-support router mounted ONLY when APP_ENV=test."""

from __future__ import annotations

from fastapi import APIRouter

router = APIRouter(prefix="/test-support", tags=["test-support"])


@router.get("/ping")
def test_support_ping() -> dict[str, str]:
    """Sanity endpoint verifying test-support routes are mounted only in test mode."""
    return {"status": "ok"}
