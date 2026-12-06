"""Outbound HTTP client factories: SSRF-safe target client and external API client."""

from __future__ import annotations

import ssl

import certifi
import httpx

from app.core.netguard import ResolvedTarget


class PinnedIPTransport(httpx.HTTPTransport):
    """HTTPTransport that forces connection to a validated pinned IP while preserving SNI."""

    def __init__(self, pinned_ip: str, sni_hostname: str, **kwargs: object) -> None:
        self._pinned_ip = pinned_ip
        self._sni_hostname = sni_hostname
        super().__init__(**kwargs)  # type: ignore[arg-type]

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        original_host = request.url.host
        request.headers.setdefault("Host", original_host)
        if request.url.scheme == "https":
            request.extensions["sni_hostname"] = self._sni_hostname
        request.url = request.url.copy_with(host=self._pinned_ip)
        return super().handle_request(request)


def safe_target_client(
    resolved: ResolvedTarget,
    *,
    timeout_s: float = 10.0,
) -> httpx.Client:
    """Return an httpx.Client configured with IP pinning, TLS verification, and no redirects."""
    ssl_ctx = ssl.create_default_context(cafile=certifi.where())
    connect_timeout = min(5.0, timeout_s)
    timeout = httpx.Timeout(timeout=timeout_s, connect=connect_timeout)

    transport = PinnedIPTransport(
        pinned_ip=resolved.pinned_ip,
        sni_hostname=resolved.validated.ascii_host,
        verify=ssl_ctx,
        retries=0,
    )

    return httpx.Client(
        transport=transport,
        timeout=timeout,
        follow_redirects=False,
        trust_env=False,
    )


def external_client(
    *,
    base_url: str = "",
    headers: dict[str, str] | None = None,
    timeout_s: float = 20.0,
) -> httpx.Client:
    """Return an httpx.Client for trusted operator-configured integrations (GitHub/LLM/Discord)."""
    ssl_ctx = ssl.create_default_context(cafile=certifi.where())
    timeout = httpx.Timeout(timeout=timeout_s, connect=min(5.0, timeout_s))
    return httpx.Client(
        base_url=base_url,
        headers=headers,
        timeout=timeout,
        verify=ssl_ctx,
        follow_redirects=False,
    )
