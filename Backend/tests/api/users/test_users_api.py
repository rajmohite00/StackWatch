"""API tests for /api/v1/users/* endpoints."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from tests.factories import make_session, make_user


@pytest.mark.db
def test_users_me_profile_and_sessions(pg_client: TestClient, db_session: Session) -> None:
    user = make_user(db_session, email="u@example.com", full_name="Old Name")
    _, token = make_session(db_session, user=user)
    pg_client.cookies.set("sw_session", token)
    pg_client.cookies.set("sw_csrf", "csrf-u")

    resp = pg_client.patch(
        "/api/v1/users/me",
        json={"full_name": "New Name"},
        headers={"X-CSRF-Token": "csrf-u", "Origin": "http://localhost:3000"},
    )
    assert resp.status_code == 200
    assert resp.json()["data"]["full_name"] == "New Name"

    sessions = pg_client.get("/api/v1/users/me/sessions")
    assert sessions.status_code == 200
    assert len(sessions.json()["data"]) == 1
    assert sessions.json()["data"][0]["current"] is True
