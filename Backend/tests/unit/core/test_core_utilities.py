"""Unit tests for core crypto, pagination, time, errors, middleware, and http_client."""

from __future__ import annotations

from datetime import UTC, datetime

import httpx
import pytest
from cryptography.fernet import Fernet
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel

from app.core.config import Settings, get_settings
from app.core.crypto import decrypt_json, decrypt_str, encrypt_json, encrypt_str, rotate_token
from app.core.db import after_commit
from app.core.errors import (
    BadRequestError,
    ConflictError,
    ExternalServiceError,
    ForbiddenError,
    LimitReachedError,
    NotFoundError,
    PayloadTooLargeError,
    ServiceUnavailableError,
    UnauthenticatedError,
    register_exception_handlers,
)
from app.core.http_client import external_client, safe_target_client
from app.core.middleware import CSRFMiddleware, RequestContextMiddleware, SecurityHeadersMiddleware
from app.core.netguard import ResolvedTarget, ValidatedUrl
from app.core.pagination import Page, SingleResponse, decode_cursor, encode_cursor
from app.core.time import format_iso_utc, parse_dt, utcnow


def test_time_helpers() -> None:
    now = utcnow()
    assert now.tzinfo == UTC
    iso = format_iso_utc(datetime(2026, 12, 6, 14, 0, 0, tzinfo=UTC))
    assert iso == "2026-12-06T14:00:00Z"
    assert parse_dt(iso) == datetime(2026, 12, 6, 14, 0, 0, tzinfo=UTC)
    assert parse_dt("2026-12-06T14:00:00").tzinfo == UTC


def test_crypto_roundtrip_and_rotation(monkeypatch: pytest.MonkeyPatch) -> None:
    key1 = Fernet.generate_key().decode()
    key2 = Fernet.generate_key().decode()
    monkeypatch.setenv("ENCRYPTION_KEYS", key1)
    get_settings.cache_clear()

    token = encrypt_str("secret-header-value")
    assert decrypt_str(token) == "secret-header-value"

    json_tok = encrypt_json({"webhook_url": "https://discord.com/api/webhooks/1/a"})
    assert decrypt_json(json_tok) == {"webhook_url": "https://discord.com/api/webhooks/1/a"}

    monkeypatch.setenv("ENCRYPTION_KEYS", f"{key2},{key1}")
    get_settings.cache_clear()
    rotated = rotate_token(token)
    assert decrypt_str(rotated) == "secret-header-value"

    with pytest.raises(ValueError, match="Unable to decrypt"):
        decrypt_str(b"not-a-valid-fernet-token")

    monkeypatch.setenv("ENCRYPTION_KEYS", "")
    get_settings.cache_clear()
    with pytest.raises(RuntimeError, match="ENCRYPTION_KEYS"):
        encrypt_str("x")
    get_settings.cache_clear()


def test_pagination_cursor_and_envelopes() -> None:
    cursor = encode_cursor({"id": "abc", "ts": 123})
    assert decode_cursor(cursor) == {"id": "abc", "ts": 123}

    with pytest.raises(BadRequestError):
        decode_cursor("%%%invalid%%%")

    bad_non_dict = encode_cursor({})  # valid dict check
    assert decode_cursor(bad_non_dict) == {}

    single = SingleResponse[str](data="ok")
    page = Page[int](data=[1, 2], next_cursor=cursor)
    assert single.data == "ok"
    assert page.next_cursor == cursor


class _ValidationItem(BaseModel):
    count: int


def test_error_handlers_and_subclasses() -> None:
    app = FastAPI()
    register_exception_handlers(app)
    app.add_middleware(RequestContextMiddleware)

    @app.post("/validate")
    def validate_route(item: _ValidationItem) -> dict[str, int]:
        return {"count": item.count}

    @app.get("/app-err")
    def app_err() -> None:
        raise ForbiddenError()

    @app.get("/boom")
    def boom() -> None:
        raise RuntimeError("sensitive internal detail")

    with TestClient(app, raise_server_exceptions=False) as tc:
        r1 = tc.post("/validate", json={"count": "bad"})
        assert r1.status_code == 422
        assert r1.json()["error"]["code"] == "validation_error"
        assert r1.json()["error"]["details"]["fields"][0]["field"] == "count"

        r2 = tc.get("/app-err")
        assert r2.status_code == 403
        assert r2.json()["error"]["code"] == "forbidden"

        r3 = tc.get("/boom")
        assert r3.status_code == 500
        assert r3.json()["error"]["code"] == "internal_error"
        assert "sensitive" not in r3.text

    assert UnauthenticatedError().status_code == 401
    assert NotFoundError().status_code == 404
    assert ConflictError().status_code == 409
    assert LimitReachedError().code == "limit_reached"
    assert PayloadTooLargeError().status_code == 413
    assert ExternalServiceError().status_code == 502
    assert ServiceUnavailableError().status_code == 503


def test_csrf_and_security_headers_middleware(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PUBLIC_APP_URL", "http://localhost:3000")
    get_settings.cache_clear()

    app = FastAPI()
    app.add_middleware(CSRFMiddleware)
    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(RequestContextMiddleware)

    @app.post("/api/v1/projects")
    def create_project() -> dict[str, bool]:
        return {"ok": True}

    @app.post("/api/v1/webhooks/github")
    def webhook() -> dict[str, bool]:
        return {"ok": True}

    with TestClient(app) as tc:
        tc.cookies.set("sw_session", "sess1")
        tc.cookies.set("sw_csrf", "tok1")

        # Missing CSRF header
        r1 = tc.post("/api/v1/projects")
        assert r1.status_code == 403
        assert r1.json()["error"]["code"] == "csrf_failed"
        assert r1.headers["X-Content-Type-Options"] == "nosniff"

        # Origin mismatch
        r2 = tc.post(
            "/api/v1/projects",
            headers={"Origin": "https://evil.example.com", "X-CSRF-Token": "tok1"},
        )
        assert r2.status_code == 403

        # Valid CSRF & Origin
        r3 = tc.post(
            "/api/v1/projects",
            headers={"Origin": "http://localhost:3000", "X-CSRF-Token": "tok1"},
        )
        assert r3.status_code == 200

        # Webhook exempt
        r4 = tc.post("/api/v1/webhooks/github")
        assert r4.status_code == 200


def test_http_clients_and_after_commit() -> None:
    resolved = ResolvedTarget(
        validated=ValidatedUrl(
            url="https://example.com/ok",
            scheme="https",
            host="example.com",
            ascii_host="example.com",
            port=443,
            path_and_query="/ok",
        ),
        pinned_ip="93.184.216.34",
        all_ips=("93.184.216.34",),
    )
    with safe_target_client(resolved, timeout_s=5.0) as sc:
        assert isinstance(sc, httpx.Client)
        assert sc.follow_redirects is False
        assert sc.trust_env is False

    with external_client(base_url="https://api.github.com") as ec:
        assert str(ec.base_url) == "https://api.github.com"

    class DummySession:
        def __init__(self) -> None:
            self.info: dict[str, object] = {}

    sess = DummySession()
    ran: list[str] = []
    after_commit(sess, lambda: ran.append("done"))  # type: ignore[arg-type]
    assert len(sess.info["after_commit"]) == 1  # type: ignore[arg-type]
    assert Settings(app_env="test").app_env == "test"


def test_get_request_context_normalizes_non_ip_client_hosts() -> None:
    from types import SimpleNamespace

    from app.core.deps import get_request_context

    fake_testclient_req = SimpleNamespace(
        client=SimpleNamespace(host="testclient"),
        headers={"User-Agent": "pytest"},
        state=SimpleNamespace(request_id="req-1"),
    )
    ctx1 = get_request_context(fake_testclient_req)  # type: ignore[arg-type]
    assert ctx1.ip_address is None
    assert ctx1.user_agent == "pytest"
    assert ctx1.request_id == "req-1"

    fake_ipv4_req = SimpleNamespace(
        client=SimpleNamespace(host="203.0.113.10"),
        headers={},
        state=SimpleNamespace(),
    )
    assert get_request_context(fake_ipv4_req).ip_address == "203.0.113.10"  # type: ignore[arg-type]

    fake_ipv6_req = SimpleNamespace(
        client=SimpleNamespace(host="2001:0db8::0001"),
        headers={},
        state=SimpleNamespace(),
    )
    assert get_request_context(fake_ipv6_req).ip_address == "2001:db8::1"  # type: ignore[arg-type]
