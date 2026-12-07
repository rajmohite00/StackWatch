"""PostgreSQL-backed integration tests for Phase 11.6 multi-region check workers."""

from __future__ import annotations

from datetime import timedelta
from unittest.mock import patch
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.time import utcnow
from app.modules.checks.service import ExecutedCheck, dispatch_due_checks, run_check
from app.modules.monitors.models import Monitor
from app.workers.maintenance import manage_check_partitions
from tests.factories import make_org, make_project, make_user


def _outcome(*, latency_ms: int, success: bool = True, status_code: int = 200) -> ExecutedCheck:
    return ExecutedCheck(
        checked_at=utcnow(),
        success=success,
        status_code=status_code,
        response_time_ms=latency_ms,
        dns_ms=10,
        connect_ms=15,
        tls_ms=20,
        ttfb_ms=latency_ms - 45,
        response_size_bytes=512,
        resolved_ip="93.184.216.34",
        error_kind=None if success else None,
        error_message=None,
        assertion_failures=None,
        response_snippet=None,
    )


@pytest.mark.db
def test_ac_06_3_multi_region_monitor_dispatch_execution_and_filtering(
    pg_client: TestClient,
    db_session: Session,
) -> None:
    password = "StrongPassphrase#2026"
    owner = make_user(db_session, email=f"reg-{uuid4().hex[:6]}@example.com", password=password)
    org = make_org(db_session, owner=owner, name="Multi Region Org")
    proj = make_project(db_session, org=org, name="Global API")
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

    # 1. Invalid region fails with 422.
    bad_mon = pg_client.post(
        f"/api/v1/projects/{proj.id}/monitors",
        json={
            "name": "Bad Region Monitor",
            "type": "http",
            "url": "https://example.com/health",
            "regions": ["invalid-region"],
        },
        headers=headers,
    )
    assert bad_mon.status_code == 422

    # 2. Valid multi-region monitor saves both regions.
    create_mon = pg_client.post(
        f"/api/v1/projects/{proj.id}/monitors",
        json={
            "name": "Global Edge Health",
            "type": "http",
            "url": "https://example.com/health",
            "regions": ["us-east", "eu-west"],
        },
        headers=headers,
    )
    assert create_mon.status_code == 201
    mon_id = UUID(create_mon.json()["data"]["id"])
    assert create_mon.json()["data"]["regions"] == ["us-east", "eu-west"]

    # 3. dispatch_due_checks schedules one regional task per configured region.
    monitor = db_session.get(Monitor, mon_id)
    assert monitor is not None
    due_at = utcnow() - timedelta(seconds=5)
    monitor.next_check_at = due_at
    db_session.flush()

    dispatched_calls: list[tuple[str, list[object], str]] = []

    def _capture_task(name: str, *, args: list[object], queue: str) -> None:
        dispatched_calls.append((name, args, queue))

    with (
        patch.object(db_session, "commit", side_effect=db_session.flush),
        patch("app.modules.checks.service.celery_app.send_task", side_effect=_capture_task),
    ):
        dispatched_count = dispatch_due_checks(db_session)

    # Assert our monitor spawned tasks on both checks (us-east) and checks.eu-west queues.
    our_calls = [c for c in dispatched_calls if c[1][0] == str(mon_id)]
    assert len(our_calls) == 2
    assert {c[2] for c in our_calls} == {"checks", "checks.eu-west"}
    assert {c[1][3] for c in our_calls} == {"us-east", "eu-west"}
    assert dispatched_count >= 2

    # 4. Run checks across us-east and eu-west cleanly and verify per-region API filtering.
    with (
        patch.object(db_session, "commit", side_effect=db_session.flush),
        patch(
            "app.modules.checks.service.execute_http_check",
            side_effect=[_outcome(latency_ms=120), _outcome(latency_ms=240)],
        ),
    ):
        run_check(db_session, mon_id, due_at, attempt=1, region="us-east")
        run_check(db_session, mon_id, due_at, attempt=1, region="eu-west")

    eu_checks = pg_client.get(f"/api/v1/monitors/{mon_id}/checks?region=eu-west")
    assert eu_checks.status_code == 200
    eu_rows = eu_checks.json()["data"]
    assert len(eu_rows) == 1
    assert eu_rows[0]["region"] == "eu-west"
    assert eu_rows[0]["response_time_ms"] == 240

    us_metrics = pg_client.get(f"/api/v1/monitors/{mon_id}/metrics?range=24h&region=us-east")
    assert us_metrics.status_code == 200
    assert us_metrics.json()["data"]["uptime_pct"] == 100.0
    assert us_metrics.json()["data"]["points"][0]["avg_ms"] == 120

    regions_resp = pg_client.get(f"/api/v1/monitors/{mon_id}/regions")
    assert regions_resp.status_code == 200
    by_region = {item["region"]: item for item in regions_resp.json()["data"]}
    assert by_region["us-east"]["avg_response_ms_24h"] == 120
    assert by_region["eu-west"]["avg_response_ms_24h"] == 240
    assert by_region["us-east"]["uptime_24h"] == 100.0
    assert by_region["eu-west"]["uptime_24h"] == 100.0
