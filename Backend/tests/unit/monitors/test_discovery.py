"""Unit tests for SSRF-safe website route discovery helpers."""

from __future__ import annotations

import pytest

from app.core.errors import BlockedTargetError
from app.modules.monitors import discovery


def test_canonicalize_url_and_derive_name() -> None:
    assert (
        discovery.canonicalize_url("HTTPS://Example.COM:443/menu/#top")
        == "https://example.com/menu"
    )
    assert discovery.canonicalize_url("http://example.com:80") == "http://example.com/"
    assert discovery.derive_monitor_name("https://example.com/") == "Home"
    assert (
        discovery.derive_monitor_name("https://example.com/api/health-check") == "Api Health Check"
    )


def test_extract_html_urls_filters_external_assets_and_fragments() -> None:
    html = """
    <html>
      <body>
        <a href="/">Home</a>
        <a href="/menu/">Menu</a>
        <a href="/about#team">About</a>
        <a href="/assets/logo.png">Logo</a>
        <a href="/_next/static/chunk.js">Bundle</a>
        <a href="https://evil.example.org/phish">External</a>
        <a href="mailto:test@example.com">Mail</a>
        <a href="javascript:void(0)">JS</a>
      </body>
    </html>
    """
    urls = discovery.extract_html_urls(
        html,
        base_url="https://example.com/",
        origin_scheme="https",
        origin_netloc="example.com",
    )
    assert urls == [
        "https://example.com/",
        "https://example.com/menu",
        "https://example.com/about",
    ]


def test_extract_sitemap_urls_separates_pages_and_nested_sitemaps() -> None:
    xml = """<?xml version="1.0" encoding="UTF-8"?>
    <urlset>
      <url><loc>https://example.com/pricing</loc></url>
      <url><loc>https://example.com/sitemap-blog.xml</loc></url>
      <url><loc>https://other.example.net/ignored</loc></url>
      <url><loc>https://example.com/static/guide.pdf</loc></url>
    </urlset>
    """
    pages, nested = discovery.extract_sitemap_urls(
        xml,
        origin_scheme="https",
        origin_netloc="example.com",
    )
    assert pages == ["https://example.com/pricing"]
    assert nested == ["https://example.com/sitemap-blog.xml"]


def test_discover_monitor_candidates_blocks_ssrf_targets() -> None:
    with pytest.raises(BlockedTargetError):
        discovery.discover_monitor_candidates(
            "http://169.254.169.254/latest/meta-data/",
            existing_urls=set(),
            max_pages=10,
            allow_private=False,
            user_agent="StackWatch-Test",
        )
