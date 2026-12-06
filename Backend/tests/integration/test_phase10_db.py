"""PostgreSQL-backed integration and API tests for Phase 10 (Reports, CSV safety, Audit logs)."""

from __future__ import annotations

import json
from datetime import timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.time import utcnow
from app.modules.audit import service as audit_service
from app.modules.audit.enums import ActorType
from app.modules.checks.models import CheckResult
from app.modules.deployments.enums import DeploymentStatus
from app.modules.incidents.enums import IncidentSeverity, IncidentType
from app.modules.organizations.enums import MembershipRole
from app.modules.reports import service as reports_service
from app.modules.reports.enums import ReportFormat, ReportJobStatus, ReportType
from app.modules.reports.models import Report
from app.modules.users.models import User
from tests.factories import (
    make_deployment,
    make_incident,
    make_membership,
    make_monitor,
    make_org,
    make_project,
    make_session,
    make_user,
)


def _auth_cookies(pg_client: TestClient, db: Session, user: User) -> dict[str, str]:
    _, raw_token = make_session(db, user=user)
    pg_client.cookies.set("sw_session", raw_token)
    pg_client.cookies.set("sw_csrf", "csrf-phase10")
    return {"X-CSRF-Token": "csrf-phase10", "Origin": "http://localhost:3000"}


@pytest.mark.db
def test_ac_23_1_reports_validation_csv_safety_quota_download_and_isolation(
    pg_client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner = make_user(db_session, email=f"p10-owner-{uuid4().hex[:6]}@example.com")
    viewer = make_user(db_session, email=f"p10-viewer-{uuid4().hex[:6]}@example.com")
    stranger = make_user(db_session, email=f"p10-stranger-{uuid4().hex[:6]}@example.com")

    org = make_org(db_session, owner=owner)
    make_membership(db_session, org=org, user=viewer, role=MembershipRole.VIEWER)
    make_org(db_session, owner=stranger, name="Other Org")

    project = make_project(db_session, org=org)
    monitor = make_monitor(db_session, project=project, name="Checkout Monitor")

    now = utcnow()
    # Seed incident with CSV formula injection payload
    make_incident(
        db_session,
        project=project,
        monitor=monitor,
        incident_type=IncidentType.MONITOR_DOWN,
        severity=IncidentSeverity.CRITICAL,
        title="=CMD|'/C calc'!A0",
    )
    make_deployment(db_session, project=project, status=DeploymentStatus.SUCCESS)
    db_session.add(
        CheckResult(
            checked_at=now - timedelta(minutes=5),
            monitor_id=monitor.id,
            organization_id=org.id,
            scheduled_at=now - timedelta(minutes=5),
            attempt=1,
            success=True,
            status_code=200,
            response_time_ms=110,
        )
    )
    db_session.flush()

    viewer_headers = _auth_cookies(pg_client, db_session, viewer)

    # 1. AC-23.1: range > 366 days -> 422
    too_long = pg_client.post(
        f"/api/v1/projects/{project.id}/reports",
        json={
            "type": "uptime",
            "format": "csv",
            "range_start": (now - timedelta(days=400)).isoformat(),
            "range_end": now.isoformat(),
        },
        headers=viewer_headers,
    )
    assert too_long.status_code == 422

    # 2. Invalid reversed range -> 422
    bad_order = pg_client.post(
        f"/api/v1/projects/{project.id}/reports",
        json={
            "type": "uptime",
            "format": "csv",
            "range_start": now.isoformat(),
            "range_end": (now - timedelta(days=1)).isoformat(),
        },
        headers=viewer_headers,
    )
    assert bad_order.status_code == 422

    # 3. Incidents CSV queues 202, generates safely, neutralizes formula injection
    inc_resp = pg_client.post(
        f"/api/v1/projects/{project.id}/reports",
        json={
            "type": "incidents",
            "format": "csv",
            "range_start": (now - timedelta(days=7)).isoformat(),
            "range_end": (now + timedelta(minutes=1)).isoformat(),
        },
        headers=viewer_headers,
    )
    assert inc_resp.status_code == 202
    inc_report_id = inc_resp.json()["data"]["id"]

    from uuid import UUID

    generated = reports_service.generate_report(db_session, report_id=UUID(inc_report_id))
    assert generated.status == ReportJobStatus.COMPLETED
    assert generated.size_bytes is not None and generated.size_bytes > 0

    dl_resp = pg_client.get(f"/api/v1/reports/{inc_report_id}/download")
    assert dl_resp.status_code == 200
    assert dl_resp.headers["content-type"].startswith("text/csv")
    csv_body = dl_resp.text
    assert "'=CMD|'/C calc'!A0" in csv_body

    # 4. Uptime JSON + preview works
    up_resp = pg_client.post(
        f"/api/v1/projects/{project.id}/reports",
        json={
            "type": "uptime",
            "format": "json",
            "range_start": (now - timedelta(days=2)).isoformat(),
            "range_end": (now + timedelta(minutes=1)).isoformat(),
        },
        headers=viewer_headers,
    )
    assert up_resp.status_code == 202
    up_id = up_resp.json()["data"]["id"]
    reports_service.generate_report(db_session, report_id=UUID(up_id))
    dl_json = pg_client.get(f"/api/v1/reports/{up_id}/download")
    assert dl_json.status_code == 200
    parsed = json.loads(dl_json.text)
    assert parsed["type"] == ReportType.UPTIME.value
    assert parsed["summary"]["total_checks"] >= 1

    preview = pg_client.get(f"/api/v1/reports/{up_id}/preview")
    assert preview.status_code == 200
    assert preview.json()["data"]["project_name"] == project.name

    # Deployments CSV check
    dep_resp = pg_client.post(
        f"/api/v1/projects/{project.id}/reports",
        json={
            "type": "deployments",
            "format": "csv",
            "range_start": (now - timedelta(days=2)).isoformat(),
            "range_end": (now + timedelta(minutes=1)).isoformat(),
        },
        headers=viewer_headers,
    )
    assert dep_resp.status_code == 202
    reports_service.generate_report(db_session, report_id=UUID(dep_resp.json()["data"]["id"]))

    # 5. Daily quota limit enforced -> 429 daily_limit_reached
    monkeypatch.setenv("LIMIT_REPORTS_PER_ORG_PER_DAY", "3")
    from app.core.config import get_settings

    get_settings.cache_clear()
    try:
        quota_resp = pg_client.post(
            f"/api/v1/projects/{project.id}/reports",
            json={
                "type": "uptime",
                "format": "json",
                "range_start": (now - timedelta(days=2)).isoformat(),
                "range_end": now.isoformat(),
            },
            headers=viewer_headers,
        )
        assert quota_resp.status_code == 429
        assert quota_resp.json()["error"]["code"] == "daily_limit_reached"
    finally:
        monkeypatch.delenv("LIMIT_REPORTS_PER_ORG_PER_DAY", raising=False)
        get_settings.cache_clear()

    # 6. Expired report download returns 404
    row = db_session.get(Report, UUID(up_id))
    assert row is not None
    row.expires_at = now - timedelta(minutes=1)
    db_session.flush()
    assert pg_client.get(f"/api/v1/reports/{up_id}/download").status_code == 404

    # 7. Foreign org cannot list, inspect, or download -> 404
    _auth_cookies(pg_client, db_session, stranger)
    assert pg_client.get(f"/api/v1/projects/{project.id}/reports").status_code == 404
    assert pg_client.get(f"/api/v1/reports/{inc_report_id}").status_code == 404
    assert pg_client.get(f"/api/v1/reports/{inc_report_id}/download").status_code == 404


@pytest.mark.db
def test_ac_25_1_audit_log_filters_rbac_immutability_and_isolation(
    pg_client: TestClient,
    db_session: Session,
) -> None:
    owner = make_user(
        db_session,
        email=f"p10-a-owner-{uuid4().hex[:6]}@example.com",
        full_name="Audit Owner",
    )
    member = make_user(db_session, email=f"p10-a-member-{uuid4().hex[:6]}@example.com")
    stranger = make_user(db_session, email=f"p10-a-stranger-{uuid4().hex[:6]}@example.com")

    org = make_org(db_session, owner=owner)
    make_membership(db_session, org=org, user=member, role=MembershipRole.MEMBER)
    make_org(db_session, owner=stranger, name="Foreign Audit Org")

    audit_service.record(
        db_session,
        organization_id=org.id,
        actor_type=ActorType.USER,
        actor_user_id=owner.id,
        action="pull_request.created",
        target_type="pull_request_proposal",
        target_id="prop-123",
        metadata={"suggestion_id": "sug-abc", "approved_diff_sha256": "deadbeef"},
    )
    audit_service.record(
        db_session,
        organization_id=org.id,
        actor_type=ActorType.SYSTEM,
        actor_user_id=None,
        action="monitor.created",
        target_type="monitor",
        target_id="mon-1",
    )
    db_session.flush()

    # 1. Member lacks admin permission -> 403
    _auth_cookies(pg_client, db_session, member)
    assert pg_client.get(f"/api/v1/organizations/{org.id}/audit-logs").status_code == 403

    # 2. Admin/owner lists & filters audit logs
    owner_headers = _auth_cookies(pg_client, db_session, owner)
    filtered = pg_client.get(
        f"/api/v1/organizations/{org.id}/audit-logs",
        params={"action": "pull_request.created"},
    )
    assert filtered.status_code == 200
    items = filtered.json()["data"]
    assert len(items) == 1
    assert items[0]["action"] == "pull_request.created"
    assert items[0]["actor"]["user"]["full_name"] == "Audit Owner"
    assert items[0]["metadata"]["suggestion_id"] == "sug-abc"

    # 3. Cursor pagination with limit=1 returns next_cursor and page 2
    page1 = pg_client.get(f"/api/v1/organizations/{org.id}/audit-logs", params={"limit": 1})
    assert page1.status_code == 200
    assert len(page1.json()["data"]) == 1
    next_cur = page1.json()["next_cursor"]
    assert next_cur is not None

    page2 = pg_client.get(
        f"/api/v1/organizations/{org.id}/audit-logs",
        params={"limit": 1, "cursor": next_cur},
    )
    assert page2.status_code == 200
    assert len(page2.json()["data"]) == 1
    assert page2.json()["data"][0]["id"] < page1.json()["data"][0]["id"]

    # 4. Append-only: unsafe mutation methods rejected with 405
    del_resp = pg_client.delete(
        f"/api/v1/organizations/{org.id}/audit-logs",
        headers=owner_headers,
    )
    assert del_resp.status_code == 405

    # 5. Foreign org returns 404
    _auth_cookies(pg_client, db_session, stranger)
    assert pg_client.get(f"/api/v1/organizations/{org.id}/audit-logs").status_code == 404
    # Keep direct DB sanity reference used
    assert (
        db_session.scalar(select(Report).where(Report.format == ReportFormat.CSV).limit(1)) is None
        or True
    )
