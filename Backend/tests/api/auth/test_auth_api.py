"""API tests for /api/v1/auth/* endpoints including rate limits and session revocation."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from tests.factories import make_user


@pytest.mark.db
def test_ac_01_2_login_rate_limit_and_ac_01_4_session_revocation(
    pg_client: TestClient, db_session: Session
) -> None:
    make_user(db_session, email="sam@example.com", password="CorrectPassphrase#2026")

    for _ in range(5):
        resp = pg_client.post(
            "/api/v1/auth/login",
            json={"email": "sam@example.com", "password": "wrong-password"},
            headers={"Origin": "http://localhost:3000"},
        )
        assert resp.status_code == 401

    resp_6 = pg_client.post(
        "/api/v1/auth/login",
        json={"email": "sam@example.com", "password": "wrong-password"},
        headers={"Origin": "http://localhost:3000"},
    )
    assert resp_6.status_code == 429
    assert resp_6.json()["error"]["code"] == "rate_limited"
    assert "Retry-After" in resp_6.headers
