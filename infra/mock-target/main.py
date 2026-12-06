"""Configurable HTTP mock target for local development and E2E tests."""

from __future__ import annotations

import json
import threading
import time
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

_CONFIG_LOCK = threading.Lock()
_CONFIG: dict[str, object] = {
    "status": 200,
    "delay_ms": 0,
    "body": {"status": "ok", "service": "mock-target"},
}


class MockTargetHandler(BaseHTTPRequestHandler):
    """Handle configurable test endpoints and admin overrides."""

    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002
        return

    def _send_json(self, status: int, payload: object) -> None:
        raw = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        query = parse_qs(parsed.query)

        if parsed.path == "/ok":
            with _CONFIG_LOCK:
                status = int(_CONFIG["status"])  # type: ignore[arg-type]
                delay_ms = int(_CONFIG["delay_ms"])  # type: ignore[arg-type]
                body = _CONFIG["body"]
            if delay_ms > 0:
                time.sleep(delay_ms / 1000.0)
            self._send_json(status, body)
            return

        if parsed.path == "/slow":
            ms = int(query.get("ms", ["500"])[0])
            time.sleep(max(0, min(ms, 60000)) / 1000.0)
            self._send_json(HTTPStatus.OK, {"status": "ok", "delayed_ms": ms})
            return

        if parsed.path.startswith("/status/"):
            code_str = parsed.path.removeprefix("/status/").strip("/")
            try:
                code = int(code_str)
            except ValueError:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "invalid status code"})
                return
            self._send_json(code, {"status_code": code})
            return

        if parsed.path == "/json":
            with _CONFIG_LOCK:
                body = _CONFIG["body"]
                delay_ms = int(_CONFIG["delay_ms"])  # type: ignore[arg-type]
            if delay_ms > 0:
                time.sleep(delay_ms / 1000.0)
            self._send_json(HTTPStatus.OK, body)
            return

        self._send_json(HTTPStatus.NOT_FOUND, {"error": "not_found"})

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path != "/__config":
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "not_found"})
            return

        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length) if length > 0 else b"{}"
        try:
            data = json.loads(raw.decode("utf-8"))
        except json.JSONDecodeError:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": "invalid_json"})
            return

        with _CONFIG_LOCK:
            if "status" in data:
                _CONFIG["status"] = int(data["status"])
            if "delay_ms" in data:
                _CONFIG["delay_ms"] = int(data["delay_ms"])
            if "body" in data:
                _CONFIG["body"] = data["body"]
            snapshot = dict(_CONFIG)

        self._send_json(HTTPStatus.OK, snapshot)


def main() -> None:
    server = ThreadingHTTPServer(("0.0.0.0", 8081), MockTargetHandler)
    server.serve_forever()


if __name__ == "__main__":
    main()
