"""PostgreSQL integration & API tests for AC-33.1 route discovery and bulk monitor creation."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.modules.audit.models import AuditLog
from app.modules.monitors import discovery as monitor_discovery
from app.modules.monitors.models import Monitor
from tests.factories import make_monitor, make_org, make_project, make_user


def _login_headers(client: TestClient, email: str) -> dict[str, str]:
    resp = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "StrongPassphrase#2026"},
    )
    assert resp.status_code == 200
    csrf = resp.cookies.get("sw_csrf")
    assert csrf
    return {"X-CSRF-Token": csrf}


@pytest.mark.db
def test_ac_33_1_discover_and_bulk_create_monitors(
    pg_client: TestClient, db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CHECK_ALLOW_PRIVATE_TARGETS", "false")
    get_settings.cache_clear()
    try:
        owner = make_user(db_session, email="bulkowner@example.com")
        org = make_org(db_session, owner=owner)
        org.limits = {**org.limits, "monitors_per_organization": 3}
        proj = make_project(db_session, org=org, production_url="https://shop.example.com")
        make_monitor(
            db_session, project=proj, name="Existing Home", url="https://shop.example.com/"
        )
        db_session.commit()

        headers = _login_headers(pg_client, owner.email)

        # SSRF blocked on both discover and bulk endpoints
        ssrf_discover = pg_client.post(
            f"/api/v1/projects/{proj.id}/monitors/discover",
            json={"url": "http://127.0.0.1:8000/secret"},
            headers=headers,
        )
        assert ssrf_discover.status_code == 422
        assert ssrf_discover.json()["error"]["code"] == "blocked_target"

        ssrf_bulk = pg_client.post(
            f"/api/v1/projects/{proj.id}/monitors/bulk",
            json={
                "items": [{"name": "Metadata", "url": "http://169.254.169.254/latest/meta-data/"}]
            },
            headers=headers,
        )
        assert ssrf_bulk.status_code == 422
        assert ssrf_bulk.json()["error"]["code"] == "blocked_target"

        monkeypatch.setattr(
            monitor_discovery,
            "resolve_and_check",
            lambda url, allow_private=False: object(),
        )

        def _fake_fetch(url: str, *, allow_private: bool, user_agent: str, timeout_s: float = 6.0):
            if url.endswith("/sitemap.xml"):
                return (
                    url,
                    "application/xml",
                    "<urlset><url><loc>https://shop.example.com/pricing</loc></url></urlset>",
                )
            return (
                "https://shop.example.com/",
                "text/html",
                '<a href="/menu">Menu</a><a href="https://shop.example.com/about">About</a>',
            )

        monkeypatch.setattr(monitor_discovery, "_safe_fetch_text", _fake_fetch)

        discover_resp = pg_client.post(
            f"/api/v1/projects/{proj.id}/monitors/discover",
            json={"url": "https://shop.example.com", "max_pages": 10},
            headers=headers,
        )
        assert discover_resp.status_code == 200
        candidates = discover_resp.json()["data"]["candidates"]
        urls = [c["url"] for c in candidates]
        assert "https://shop.example.com/" in urls
        assert "https://shop.example.com/menu" in urls
        assert "https://shop.example.com/about" in urls
        assert "https://shop.example.com/pricing" in urls
        home_entry = next(c for c in candidates if c["url"] == "https://shop.example.com/")
        assert home_entry["already_monitored"] is True

        # Exceeding remaining org limit (1 used, max 3 -> trying to add 3 new URLs) fails cleanly
        over_limit = pg_client.post(
            f"/api/v1/projects/{proj.id}/monitors/bulk",
            json={
                "items": [
                    {"name": "Menu", "url": "https://shop.example.com/menu"},
                    {"name": "About", "url": "https://shop.example.com/about"},
                    {"name": "Pricing", "url": "https://shop.example.com/pricing"},
                ]
            },
            headers=headers,
        )
        assert over_limit.status_code == 409
        assert over_limit.json()["error"]["code"] == "limit_reached"

        # Batch containing duplicate existing URL + 2 new URLs creates 2 and skips 1
        bulk_resp = pg_client.post(
            f"/api/v1/projects/{proj.id}/monitors/bulk",
            json={
                "items": [
                    {"name": "Home", "url": "https://shop.example.com"},
                    {"name": "Menu", "url": "https://shop.example.com/menu"},
                    {"name": "About", "url": "https://shop.example.com/about"},
                ],
                "interval_seconds": 300,
                "failure_threshold": 3,
            },
            headers=headers,
        )
        assert bulk_resp.status_code == 201
        body = bulk_resp.json()["data"]
        assert len(body["created"]) == 2
        assert body["skipped_urls"] == ["https://shop.example.com"]

        saved_count = db_session.query(Monitor).filter(Monitor.project_id == proj.id).count()
        assert saved_count == 3
        audit_bulk = (
            db_session.query(AuditLog)
            .filter(AuditLog.organization_id == org.id, AuditLog.action == "monitor.created")
            .count()
        )
        assert audit_bulk >= 2
    finally:
        get_settings.cache_clear()
