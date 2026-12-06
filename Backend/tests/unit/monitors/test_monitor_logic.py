"""Unit tests for monitor schemas, header masking, and HTTP check execution."""

from __future__ import annotations

import threading
import time
from collections.abc import Generator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from cryptography.fernet import Fernet
from pydantic import ValidationError

from app.core.config import get_settings
from app.core.crypto import encrypt_json
from app.modules.checks.enums import CheckErrorKind
from app.modules.checks.service import execute_http_check
from app.modules.monitors.enums import HttpMethod, MonitorState, MonitorStatus, MonitorType
from app.modules.monitors.models import Monitor
from app.modules.monitors.schemas import MonitorCreate
from app.modules.monitors.service import to_monitor_read


class _StubHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: object) -> None:  # noqa: A002
        return

    def do_GET(self) -> None:
        if self.path == "/ok":
            body = b'{"status":"ok"}'
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif self.path == "/slow":
            time.sleep(0.4)
            self.send_response(200)
            self.end_headers()
        elif self.path == "/secret-fail":
            body = b"error token=ghp_abcdefghijklmnopqrstuvwxyz123456"
            self.send_response(500)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif self.path == "/redirect-loop":
            self.send_response(302)
            self.send_header("Location", "/redirect-loop")
            self.end_headers()
        elif self.path == "/redirect-blocked":
            self.send_response(302)
            self.send_header("Location", "http://127.0.0.1/admin")
            self.end_headers()
        elif self.path == "/huge":
            chunk = b"a" * (1_100_000)
            self.send_response(200)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Length", str(len(chunk)))
            self.end_headers()
            self.wfile.write(chunk)


@pytest.fixture(scope="module")
def target_server() -> Generator[str, None, None]:
    server = ThreadingHTTPServer(("127.0.0.1", 0), _StubHandler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{port}"
    server.shutdown()
    server.server_close()


def test_monitor_schema_and_masked_headers(monkeypatch: pytest.MonkeyPatch) -> None:
    key = Fernet.generate_key().decode()
    monkeypatch.setenv("ENCRYPTION_KEYS", key)
    get_settings.cache_clear()

    m = MonitorCreate(
        name="API",
        type=MonitorType.API,
        url="https://api.example.com/health",
        method=HttpMethod.POST,
        assertions=[{"type": "json_path_equals", "path": "$.status", "value": "ok"}],  # type: ignore[list-item]
    )
    assert m.expected_status_codes == "200-299"

    with pytest.raises(ValidationError):
        MonitorCreate(
            name="Bad", type=MonitorType.HTTP, url="https://example.com", method=HttpMethod.POST
        )
    with pytest.raises(ValidationError):
        MonitorCreate(name="Bad", url="https://example.com", interval_seconds=45)

    from datetime import UTC, datetime
    from uuid import uuid4

    now = datetime(2026, 12, 6, 12, 0, tzinfo=UTC)
    mon = Monitor(
        id=uuid4(),
        organization_id=uuid4(),
        project_id=uuid4(),
        name="API",
        type=MonitorType.API,
        url="https://api.example.com/health",
        method=HttpMethod.GET,
        request_headers_encrypted=encrypt_json(
            [{"name": "Authorization", "value": "Bearer super-secret"}]
        ),
        expected_status_codes="200-299",
        assertions=[],
        interval_seconds=60,
        timeout_ms=10000,
        failure_threshold=2,
        recovery_threshold=2,
        follow_redirects=True,
        ssl_check_enabled=True,
        status=MonitorStatus.ACTIVE,
        current_state=MonitorState.UNKNOWN,
        next_check_at=now,
        created_at=now,
        updated_at=now,
    )
    read = to_monitor_read(mon)
    assert read.headers[0].name == "Authorization"
    assert read.headers[0].value == "••••••"
    get_settings.cache_clear()


def test_execute_http_check_success_timeout_redaction_and_caps(target_server: str) -> None:
    ok = execute_http_check(
        url=f"{target_server}/ok",
        method=HttpMethod.GET,
        headers=[],
        body=None,
        expected_status_codes="200-299",
        assertions=[{"type": "json_path_equals", "path": "$.status", "value": "ok"}],
        timeout_ms=3000,
        follow_redirects=True,
        allow_private=True,
        user_agent="StackWatch-Test/1.0",
    )
    assert ok.success is True
    assert ok.status_code == 200

    slow = execute_http_check(
        url=f"{target_server}/slow",
        method=HttpMethod.GET,
        headers=[],
        body=None,
        expected_status_codes="200-299",
        assertions=[],
        timeout_ms=150,
        follow_redirects=True,
        allow_private=True,
        user_agent="StackWatch-Test/1.0",
    )
    assert slow.success is False
    assert slow.error_kind == CheckErrorKind.TIMEOUT

    fail_secret = execute_http_check(
        url=f"{target_server}/secret-fail",
        method=HttpMethod.GET,
        headers=[],
        body=None,
        expected_status_codes="200-299",
        assertions=[],
        timeout_ms=3000,
        follow_redirects=True,
        allow_private=True,
        user_agent="StackWatch-Test/1.0",
    )
    assert fail_secret.success is False
    assert fail_secret.error_kind == CheckErrorKind.HTTP_STATUS
    assert fail_secret.response_snippet is not None
    assert "ghp_" not in fail_secret.response_snippet
    assert "[REDACTED]" in fail_secret.response_snippet

    loop = execute_http_check(
        url=f"{target_server}/redirect-loop",
        method=HttpMethod.GET,
        headers=[],
        body=None,
        expected_status_codes="200-299",
        assertions=[],
        timeout_ms=3000,
        follow_redirects=True,
        allow_private=True,
        user_agent="StackWatch-Test/1.0",
    )
    assert loop.error_kind == CheckErrorKind.TOO_MANY_REDIRECTS

    huge = execute_http_check(
        url=f"{target_server}/huge",
        method=HttpMethod.GET,
        headers=[],
        body=None,
        expected_status_codes="200-299",
        assertions=[{"type": "body_contains", "value": "needle"}],
        timeout_ms=3000,
        follow_redirects=True,
        allow_private=True,
        user_agent="StackWatch-Test/1.0",
    )
    assert huge.error_kind == CheckErrorKind.RESPONSE_TOO_LARGE

    ssrf_blocked = execute_http_check(
        url="http://169.254.169.254/latest/meta-data",
        method=HttpMethod.GET,
        headers=[],
        body=None,
        expected_status_codes="200-299",
        assertions=[],
        timeout_ms=3000,
        follow_redirects=True,
        allow_private=False,
        user_agent="StackWatch-Test/1.0",
    )
    assert ssrf_blocked.error_kind == CheckErrorKind.BLOCKED_TARGET
