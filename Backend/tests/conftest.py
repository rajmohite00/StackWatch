"""Shared pytest fixtures for unit, integration, and API tests."""

from __future__ import annotations

from collections.abc import Generator
from pathlib import Path
from typing import Any

import pytest
from alembic.config import Config as AlembicConfig
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from alembic import command
from app.core.config import Settings, get_settings
from app.core.db import get_db
from app.main import create_app


class FakePipeline:
    """Minimal Redis pipeline stub for unit/API tests."""

    def __init__(
        self,
        store: dict[str, list[tuple[str, int]]],
        kv: dict[str, str] | None = None,
    ) -> None:
        self._store = store
        self._kv = kv if kv is not None else {}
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

    def incr(self, key: str) -> FakePipeline:
        self._ops.append(("incr", (key,)))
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
            elif op == "incr":
                (key,) = args
                next_val = int(self._kv.get(key, "0")) + 1
                self._kv[key] = str(next_val)
                results.append(next_val)
        self._ops.clear()
        return results


class FakeRedis:
    """In-memory Redis stub implementing ping, get/set/delete, and pipeline for tests."""

    def __init__(self) -> None:
        self._zsets: dict[str, list[tuple[str, int]]] = {}
        self._kv: dict[str, str] = {}

    def ping(self) -> bool:
        return True

    def get(self, key: str) -> str | None:
        return self._kv.get(key)

    def set(self, key: str, value: str, ex: int | None = None, nx: bool = False) -> bool:  # noqa: ARG002
        if nx and key in self._kv:
            return False
        self._kv[key] = value
        return True

    def delete(self, *keys: str) -> int:
        removed = 0
        for key in keys:
            if key in self._kv:
                del self._kv[key]
                removed += 1
        return removed

    def pipeline(self, transaction: bool = True) -> FakePipeline:  # noqa: ARG002
        return FakePipeline(self._zsets, self._kv)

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


@pytest.fixture(scope="session")
def migrated_pg_engine() -> Generator[Any, None, None]:
    """Run Alembic migrations once per session against the configured PostgreSQL DB."""
    settings = get_settings()
    engine = create_engine(settings.database_url, future=True)
    alembic_ini = Path(__file__).resolve().parents[1] / "alembic.ini"
    cfg = AlembicConfig(str(alembic_ini))
    cfg.set_main_option("script_location", str(alembic_ini.parent / "alembic"))
    cfg.set_main_option("sqlalchemy.url", settings.database_url)
    command.upgrade(cfg, "head")
    yield engine
    engine.dispose()


@pytest.fixture
def db_session(migrated_pg_engine: Any) -> Generator[Session, None, None]:
    """Run each DB test inside a rolled-back transaction (SAVEPOINT pattern)."""
    connection = migrated_pg_engine.connect()
    transaction = connection.begin()
    session_factory = sessionmaker(bind=connection, expire_on_commit=False)
    session = session_factory()
    session.begin_nested()

    @event.listens_for(session, "after_transaction_end")
    def _restart_savepoint(sess: Session, trans: Any) -> None:
        if trans.nested and not trans._parent.nested:
            sess.begin_nested()

    try:
        yield session
    finally:
        session.close()
        transaction.rollback()
        connection.close()


@pytest.fixture
def pg_client(
    test_settings: Settings,
    fake_redis: FakeRedis,
    db_session: Session,
) -> Generator[TestClient, None, None]:
    """TestClient backed by the rolled-back PostgreSQL session."""
    app = create_app(test_settings)
    app.dependency_overrides[get_db] = lambda: db_session
    with TestClient(app) as test_client:
        app.state.redis = fake_redis
        yield test_client
