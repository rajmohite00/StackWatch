"""Shared pytest fixtures for Backend tests."""

from __future__ import annotations

from collections.abc import Generator
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app


class FakePipeline:
    """Minimal Redis pipeline stub for unit/API tests."""

    def __init__(self, store: dict[str, list[tuple[str, int]]]) -> None:
        self._store = store
        self._ops: list[tuple[str, tuple[Any, ...]]] = []

    def zremrangebyscore(self, key: str, min_score: int, max_score: int) -> FakePipeline:
        self._ops.append(("zremrangebyscore", (key, min_score, max_score)))
        return self

    def zcard(self, key: str) -> FakePipeline:
        self._ops.append(("zcard", (key,)))
        return self

    def zadd(self, key: str, mapping: dict[str, int]) -> FakePipeline:
        self._ops.append(("zadd", (key, mapping)))
        return self

    def expire(self, key: str, seconds: int) -> FakePipeline:
        self._ops.append(("expire", (key, seconds)))
        return self

    def execute(self) -> list[Any]:
        results: list[Any] = []
        for op, args in self._ops:
            if op == "zremrangebyscore":
                key, min_s, max_s = args
                items = self._store.get(key, [])
                before = len(items)
                self._store[key] = [(m, s) for m, s in items if not (min_s <= s <= max_s)]
                results.append(before - len(self._store[key]))
            elif op == "zcard":
                key = args[0]
                results.append(len(self._store.get(key, [])))
            elif op == "zadd":
                key, mapping = args
                items = self._store.setdefault(key, [])
                for member, score in mapping.items():
                    items.append((member, score))
                results.append(len(mapping))
            elif op == "expire":
                results.append(True)
        self._ops.clear()
        return results


class FakeRedis:
    """In-memory Redis stub implementing ping and pipeline for Phase 0 tests."""

    def __init__(self) -> None:
        self._zsets: dict[str, list[tuple[str, int]]] = {}

    def ping(self) -> bool:
        return True

    def pipeline(self, transaction: bool = True) -> FakePipeline:  # noqa: ARG002
        return FakePipeline(self._zsets)

    def close(self) -> None:
        return None


@pytest.fixture
def test_settings() -> Settings:
    return Settings(
        app_env="test",
        secret_key="test-secret-key-at-least-32-characters-long",
        encryption_keys="dGVzdC1lbmNyeXB0aW9uLWtleS0zMi1ieXRlcy1sb25nPQ==",
        llm_provider="fake",
        check_allow_private_targets=True,
        rate_limit_enabled=True,
    )


@pytest.fixture
def fake_redis() -> FakeRedis:
    return FakeRedis()


@pytest.fixture
def client(test_settings: Settings, fake_redis: FakeRedis) -> Generator[TestClient, None, None]:
    app = create_app(test_settings)
    with TestClient(app) as test_client:
        app.state.redis = fake_redis
        yield test_client
