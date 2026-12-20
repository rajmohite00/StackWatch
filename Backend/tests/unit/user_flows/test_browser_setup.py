"""Isolated Phase 2 verification tests for Playwright setup and browser helper."""

from __future__ import annotations

from app.modules.user_flows.browser import (
    BrowserSessionConfig,
    is_playwright_available,
    is_request_url_allowed,
    open_guarded_browser_page,
)


def test_playwright_is_available() -> None:
    assert is_playwright_available() is True


def test_ssrf_guard_blocks_private_and_metadata_targets() -> None:
    blocked_urls = [
        "http://127.0.0.1/",
        "http://localhost:8000/api/v1/health/live",
        "http://169.254.169.254/latest/meta-data/",
        "http://192.168.1.1/",
        "http://10.0.0.1/",
        "file:///etc/passwd",
        "ftp://example.com/file",
    ]
    for url in blocked_urls:
        allowed, reason = is_request_url_allowed(url, allow_private=False)
        assert allowed is False, f"Expected {url} to be blocked"
        assert reason


def test_ssrf_guard_allows_internal_browser_schemes() -> None:
    for url in ("about:blank", "data:text/html,<h1>ok</h1>", "blob:https://example.com/123"):
        allowed, reason = is_request_url_allowed(url, allow_private=False)
        assert allowed is True
        assert reason is None


def test_headless_chromium_executes_isolated_journey() -> None:
    html = (
        "<!doctype html><html><body>"
        "<h1>StackWatch Flow Check</h1>"
        "<input id='name' type='text' />"
        "<button id='go' onclick=\"document.getElementById('out').textContent="
        "'Hello ' + document.getElementById('name').value\">Submit</button>"
        "<div id='out'>waiting</div>"
        "</body></html>"
    )
    cfg = BrowserSessionConfig(
        headless=True,
        block_heavy_assets=True,
        allow_private_targets=False,
        default_timeout_ms=5_000,
        navigation_timeout_ms=5_000,
    )

    with open_guarded_browser_page(cfg) as (page, blocked_events):
        page.set_content(html, wait_until="domcontentloaded")
        assert page.locator("h1").inner_text() == "StackWatch Flow Check"
        page.fill("#name", "World")
        page.click("#go")
        assert page.locator("#out").inner_text() == "Hello World"
        assert blocked_events == []
