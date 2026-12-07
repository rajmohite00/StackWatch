"""PostgreSQL integration & API tests for AC-33.1 route discovery and bulk monitor creation."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import _flush_after_commit
from app.modules.audit.models import AuditLog
from app.modules.incidents import service as incidents_service
from app.modules.incidents.enums import IncidentSeverity, IncidentType
from app.modules.monitors import discovery as monitor_discovery
from app.modules.monitors.models import Monitor
from app.modules.notifications import service as notifications_service
from app.modules.notifications.enums import ChannelType
from app.modules.notifications.models import NotificationChannel, NotificationDelivery
from app.modules.notifications.schemas import NotificationPayload
from tests.factories import (
    make_monitor,
    make_notification_channel,
    make_org,
    make_project,
    make_user,
)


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


@pytest.mark.db
def test_project_burst_cooldown_groups_simultaneous_incident_alerts(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "app.modules.incidents.service.celery_app.send_task",
        lambda *args, **kwargs: None,
    )
    monkeypatch.setattr(
        "app.modules.notifications.service.celery_app.send_task",
        lambda *args, **kwargs: None,
    )

    owner = make_user(db_session, email="burst@example.com")
    org = make_org(db_session, owner=owner)
    proj = make_project(db_session, org=org, name="Cafe Site")
    mon1 = make_monitor(db_session, project=proj, name="Home", url="https://cafe.example.com/")
    mon2 = make_monitor(db_session, project=proj, name="Menu", url="https://cafe.example.com/menu")
    channel: NotificationChannel = make_notification_channel(
        db_session,
        org=org,
        channel_type=ChannelType.EMAIL,
    )
    db_session.flush()

    inc1, _ = incidents_service.open_or_update(
        db_session,
        organization_id=org.id,
        project_id=proj.id,
        monitor_id=mon1.id,
        deployment_id=None,
        incident_type=IncidentType.MONITOR_DOWN,
        severity=IncidentSeverity.CRITICAL,
        title="Home is down",
        summary="Timeout",
        dedup_key=f"monitor_down:{mon1.id}",
        monitor_name=mon1.name,
    )
    inc2, _ = incidents_service.open_or_update(
        db_session,
        organization_id=org.id,
        project_id=proj.id,
        monitor_id=mon2.id,
        deployment_id=None,
        incident_type=IncidentType.MONITOR_DOWN,
        severity=IncidentSeverity.CRITICAL,
        title="Menu is down",
        summary="Timeout",
        dedup_key=f"monitor_down:{mon2.id}",
        monitor_name=mon2.name,
    )
    db_session.flush()

    def _payload(inc_id: object, mon_name: str, title: str) -> NotificationPayload:
        return NotificationPayload(
            event_type="incident.opened",
            organization_name=org.name,
            organization_slug=org.slug,
            project_name=proj.name,
            monitor_name=mon_name,
            incident_id=str(inc_id),
            title=title,
            severity="critical",
            status="open",
            summary="Timeout",
            occurred_at="2026-12-07T19:00:00Z",
            incident_url=f"http://localhost:3000/o/{org.slug}/incidents/{inc_id}",
        )

    first_count = notifications_service.enqueue_for_event(
        db_session,
        organization_id=org.id,
        event_type="incident.opened",
        incident_id=inc1.id,
        project_id=proj.id,
        dedup_key=f"incident.opened:{inc1.id}",
        payload=_payload(inc1.id, mon1.name, inc1.title),
    )
    second_count = notifications_service.enqueue_for_event(
        db_session,
        organization_id=org.id,
        event_type="incident.opened",
        incident_id=inc2.id,
        project_id=proj.id,
        dedup_key=f"incident.opened:{inc2.id}",
        payload=_payload(inc2.id, mon2.name, inc2.title),
    )
    assert first_count == 1
    assert second_count == 0

    rows = (
        db_session.query(NotificationDelivery)
        .filter(NotificationDelivery.channel_id == channel.id)
        .all()
    )
    statuses = sorted(r.status.value for r in rows)
    assert statuses == ["queued", "throttled"]


@pytest.mark.db
def test_fallback_emails_verified_owner_when_no_channels_configured(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    dispatched: list[tuple[str, object]] = []
    monkeypatch.setattr(
        "app.modules.notifications.service.celery_app.send_task",
        lambda name, args=None, **kwargs: dispatched.append((name, args)),
    )
    monkeypatch.setattr(
        "app.modules.notifications.service._acquire_fallback_alert_slot",
        lambda **kwargs: True,
    )

    owner = make_user(db_session, email="fallback-owner@example.com", verified=True)
    org = make_org(db_session, owner=owner)
    proj = make_project(db_session, org=org, name="Fallback App")
    db_session.flush()

    payload = NotificationPayload(
        event_type="incident.opened",
        organization_name=org.name,
        organization_slug=org.slug,
        project_name=proj.name,
        monitor_name="Home",
        incident_id="11111111-1111-1111-1111-111111111111",
        title="Home is down",
        severity="critical",
        status="open",
        summary="HTTP 500",
        occurred_at="2026-12-07T19:00:00Z",
        incident_url="http://localhost:3000/o/fallback/incidents/1",
    )

    # 0 channels configured -> emails verified owner
    count = notifications_service.enqueue_for_event(
        db_session,
        organization_id=org.id,
        event_type="incident.opened",
        incident_id=None,
        project_id=proj.id,
        dedup_key="fallback-1",
        payload=payload,
    )
    db_session.commit()
    _flush_after_commit(db_session)
    assert count == 1
    assert any(
        name == "notifications.deliver_fallback_email"
        and isinstance(args, list)
        and args[0] == ["fallback-owner@example.com"]
        for name, args in dispatched
    )

    # Once user adds any custom channel (even disabled), fallback stops
    ch = make_notification_channel(db_session, org=org, channel_type=ChannelType.EMAIL)
    ch.enabled = False
    db_session.flush()
    dispatched.clear()

    count_after = notifications_service.enqueue_for_event(
        db_session,
        organization_id=org.id,
        event_type="incident.opened",
        incident_id=None,
        project_id=proj.id,
        dedup_key="fallback-2",
        payload=payload,
    )
    assert count_after == 0
    assert dispatched == []
