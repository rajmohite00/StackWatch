"""API tests for health, meta, request IDs, and test-support endpoints."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient


def test_health_live_returns_ok_and_request_id(client: TestClient) -> None:
    resp = client.get("/api/v1/health/live")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}
    assert resp.headers["X-Request-ID"].startswith("req_")


def test_meta_returns_feature_flags_and_limits(client: TestClient) -> None:
    resp = client.get("/api/v1/meta")
    assert resp.status_code == 200
    body = resp.json()
    assert body["app_name"] == "StackWatch"
    assert body["features"] == {"ai": True, "github": True, "code_suggestions": True}
    assert body["limits"]["monitors_per_organization"] == 50


def test_test_support_route_mounted_in_test_env(client: TestClient) -> None:
    resp = client.get("/api/v1/test-support/ping")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


def test_health_ready_returns_503_when_dependencies_unavailable(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from redis.exceptions import ConnectionError as RedisConnectionError
    from sqlalchemy.exc import OperationalError

    class BrokenEngine:
        def connect(self) -> object:
            raise OperationalError("stmt", {}, Exception("db down"))

    class BrokenRedis:
        def ping(self) -> bool:
            raise RedisConnectionError("redis down")

    monkeypatch.setattr("app.modules.meta.router.get_engine", lambda: BrokenEngine())
    client.app.state.redis = BrokenRedis()  # type: ignore[attr-defined]

    resp = client.get("/api/v1/health/ready")
    assert resp.status_code == 503
    body = resp.json()
    assert body["status"] == "unavailable"
    assert body["checks"]["database"] == "error"
    assert body["checks"]["redis"] == "error"
