"""API tests for /api/v1/organizations/* and role matrix checks."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.modules.organizations.enums import MembershipRole
from tests.factories import make_membership, make_org, make_session, make_user


@pytest.mark.db
def test_org_role_matrix(pg_client: TestClient, db_session: Session) -> None:
    owner = make_user(db_session, email="o@example.com")
    viewer = make_user(db_session, email="v@example.com")
    org = make_org(db_session, owner=owner, slug="acme-api")
    make_membership(db_session, org=org, user=viewer, role=MembershipRole.VIEWER)

    _, viewer_tok = make_session(db_session, user=viewer)
    pg_client.cookies.set("sw_session", viewer_tok)
    pg_client.cookies.set("sw_csrf", "csrf-v")

    assert pg_client.get(f"/api/v1/organizations/{org.id}").status_code == 200
    assert (
        pg_client.patch(
            f"/api/v1/organizations/{org.id}",
            json={"name": "Nope"},
            headers={"X-CSRF-Token": "csrf-v", "Origin": "http://localhost:3000"},
        ).status_code
        == 403
    )
