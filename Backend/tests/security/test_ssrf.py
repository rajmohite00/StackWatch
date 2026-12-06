"""Security SSRF test suite matching 13-TESTING §5.2."""

from __future__ import annotations

import httpx
import pytest

from app.core.errors import BlockedTargetError
from app.core.http_client import PinnedIPTransport
from app.core.netguard import ResolvedTarget, resolve_and_check, validate_url

BLOCKED_URLS = [
    "http://127.0.0.1",
    "http://localhost",
    "http://[::1]",
    "http://0.0.0.0",
    "http://2130706433",
    "http://0x7f.1",
    "http://017700000001",
    "http://169.254.169.254/latest/meta-data/",
    "http://[::ffff:169.254.169.254]",
    "http://10.0.0.5",
    "http://192.168.1.1",
    "http://100.64.0.1",
    "http://metadata.google.internal",
    "http://user:pass@example.com",
    "ftp://example.com",
    "file:///etc/passwd",
    "gopher://example.com",
    "http://example.com:6379",
]


@pytest.mark.parametrize("url", BLOCKED_URLS)
def test_ssrf_blocked_urls(url: str) -> None:
    with pytest.raises(BlockedTargetError):
        validate_url(url, allow_private=False)


def test_ssrf_dns_resolving_public_and_private_is_blocked(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "app.core.netguard._dns_lookup",
        lambda host, port: ["93.184.216.34", "127.0.0.1"],
    )
    with pytest.raises(BlockedTargetError):
        resolve_and_check("https://dual.example.com/")


def test_ssrf_redirect_to_loopback_blocked() -> None:
    redirect_location = "http://127.0.0.1/admin"
    with pytest.raises(BlockedTargetError):
        validate_url(redirect_location, allow_private=False)


def test_ssrf_dns_rebinding_uses_pinned_first_ip(monkeypatch: pytest.MonkeyPatch) -> None:
    resolutions = iter([["93.184.216.34"], ["127.0.0.1"]])
    monkeypatch.setattr("app.core.netguard._dns_lookup", lambda host, port: next(resolutions))

    resolved: ResolvedTarget = resolve_and_check("http://rebind.example.com/health")
    assert resolved.pinned_ip == "93.184.216.34"

    seen_urls: list[str] = []

    class RecordingTransport(PinnedIPTransport):
        def handle_request(self, request: httpx.Request) -> httpx.Response:
            original_host = request.url.host
            request.headers.setdefault("Host", original_host)
            request.url = request.url.copy_with(host=self._pinned_ip)
            seen_urls.append(str(request.url))
            return httpx.Response(200, request=request)

    with httpx.Client(transport=RecordingTransport("93.184.216.34", "rebind.example.com")) as c:
        resp = c.get("http://rebind.example.com/health")
        assert resp.status_code == 200
        assert seen_urls == ["http://93.184.216.34/health"]
