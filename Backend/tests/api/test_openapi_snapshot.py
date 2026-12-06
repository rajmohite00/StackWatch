"""Ensure OpenAPI schema snapshot stays in sync with FastAPI routes."""

from __future__ import annotations

import json
from pathlib import Path

from app.core.config import Settings
from app.main import create_app

SNAPSHOT_PATH = Path(__file__).resolve().parents[1] / "snapshots" / "openapi.json"


def test_openapi_schema_matches_snapshot() -> None:
    app = create_app(
        Settings(
            app_env="development",
            secret_key="snapshot-secret-key",
            llm_provider="fake",
        )
    )
    current = app.openapi()
    assert SNAPSHOT_PATH.exists(), "OpenAPI snapshot missing."
    expected = json.loads(SNAPSHOT_PATH.read_text(encoding="utf-8"))
    assert current == expected
