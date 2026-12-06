"""Unit tests for Redis sliding-window rate limiting."""

from __future__ import annotations

import pytest
from redis.exceptions import ConnectionError as RedisConnectionError

from app.core.errors import RateLimitedError, ServiceUnavailableError
from app.core.ratelimit import check_rate_limit
from tests.conftest import FakeRedis


def test_rate_limit_allows_within_quota_then_raises() -> None:
    redis = FakeRedis()
    for _ in range(3):
        limit, _remaining = check_rate_limit(
            redis,  # type: ignore[arg-type]
            key="login:1.2.3.4",
            limit=3,
            window_seconds=60,
        )
        assert limit == 3

    with pytest.raises(RateLimitedError) as exc_info:
        check_rate_limit(
            redis,  # type: ignore[arg-type]
            key="login:1.2.3.4",
            limit=3,
            window_seconds=60,
        )
    assert exc_info.value.headers is not None
    assert exc_info.value.headers["Retry-After"] == "60"


def test_rate_limit_fail_closed_vs_fail_open() -> None:
    class BrokenRedis:
        def pipeline(self, transaction: bool = True) -> object:  # noqa: ARG002
            raise RedisConnectionError("redis down")

    with pytest.raises(ServiceUnavailableError):
        check_rate_limit(
            BrokenRedis(),  # type: ignore[arg-type]
            key="auth:1",
            limit=5,
            window_seconds=60,
            fail_closed=True,
        )

    limit, remaining = check_rate_limit(
        BrokenRedis(),  # type: ignore[arg-type]
        key="general:1",
        limit=100,
        window_seconds=60,
        fail_closed=False,
    )
    assert (limit, remaining) == (100, 100)


def test_rate_limit_dependency_sets_headers_and_respects_disabled(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from fastapi import Depends, FastAPI
    from fastapi.testclient import TestClient

    from app.core.config import get_settings
    from app.core.errors import register_exception_handlers
    from app.core.ratelimit import rate_limit_dependency

    app = FastAPI()
    register_exception_handlers(app)
    app.state.redis = FakeRedis()

    @app.get(
        "/limited",
        dependencies=[Depends(rate_limit_dependency(scope="test", limit=2, window_seconds=60))],
    )
    def limited() -> dict[str, bool]:
        return {"ok": True}

    with TestClient(app) as tc:
        r1 = tc.get("/limited")
        assert r1.status_code == 200
        assert r1.headers["X-RateLimit-Limit"] == "2"
        assert r1.headers["X-RateLimit-Remaining"] == "1"

        r2 = tc.get("/limited")
        assert r2.status_code == 200

        r3 = tc.get("/limited")
        assert r3.status_code == 429

    monkeypatch.setenv("RATE_LIMIT_ENABLED", "false")
    get_settings.cache_clear()
    assert check_rate_limit(FakeRedis(), key="x", limit=1, window_seconds=60) == (1, 1)  # type: ignore[arg-type]
    monkeypatch.setenv("RATE_LIMIT_ENABLED", "true")
    get_settings.cache_clear()

    # No redis configured on app.state
    no_redis_app = FastAPI()
    register_exception_handlers(no_redis_app)

    @no_redis_app.get(
        "/open",
        dependencies=[Depends(rate_limit_dependency(scope="open", limit=5, window_seconds=60))],
    )
    def open_route() -> dict[str, bool]:
        return {"ok": True}

    @no_redis_app.get(
        "/strict",
        dependencies=[
            Depends(
                rate_limit_dependency(scope="strict", limit=5, window_seconds=60, fail_closed=True)
            )
        ],
    )
    def strict_route() -> dict[str, bool]:
        return {"ok": True}

    with TestClient(no_redis_app) as tc2:
        assert tc2.get("/open").status_code == 200
        assert tc2.get("/strict").status_code == 503

    from app.core.config import Settings

    no_redis_app.state.settings = Settings(app_env="test", rate_limit_enabled=False)
    with TestClient(no_redis_app) as tc3:
        assert tc3.get("/strict").status_code == 200
