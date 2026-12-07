"""PostgreSQL-backed integration tests for Phase 11.7 maintenance windows (AC-28.1)."""

from __future__ import annotations

from datetime import timedelta
from unittest.mock import patch
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.time import utcnow
from app.modules.checks.enums import CheckErrorKind
from app.modules.checks.models import CheckResult
from app.modules.checks.service import ExecutedCheck, rollup_hour, run_check
from app.modules.monitors.enums import MonitorState
from app.modules.monitors.models import Monitor
from app.modules.reports import service as reports_service
from app.workers.maintenance import manage_check_partitions
from tests.factories import make_org, make_project, make_user


def _outcome(*, latency_ms: int, success: bool, status_code: int) -> ExecutedCheck:
    return ExecutedCheck(
        checked_at=utcnow(),
        success=success,
        status_code=status_code,
        response_time_ms=latency_ms,
        dns_ms=10,
        connect_ms=15,
        tls_ms=20,
        ttfb_ms=max(latency_ms - 45, 5),
        response_size_bytes=512,
        resolved_ip="93.184.216.34",
        error_kind=None if success else CheckErrorKind.HTTP_STATUS,
        error_message=None if success else f"HTTP {status_code}",
        assertion_failures=None,
        response_snippet=None,
    )


@pytest.mark.db
def test_ac_28_1_maintenance_windows_exclude_checks_from_uptime_and_alerts(
    pg_client: TestClient,
    db_session: Session,
) -> None:
    password = "StrongPassphrase#2026"
    owner = make_user(db_session, email=f"maint-{uuid4().hex[:6]}@example.com", password=password)
    other_owner = make_user(
        db_session, email=f"maint-other-{uuid4().hex[:6]}@example.com", password=password
    )
    org = make_org(db_session, owner=owner, name="Maintenance Org")
    make_org(db_session, owner=other_owner, name="Other Org")
    proj = make_project(db_session, org=org, name="Payments Core")
    manage_check_partitions(db_session)
    db_session.flush()

    login_resp = pg_client.post(
        "/api/v1/auth/login",
        json={"email": owner.email, "password": password},
        headers={"Origin": "http://localhost:3000"},
    )
    assert login_resp.status_code == 200
    headers = {
        "X-CSRF-Token": pg_client.cookies.get("sw_csrf") or "",
        "Origin": "http://localhost:3000",
    }

    create_mon = pg_client.post(
        f"/api/v1/projects/{proj.id}/monitors",
        json={
            "name": "Checkout API",
            "type": "http",
            "url": "https://example.com/checkout",
            "failure_threshold": 1,
            "regions": ["us-east"],
        },
        headers=headers,
    )
    assert create_mon.status_code == 201
    mon_id = UUID(create_mon.json()["data"]["id"])

    now = utcnow()
    # 1. Invalid time bounds fail with 422.
    bad_win = pg_client.post(
        f"/api/v1/projects/{proj.id}/maintenance-windows",
        json={
            "title": "Bad window",
            "starts_at": (now + timedelta(hours=1)).isoformat(),
            "ends_at": now.isoformat(),
        },
        headers=headers,
    )
    assert bad_win.status_code == 422

    # 2. Schedule an active maintenance window scoped to Checkout API.
    create_win = pg_client.post(
        f"/api/v1/projects/{proj.id}/maintenance-windows",
        json={
            "title": "PostgreSQL upgrade",
            "reason": "Scheduled maintenance",
            "starts_at": (now - timedelta(minutes=10)).isoformat(),
            "ends_at": (now + timedelta(minutes=30)).isoformat(),
            "monitor_ids": [str(mon_id)],
        },
        headers=headers,
    )
    assert create_win.status_code == 201
    win_data = create_win.json()["data"]
    assert win_data["active"] is True
    win_id = win_data["id"]

    list_wins = pg_client.get(f"/api/v1/projects/{proj.id}/maintenance-windows")
    assert list_wins.status_code == 200
    assert [w["id"] for w in list_wins.json()["data"]] == [win_id]

    # 3. Failing check during active window marks in_maintenance=True and suppresses alerts.
    with (
        patch.object(db_session, "commit", side_effect=db_session.flush),
        patch(
            "app.modules.checks.service.execute_http_check",
            return_value=_outcome(latency_ms=150, success=False, status_code=503),
        ),
        patch("app.modules.incidents.service.open_or_update") as open_incident_mock,
    ):
        run_check(db_session, mon_id, now, attempt=1, region="us-east")

    assert open_incident_mock.called is False
    monitor = db_session.get(Monitor, mon_id)
    assert monitor is not None
    assert monitor.current_state == MonitorState.UNKNOWN
    assert monitor.consecutive_failures == 0

    maint_row = db_session.scalar(
        select(CheckResult)
        .where(CheckResult.monitor_id == mon_id)
        .order_by(CheckResult.checked_at.desc())
        .limit(1)
    )
    assert maint_row is not None
    assert maint_row.in_maintenance is True
    assert maint_row.success is False

    # Check history API surfaces in_maintenance flag.
    checks_resp = pg_client.get(f"/api/v1/monitors/{mon_id}/checks")
    assert checks_resp.status_code == 200
    assert checks_resp.json()["data"][0]["in_maintenance"] is True

    # No open incidents exist in the project.
    inc_resp = pg_client.get(f"/api/v1/projects/{proj.id}/incidents")
    assert inc_resp.status_code == 200
    assert inc_resp.json()["data"] == []

    # 4. Delete window and run a passing check outside maintenance.
    del_resp = pg_client.delete(
        f"/api/v1/projects/{proj.id}/maintenance-windows/{win_id}",
        headers=headers,
    )
    assert del_resp.status_code == 204

    with (
        patch.object(db_session, "commit", side_effect=db_session.flush),
        patch(
            "app.modules.checks.service.execute_http_check",
            return_value=_outcome(latency_ms=95, success=True, status_code=200),
        ),
    ):
        run_check(db_session, mon_id, utcnow(), attempt=1, region="us-east")

    # 5. Metrics, summary, hourly rollups, and uptime reports exclude maintenance checks.
    metrics_resp = pg_client.get(f"/api/v1/monitors/{mon_id}/metrics?range=24h")
    assert metrics_resp.status_code == 200
    assert metrics_resp.json()["data"]["uptime_pct"] == 100.0

    summary_resp = pg_client.get(f"/api/v1/projects/{proj.id}/summary")
    assert summary_resp.status_code == 200
    assert summary_resp.json()["data"]["uptime"]["h24"] == 100.0

    with patch.object(db_session, "commit", side_effect=db_session.flush):
        rollup_hour(db_session, target_hour=now.replace(minute=0, second=0, microsecond=0))

    rep_resp = pg_client.post(
        f"/api/v1/projects/{proj.id}/reports",
        json={
            "type": "uptime",
            "format": "csv",
            "range_start": (now - timedelta(hours=1)).isoformat(),
            "range_end": (now + timedelta(hours=1)).isoformat(),
        },
        headers=headers,
    )
    assert rep_resp.status_code == 202
    rep_id = UUID(rep_resp.json()["data"]["id"])
    report = reports_service.generate_report(db_session, report_id=rep_id)
    assert report.content is not None
    assert "100.0" in report.content.decode("utf-8")

    # 6. Cross-organization user gets 404.
    other_login = pg_client.post(
        "/api/v1/auth/login",
        json={"email": other_owner.email, "password": password},
        headers={"Origin": "http://localhost:3000"},
    )
    assert other_login.status_code == 200
    cross_get = pg_client.get(f"/api/v1/projects/{proj.id}/maintenance-windows")
    assert cross_get.status_code == 404
