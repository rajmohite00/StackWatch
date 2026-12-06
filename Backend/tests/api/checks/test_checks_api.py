"""API tests for /monitors/{id}/checks and /metrics."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from tests.factories import make_monitor, make_org, make_project, make_session, make_user


@pytest.mark.db
def test_monitor_checks_and_metrics_endpoints(pg_client: TestClient, db_session: Session) -> None:
    owner = make_user(db_session, email="chkapi@example.com")
    org = make_org(db_session, owner=owner)
    proj = make_project(db_session, org=org)
    mon = make_monitor(db_session, project=proj)
    _, tok = make_session(db_session, user=owner)
    pg_client.cookies.set("sw_session", tok)

    checks_resp = pg_client.get(f"/api/v1/monitors/{mon.id}/checks")
    assert checks_resp.status_code == 200
    assert checks_resp.json()["data"] == []

    metrics_resp = pg_client.get(f"/api/v1/monitors/{mon.id}/metrics?range=24h")
    assert metrics_resp.status_code == 200
    assert metrics_resp.json()["data"]["bucket_seconds"] == 300
