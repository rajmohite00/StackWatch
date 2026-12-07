"""PostgreSQL-backed integration & API tests for Phase 11.3 (Public status pages)."""

from __future__ import annotations

from collections.abc import Generator
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.db import activate_app_role, get_db, set_rls_context
from app.main import create_app
from app.modules.audit.models import AuditLog
from app.modules.organizations.enums import MembershipRole
from tests.conftest import FakeRedis
from tests.factories import (
    make_incident,
    make_membership,
    make_monitor,
    make_org,
    make_project,
    make_user,
)


def _anon_rls_client(
    test_settings: Settings,
    fake_redis: FakeRedis,
    db_session: Session,
) -> TestClient:
    app = create_app(test_settings)

    def _get_rls_db() -> Generator[Session, None, None]:
        activate_app_role(db_session)
        set_rls_context(db_session)
        yield db_session

    app.dependency_overrides[get_db] = _get_rls_db
    client = TestClient(app)
    client.app.state.redis = fake_redis  # type: ignore[attr-defined]
    return client


@pytest.mark.db
def test_ac_26_1_public_status_page_sanitized_access_and_rls(
    pg_client: TestClient,
    test_settings: Settings,
    fake_redis: FakeRedis,
    db_session: Session,
) -> None:
    password = "StrongPassphrase#2026"
    owner = make_user(
        db_session, email=f"status-owner-{uuid4().hex[:6]}@example.com", password=password
    )
    member = make_user(
        db_session, email=f"status-member-{uuid4().hex[:6]}@example.com", password=password
    )
    org = make_org(db_session, owner=owner, name="Status Org")
    make_membership(db_session, org=org, user=member, role=MembershipRole.MEMBER)
    project = make_project(db_session, org=org, name="Checkout Service")
    other_project = make_project(db_session, org=org, name="Billing Worker")
    monitor = make_monitor(
        db_session,
        project=project,
        name="Public API Gateway",
        url="https://internal.example.com/health?token=secret-token-xyz",
    )
    make_incident(db_session, project=project, monitor=monitor, title="Upstream Latency Spike")
    db_session.flush()

    slug = f"checkout-{uuid4().hex[:6]}"

    # 1. Unknown or disabled slug returns 404 for anonymous callers.
    with _anon_rls_client(test_settings, fake_redis, db_session) as anon:
        assert anon.get(f"/api/v1/public/status/{slug}").status_code == 404

    # 2. Non-admin member gets 403 when updating public status page fields.
    m_login = pg_client.post(
        "/api/v1/auth/login",
        json={"email": member.email, "password": password},
        headers={"Origin": "http://localhost:3000"},
    )
    assert m_login.status_code == 200
    m_headers = {
        "X-CSRF-Token": pg_client.cookies.get("sw_csrf") or "",
        "Origin": "http://localhost:3000",
    }
    forbidden_patch = pg_client.patch(
        f"/api/v1/projects/{project.id}",
        json={"public_status_enabled": True, "public_status_slug": slug},
        headers=m_headers,
    )
    assert forbidden_patch.status_code == 403

    # 3. Owner enables public status page and records audit log.
    pg_client.post("/api/v1/auth/logout", headers=m_headers)
    o_login = pg_client.post(
        "/api/v1/auth/login",
        json={"email": owner.email, "password": password},
        headers={"Origin": "http://localhost:3000"},
    )
    assert o_login.status_code == 200
    o_headers = {
        "X-CSRF-Token": pg_client.cookies.get("sw_csrf") or "",
        "Origin": "http://localhost:3000",
    }
    enabled_resp = pg_client.patch(
        f"/api/v1/projects/{project.id}",
        json={
            "public_status_enabled": True,
            "public_status_slug": slug,
            "public_status_title": "Acme Checkout Status",
            "public_status_description": "Live uptime & incident feed",
        },
        headers=o_headers,
    )
    assert enabled_resp.status_code == 200
    pdata = enabled_resp.json()["data"]
    assert pdata["public_status_enabled"] is True
    assert pdata["public_status_slug"] == slug
    assert pdata["public_status_title"] == "Acme Checkout Status"

    audit_row = db_session.scalar(
        select(AuditLog).where(
            AuditLog.organization_id == org.id,
            AuditLog.action == "project.public_status_updated",
        )
    )
    assert audit_row is not None

    # 4. Duplicate public slug on another project fails with 409 public_status_slug_taken.
    dup_resp = pg_client.patch(
        f"/api/v1/projects/{other_project.id}",
        json={"public_status_enabled": True, "public_status_slug": slug},
        headers=o_headers,
    )
    assert dup_resp.status_code == 409
    assert dup_resp.json()["error"]["code"] == "public_status_slug_taken"

    # 5. Anonymous GET under stackwatch_app RLS returns 200 sanitized status (no secrets/URLs).
    with _anon_rls_client(test_settings, fake_redis, db_session) as anon:
        public_resp = anon.get(f"/api/v1/public/status/{slug}")
        assert public_resp.status_code == 200
        body = public_resp.json()["data"]
        assert body["title"] == "Acme Checkout Status"
        assert body["description"] == "Live uptime & incident feed"
        assert len(body["uptime_days"]) == 90
        assert len(body["monitors"]) == 1
        assert body["monitors"][0]["name"] == "Public API Gateway"
        assert "url" not in body["monitors"][0]
        assert len(body["recent_incidents"]) == 1
        assert body["recent_incidents"][0]["title"] == "Upstream Latency Spike"
        assert "secret-token-xyz" not in public_resp.text

    # 6. Disabling reverts anonymous endpoint back to 404.
    disabled_resp = pg_client.patch(
        f"/api/v1/projects/{project.id}",
        json={"public_status_enabled": False},
        headers=o_headers,
    )
    assert disabled_resp.status_code == 200
    with _anon_rls_client(test_settings, fake_redis, db_session) as anon:
        assert anon.get(f"/api/v1/public/status/{slug}").status_code == 404
