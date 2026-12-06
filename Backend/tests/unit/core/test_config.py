"""Tests for production configuration safety checks."""

from __future__ import annotations

import pytest

from app.core.config import Settings
from app.main import create_app


def _valid_prod_kwargs() -> dict[str, object]:
    return {
        "app_env": "production",
        "secret_key": "x" * 64,
        "encryption_keys": "dGVzdC1lbmNyeXB0aW9uLWtleS0zMi1ieXRlcy1sb25nPQ==",
        "check_allow_private_targets": False,
        "session_cookie_secure": True,
        "llm_provider": "openai_compatible",
        "llm_api_key": "sk-prod-key-placeholder",
        "feature_github": False,
    }


def test_production_config_accepts_secure_settings() -> None:
    cfg = Settings(**_valid_prod_kwargs())  # type: ignore[arg-type]
    assert cfg.app_env == "production"


@pytest.mark.parametrize(
    "override",
    [
        {"secret_key": "short"},
        {"secret_key": "change-me-to-64-random-chars-minimum-for-production"},
        {"encryption_keys": ""},
        {"check_allow_private_targets": True},
        {"session_cookie_secure": False},
        {"llm_provider": "fake"},
        {"feature_github": True, "github_app_id": ""},
    ],
)
def test_production_config_rejects_insecure_defaults(override: dict[str, object]) -> None:
    kwargs = _valid_prod_kwargs()
    kwargs.update(override)
    with pytest.raises(ValueError, match="Invalid production configuration"):
        Settings(**kwargs)  # type: ignore[arg-type]


def test_test_support_routes_absent_in_production() -> None:
    cfg = Settings(**_valid_prod_kwargs())  # type: ignore[arg-type]
    app = create_app(cfg)
    assert "/api/v1/test-support/ping" not in app.openapi()["paths"]
    assert app.docs_url is None
