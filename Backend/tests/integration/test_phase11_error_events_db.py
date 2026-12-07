"""PostgreSQL-backed integration tests for Phase 11.5 error-event ingestion & AI evidence."""

from __future__ import annotations

from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import activate_app_role, set_rls_context
from app.core.time import utcnow
from app.modules.ai.evidence import build_evidence_bundle
from app.modules.error_events.models import ErrorEvent
from tests.factories import (
    make_deploy_token,
    make_incident,
    make_monitor,
    make_org,
    make_project,
    make_user,
)


@pytest.mark.db
def test_ac_27_1_error_event_ingestion_redaction_rls_and_ai_evidence(
    pg_client: TestClient,
    db_session: Session,
) -> None:
    password = "StrongPassphrase#2026"
    user_a = make_user(db_session, email=f"err-a-{uuid4().hex[:6]}@example.com", password=password)
    org_a = make_org(db_session, owner=user_a, name="Error Events Org A")
    proj_a = make_project(db_session, org=org_a, name="Checkout API")
    mon_a = make_monitor(db_session, project=proj_a, name="Checkout Health")
    inc_a = make_incident(db_session, project=proj_a, monitor=mon_a, title="Checkout HTTP 500")
    _tok_row, raw_token = make_deploy_token(db_session, project=proj_a, created_by=user_a)

    user_b = make_user(db_session, email=f"err-b-{uuid4().hex[:6]}@example.com", password=password)
    org_b = make_org(db_session, owner=user_b, name="Error Events Org B")
    make_project(db_session, org=org_b, name="Other Project")
    db_session.flush()

    # 1. Missing or invalid Bearer token fails with 401.
    no_auth = pg_client.post(
        "/api/v1/ingest/error-events",
        json={"exception_type": "RuntimeError", "message": "Boom"},
    )
    assert no_auth.status_code == 401

    bad_auth = pg_client.post(
        "/api/v1/ingest/error-events",
        json={"exception_type": "RuntimeError", "message": "Boom"},
        headers={"Authorization": "Bearer swd_deadbeef_wrongsecret"},
    )
    assert bad_auth.status_code == 401

    # 2. Valid deploy token ingests error event and strips secrets/PII before storage.
    raw_secret = "ghp_1234567890abcdef1234567890abcdef"
    ingest_resp = pg_client.post(
        "/api/v1/ingest/error-events",
        json={
            "exception_type": "PoolTimeoutError",
            "message": f"DB connect failed for user@example.com using token={raw_secret}",
            "stacktrace": (
                "Traceback (most recent call last):\n"
                '  File "src/db/pool.py", line 42, in get_conn\n'
                f'    auth="Bearer {raw_secret}"\n'
                "PoolTimeoutError: timed out"
            ),
            "frames": [
                {
                    "filename": "src/db/pool.py",
                    "function": "get_conn",
                    "lineno": 42,
                    "context_line": f"secret_key={raw_secret}",
                }
            ],
            "request_path": "/api/checkout?api_key=supersecret123",
            "tags": {"authorization": raw_secret, "region": "us-east-1"},
            "occurred_at": utcnow().isoformat(),
        },
        headers={"Authorization": f"Bearer {raw_token}"},
    )
    assert ingest_resp.status_code == 201
    edata = ingest_resp.json()["data"]
    assert edata["project_id"] == str(proj_a.id)
    assert raw_secret not in ingest_resp.text
    assert "user@example.com" not in edata["message"]
    assert "supersecret123" not in (edata["request_path"] or "")
    assert edata["tags"]["region"] == "us-east-1"

    # 3. Authenticated org A viewer lists error events; org B gets 404.
    login_a = pg_client.post(
        "/api/v1/auth/login",
        json={"email": user_a.email, "password": password},
        headers={"Origin": "http://localhost:3000"},
    )
    assert login_a.status_code == 200
    list_a = pg_client.get(f"/api/v1/projects/{proj_a.id}/error-events")
    assert list_a.status_code == 200
    assert len(list_a.json()["data"]) == 1

    login_b = pg_client.post(
        "/api/v1/auth/login",
        json={"email": user_b.email, "password": password},
        headers={"Origin": "http://localhost:3000"},
    )
    assert login_b.status_code == 200
    list_b = pg_client.get(f"/api/v1/projects/{proj_a.id}/error-events")
    assert list_b.status_code == 404

    # 4. AI evidence bundle automatically includes redacted error_events item.
    bundle = build_evidence_bundle(db_session, incident_id=inc_a.id, use_source_code=False)
    err_items = [item for item in bundle.items if item.kind == "error_events"]
    assert len(err_items) == 1
    assert err_items[0].data["events"][0]["exception_type"] == "PoolTimeoutError"
    assert raw_secret not in str(err_items[0].data)

    # 5. PostgreSQL RLS blocks unscoped reads under stackwatch_app.
    activate_app_role(db_session)
    set_rls_context(db_session)
    assert (
        db_session.scalars(select(ErrorEvent).where(ErrorEvent.project_id == proj_a.id)).all() == []
    )
    set_rls_context(db_session, organization_id=org_a.id)
    assert (
        len(db_session.scalars(select(ErrorEvent).where(ErrorEvent.project_id == proj_a.id)).all())
        == 1
    )
