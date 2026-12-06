"""API tests for /monitors/* endpoints (AC-06.1, unverified user, masked headers)."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from tests.factories import make_org, make_project, make_session, make_user


@pytest.mark.db
def test_ac_06_1_monitor_create_masks_headers_and_blocks_ssrf(
    pg_client: TestClient, db_session: Session
) -> None:
    owner = make_user(db_session, email="monapi@example.com", verified=True)
    org = make_org(db_session, owner=owner)
    proj = make_project(db_session, org=org)
    _, tok = make_session(db_session, user=owner)
    pg_client.cookies.set("sw_session", tok)
    pg_client.cookies.set("sw_csrf", "csrf-m")
    headers = {"X-CSRF-Token": "csrf-m", "Origin": "http://localhost:3000"}

    blocked = pg_client.post(
        f"/api/v1/projects/{proj.id}/monitors",
        json={"name": "Metadata", "url": "http://169.254.169.254/latest/meta-data"},
        headers=headers,
    )
    assert blocked.status_code == 422
    assert blocked.json()["error"]["code"] == "blocked_target"

    created = pg_client.post(
        f"/api/v1/projects/{proj.id}/monitors",
        json={
            "name": "API Health",
            "type": "api",
            "url": "https://api.example.com/health",
            "headers": [{"name": "Authorization", "value": "Bearer secret-val"}],
        },
        headers=headers,
    )
    assert created.status_code == 201
    data = created.json()["data"]
    assert data["headers"] == [{"name": "Authorization", "value": "••••••"}]
