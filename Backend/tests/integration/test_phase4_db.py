"""PostgreSQL-backed integration tests for Phase 4 (incidents, SSL, notifications)."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.incidents import service as incidents_service
from app.modules.incidents.enums import IncidentSeverity, IncidentStatus, IncidentType
from app.modules.incidents.models import IncidentEvent
from app.modules.notifications import service as notifications_service
from app.modules.notifications.enums import ChannelType
from app.modules.notifications.schemas import ChannelCreate
from tests.factories import make_monitor, make_org, make_project, make_session, make_user


@pytest.mark.db
def test_ac_15_1_incident_dedup_and_manual_lifecycle(
    pg_client: TestClient, db_session: Session
) -> None:
    owner = make_user(db_session)
    org = make_org(db_session, owner=owner)
    project = make_project(db_session, org=org)
    monitor = make_monitor(db_session, project=project)

    inc1, created1 = incidents_service.open_or_update(
        db_session,
        organization_id=org.id,
        project_id=project.id,
        monitor_id=monitor.id,
        incident_type=IncidentType.MONITOR_DOWN,
        severity=IncidentSeverity.CRITICAL,
        title="Homepage is down",
        summary="HTTP 500",
        dedup_key=f"monitor_down:{monitor.id}",
        monitor_name=monitor.name,
    )
    inc2, created2 = incidents_service.open_or_update(
        db_session,
        organization_id=org.id,
        project_id=project.id,
        monitor_id=monitor.id,
        incident_type=IncidentType.MONITOR_DOWN,
        severity=IncidentSeverity.CRITICAL,
        title="Homepage is down",
        summary="HTTP 502",
        dedup_key=f"monitor_down:{monitor.id}",
        monitor_name=monitor.name,
    )
    assert created1 is True
    assert created2 is False
    assert inc2.id == inc1.id

    events = db_session.scalars(
        select(IncidentEvent).where(IncidentEvent.incident_id == inc1.id)
    ).all()
    # Second failure immediately after open is throttled by the 5-minute rule
    assert len(events) == 1

    _, raw_token = make_session(db_session, user=owner)
    pg_client.cookies.set("sw_session", raw_token)
    pg_client.cookies.set("sw_csrf", "csrf-phase4")
    headers = {"X-CSRF-Token": "csrf-phase4"}

    ack_resp = pg_client.patch(
        f"/api/v1/incidents/{inc1.id}",
        json={"status": "acknowledged"},
        headers=headers,
    )
    assert ack_resp.status_code == 200
    assert ack_resp.json()["data"]["status"] == IncidentStatus.ACKNOWLEDGED.value

    res_resp = pg_client.patch(
        f"/api/v1/incidents/{inc1.id}",
        json={"status": "resolved", "note": "Rolled back faulty release."},
        headers=headers,
    )
    assert res_resp.status_code == 200
    assert res_resp.json()["data"]["status"] == IncidentStatus.RESOLVED.value

    # Transitioning a resolved incident returns 409 conflict
    conflict_resp = pg_client.patch(
        f"/api/v1/incidents/{inc1.id}",
        json={"status": "acknowledged"},
        headers=headers,
    )
    assert conflict_resp.status_code == 409


@pytest.mark.db
def test_ac_22_1_non_member_recipient_requires_confirmation(
    pg_client: TestClient, db_session: Session
) -> None:
    owner = make_user(db_session, email="owner@example.com")
    org = make_org(db_session, owner=owner)

    channel = notifications_service.create_channel(
        db_session,
        org=org,
        actor=owner,
        data=ChannelCreate(
            type=ChannelType.EMAIL,
            name="External On-Call",
            events=["incident.opened"],
            recipients=["owner@example.com", "external@partner.io"],
        ),
    )
    assert "(pending)" in channel.config_preview
    assert "external@partner.io" not in channel.config_preview

    # Invalid token fails with 400
    bad = pg_client.post(
        "/api/v1/notification-recipients/confirm",
        json={"token": f"{channel.id}.bogus"},
    )
    assert bad.status_code == 400
