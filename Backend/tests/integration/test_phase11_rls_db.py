"""PostgreSQL Row-Level Security (Phase 11.2) defense-in-depth integration tests."""

from __future__ import annotations

from collections.abc import Generator
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select, text, update
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.db import activate_app_role, get_db, set_rls_context
from app.main import create_app
from app.modules.audit.enums import ActorType
from app.modules.audit.models import AuditLog
from app.modules.incidents.models import Incident, IncidentEvent
from app.modules.monitors.models import Monitor
from app.modules.organizations.models import Membership, Organization
from app.modules.projects.models import Project
from tests.conftest import FakeRedis
from tests.factories import make_incident, make_monitor, make_org, make_project, make_user


def _rls_client(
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
def test_ac_24_3_rls_blocks_unscoped_reads_and_cross_tenant_writes(
    db_session: Session,
) -> None:
    user_a = make_user(db_session, email=f"rls-a-{uuid4().hex[:6]}@example.com")
    org_a = make_org(db_session, owner=user_a, name="Org Alpha")
    proj_a = make_project(db_session, org=org_a, name="Proj Alpha")
    mon_a = make_monitor(db_session, project=proj_a, name="Monitor Alpha")
    inc_a = make_incident(db_session, project=proj_a, monitor=mon_a, title="Incident Alpha")
    db_session.add(
        IncidentEvent(
            incident_id=inc_a.id,
            kind="opened",
            actor_user_id=user_a.id,
            data={"origin": "alpha"},
        )
    )
    db_session.add(
        AuditLog(
            organization_id=org_a.id,
            actor_type=ActorType.USER,
            actor_user_id=user_a.id,
            action="monitor.created",
            metadata_={},
        )
    )

    user_b = make_user(db_session, email=f"rls-b-{uuid4().hex[:6]}@example.com")
    org_b = make_org(db_session, owner=user_b, name="Org Beta")
    proj_b = make_project(db_session, org=org_b, name="Proj Beta")
    mon_b = make_monitor(db_session, project=proj_b, name="Monitor Beta")
    inc_b = make_incident(db_session, project=proj_b, monitor=mon_b, title="Incident Beta")
    db_session.add(
        IncidentEvent(
            incident_id=inc_b.id,
            kind="opened",
            actor_user_id=user_b.id,
            data={"origin": "beta"},
        )
    )
    db_session.add(
        AuditLog(
            organization_id=org_b.id,
            actor_type=ActorType.USER,
            actor_user_id=user_b.id,
            action="monitor.created",
            metadata_={},
        )
    )
    db_session.flush()
    org_a_id, org_b_id = org_a.id, org_b.id
    proj_a_id, proj_b_id = proj_a.id, proj_b.id
    mon_a_id, mon_b_id = mon_a.id, mon_b.id
    inc_a_id, inc_b_id = inc_a.id, inc_b.id
    user_a_id = user_a.id
    db_session.expire_all()

    activate_app_role(db_session)
    set_rls_context(db_session)
    current_role = db_session.execute(text("SELECT current_user")).scalar_one()
    assert current_role == "stackwatch_app"

    # 1. Unscoped context sees zero rows across all tenant-scoped tables.
    assert (
        db_session.scalars(
            select(Organization).where(Organization.id.in_([org_a_id, org_b_id]))
        ).all()
        == []
    )
    assert (
        db_session.scalars(
            select(Membership).where(Membership.organization_id.in_([org_a_id, org_b_id]))
        ).all()
        == []
    )
    assert (
        db_session.scalars(select(Project).where(Project.id.in_([proj_a_id, proj_b_id]))).all()
        == []
    )
    assert (
        db_session.scalars(select(Monitor).where(Monitor.id.in_([mon_a_id, mon_b_id]))).all() == []
    )
    assert (
        db_session.scalars(select(Incident).where(Incident.id.in_([inc_a_id, inc_b_id]))).all()
        == []
    )
    assert (
        db_session.scalars(
            select(IncidentEvent).where(IncidentEvent.incident_id.in_([inc_a_id, inc_b_id]))
        ).all()
        == []
    )
    assert (
        db_session.scalars(
            select(AuditLog).where(AuditLog.organization_id.in_([org_a_id, org_b_id]))
        ).all()
        == []
    )

    # 2. Scoped to org_a: reads return only org_a rows; writes targeting org_b are blocked.
    set_rls_context(db_session, organization_id=org_a_id)
    assert [
        p.id
        for p in db_session.scalars(
            select(Project).where(Project.id.in_([proj_a_id, proj_b_id]))
        ).all()
    ] == [proj_a_id]
    assert [
        m.id
        for m in db_session.scalars(
            select(Monitor).where(Monitor.id.in_([mon_a_id, mon_b_id]))
        ).all()
    ] == [mon_a_id]
    assert [
        i.id
        for i in db_session.scalars(
            select(Incident).where(Incident.id.in_([inc_a_id, inc_b_id]))
        ).all()
    ] == [inc_a_id]
    assert [
        e.incident_id
        for e in db_session.scalars(
            select(IncidentEvent).where(IncidentEvent.incident_id.in_([inc_a_id, inc_b_id]))
        ).all()
    ] == [inc_a_id]
    assert [
        a.organization_id
        for a in db_session.scalars(
            select(AuditLog).where(AuditLog.organization_id.in_([org_a_id, org_b_id]))
        ).all()
    ] == [org_a_id]

    with pytest.raises(ProgrammingError), db_session.begin_nested():
        db_session.add(
            Project(
                organization_id=org_b_id,
                name="Cross Tenant Insert",
                slug=f"cross-{uuid4().hex[:6]}",
                environment="production",
            )
        )
        db_session.flush()

    updated_foreign_ids = db_session.scalars(
        update(Project)
        .where(Project.id == proj_b_id)
        .values(name="Tampered Beta")
        .returning(Project.id)
    ).all()
    assert updated_foreign_ids == []

    with pytest.raises(ProgrammingError), db_session.begin_nested():
        db_session.execute(
            update(Project).where(Project.id == proj_a_id).values(organization_id=org_b_id)
        )

    # 3. Scoped to user_a (org_id unset): sees only orgs/projects belonging to user_a.
    set_rls_context(db_session, user_id=user_a_id)
    assert [
        o.id
        for o in db_session.scalars(
            select(Organization).where(Organization.id.in_([org_a_id, org_b_id]))
        ).all()
    ] == [org_a_id]
    assert [
        p.id
        for p in db_session.scalars(
            select(Project).where(Project.id.in_([proj_a_id, proj_b_id]))
        ).all()
    ] == [proj_a_id]

    # 4. Explicit bypass context restores cross-tenant visibility for maintenance jobs.
    set_rls_context(db_session, bypass=True)
    visible_projects = {
        p.id
        for p in db_session.scalars(
            select(Project).where(Project.id.in_([proj_a_id, proj_b_id]))
        ).all()
    }
    assert visible_projects == {proj_a_id, proj_b_id}


@pytest.mark.db
def test_audit_logs_append_only_under_app_role(db_session: Session) -> None:
    user = make_user(db_session, email=f"rls-audit-{uuid4().hex[:6]}@example.com")
    org = make_org(db_session, owner=user, name="Audit RLS Org")
    entry = AuditLog(
        organization_id=org.id,
        actor_type=ActorType.USER,
        actor_user_id=user.id,
        action="organization.created",
        metadata_={},
    )
    db_session.add(entry)
    db_session.flush()

    activate_app_role(db_session)
    set_rls_context(db_session, organization_id=org.id, user_id=user.id)

    appended = AuditLog(
        organization_id=org.id,
        actor_type=ActorType.USER,
        actor_user_id=user.id,
        action="project.created",
        metadata_={"source": "rls-test"},
    )
    db_session.add(appended)
    db_session.flush()

    rows = db_session.scalars(select(AuditLog).where(AuditLog.organization_id == org.id)).all()
    assert len(rows) == 2

    with pytest.raises(ProgrammingError), db_session.begin_nested():
        db_session.execute(
            update(AuditLog).where(AuditLog.id == entry.id).values(action="tampered")
        )

    with pytest.raises(ProgrammingError), db_session.begin_nested():
        db_session.execute(delete(AuditLog).where(AuditLog.id == entry.id))


@pytest.mark.db
def test_api_requests_succeed_and_isolate_under_stackwatch_app_role(
    test_settings: Settings,
    fake_redis: FakeRedis,
    db_session: Session,
) -> None:
    password = "StrongPassphrase#2026"
    email_a = f"rls-api-a-{uuid4().hex[:6]}@example.com"
    email_b = f"rls-api-b-{uuid4().hex[:6]}@example.com"
    user_a = make_user(db_session, email=email_a, password=password)
    user_b = make_user(db_session, email=email_b, password=password)
    org_a = make_org(db_session, owner=user_a, name="API RLS Alpha")
    make_org(db_session, owner=user_b, name="API RLS Beta")
    db_session.flush()

    with _rls_client(test_settings, fake_redis, db_session) as client_a:
        login_a = client_a.post(
            "/api/v1/auth/login",
            json={"email": email_a, "password": password},
            headers={"Origin": "http://localhost:3000"},
        )
        assert login_a.status_code == 200
        headers_a = {
            "X-CSRF-Token": client_a.cookies.get("sw_csrf") or "",
            "Origin": "http://localhost:3000",
        }

        created_org = client_a.post(
            "/api/v1/organizations",
            json={
                "name": "Second RLS Workspace",
                "slug": f"rls-ws-{uuid4().hex[:6]}",
            },
            headers=headers_a,
        )
        assert created_org.status_code == 201

        created_proj = client_a.post(
            f"/api/v1/organizations/{org_a.id}/projects",
            json={"name": "RLS Protected API", "environment": "production"},
            headers=headers_a,
        )
        assert created_proj.status_code == 201
        project_id = created_proj.json()["data"]["id"]

        listed = client_a.get(f"/api/v1/organizations/{org_a.id}/projects")
        assert listed.status_code == 200
        assert any(item["id"] == project_id for item in listed.json()["data"])

    with _rls_client(test_settings, fake_redis, db_session) as client_b:
        login_b = client_b.post(
            "/api/v1/auth/login",
            json={"email": email_b, "password": password},
            headers={"Origin": "http://localhost:3000"},
        )
        assert login_b.status_code == 200

        foreign_org = client_b.get(f"/api/v1/organizations/{org_a.id}/projects")
        assert foreign_org.status_code == 404

        foreign_proj = client_b.get(f"/api/v1/projects/{project_id}")
        assert foreign_proj.status_code == 404
