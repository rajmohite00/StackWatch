"""Phase 8 tests for safe read-only Flow Discovery."""

from __future__ import annotations

from app.modules.user_flows.discovery import analyze_html_for_flows


def test_discovery_detects_login_signup_search_contact_nav_and_captcha() -> None:
    html = """
    <html>
      <body>
        <nav>
          <a href="/login">Sign In</a>
          <a href="/signup">Register</a>
          <a href="/contact">Contact Us</a>
          <a href="/pricing">Pricing</a>
        </nav>
        <input type="search" name="q" placeholder="Search..." />
        <input type="password" name="pw" />
        <iframe src="https://www.google.com/recaptcha/api2/anchor"></iframe>
      </body>
    </html>
    """
    result = analyze_html_for_flows("https://example.com", html)
    categories = {s.category for s in result.suggestions}
    assert {"login", "signup", "search", "contact", "navigation"}.issubset(categories)
    assert all(s.requires_approval for s in result.suggestions)
    assert any("CAPTCHA" in w for w in result.warnings)


def test_discover_flows_for_url_uses_safe_target_client_signature(
    monkeypatch,  # type: ignore[no-untyped-def]
) -> None:
    from contextlib import contextmanager

    from app.core.netguard import ResolvedTarget, ValidatedUrl
    from app.modules.user_flows import discovery

    seen_timeouts: list[float] = []

    class _FakeResp:
        status_code = 200
        headers: dict[str, str] = {}
        text = '<html><body><a href="/login">Login</a><a href="/contact">Contact</a></body></html>'

    class _FakeClient:
        def get(self, url: str) -> _FakeResp:
            assert url == "https://example.com/"
            return _FakeResp()

    @contextmanager
    def _fake_safe_client(resolved: ResolvedTarget, *, timeout_s: float = 10.0):
        seen_timeouts.append(timeout_s)
        yield _FakeClient()

    monkeypatch.setattr(
        discovery,
        "resolve_and_check",
        lambda url, **_kw: ResolvedTarget(
            validated=ValidatedUrl(
                url=url, scheme="https", host="example.com", ascii_host="example.com", port=443, path_and_query="/"
            ),
            pinned_ip="93.184.216.34",
            all_ips=("93.184.216.34",),
        ),
    )
    monkeypatch.setattr(discovery, "safe_target_client", _fake_safe_client)

    res = discovery.discover_flows_for_url("https://example.com/")
    assert seen_timeouts == [10.0]
    cats = {s.category for s in res.suggestions}
    assert "login" in cats and "contact" in cats
