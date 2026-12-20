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
