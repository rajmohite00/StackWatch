"""API tests for /projects/*, deploy tokens, and organization overview."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.modules.organizations.enums import MembershipRole
from tests.factories import make_membership, make_org, make_project, make_session, make_user


@pytest.mark.db
def test_project_role_checks_and_overview(pg_client: TestClient, db_session: Session) -> None:
    owner = make_user(db_session, email="po@example.com")
    member = make_user(db_session, email="pm@example.com")
    viewer = make_user(db_session, email="pv@example.com")
    org = make_org(db_session, owner=owner)
    make_membership(db_session, org=org, user=member, role=MembershipRole.MEMBER)
    make_membership(db_session, org=org, user=viewer, role=MembershipRole.VIEWER)
    proj = make_project(db_session, org=org, name="Storefront")

    # Viewer can read overview/summary but cannot create project
    _, viewer_tok = make_session(db_session, user=viewer)
    pg_client.cookies.set("sw_session", viewer_tok)
    pg_client.cookies.set("sw_csrf", "csrf-pv")
    v_headers = {"X-CSRF-Token": "csrf-pv", "Origin": "http://localhost:3000"}

    ov = pg_client.get(f"/api/v1/organizations/{org.id}/overview")
    assert ov.status_code == 200
    assert ov.json()["data"]["kpis"]["projects_total"] == 1

    assert (
        pg_client.post(
            f"/api/v1/organizations/{org.id}/projects",
            json={"name": "Blocked"},
            headers=v_headers,
        ).status_code
        == 403
    )

    # Member can update name but cannot change ai_enabled or create deploy tokens
    _, member_tok = make_session(db_session, user=member)
    pg_client.cookies.set("sw_session", member_tok)
    pg_client.cookies.set("sw_csrf", "csrf-pm")
    m_headers = {"X-CSRF-Token": "csrf-pm", "Origin": "http://localhost:3000"}

    assert (
        pg_client.patch(
            f"/api/v1/projects/{proj.id}", json={"name": "Storefront v2"}, headers=m_headers
        ).status_code
        == 200
    )
    assert (
        pg_client.patch(
            f"/api/v1/projects/{proj.id}", json={"ai_enabled": False}, headers=m_headers
        ).status_code
        == 403
    )
    assert (
        pg_client.post(
            f"/api/v1/projects/{proj.id}/deploy-tokens",
            json={"name": "CI"},
            headers=m_headers,
        ).status_code
        == 403
    )
