"""PostgreSQL-backed integration tests for Phase 11.9 server-side PDF reports (AC-30.1)."""

from __future__ import annotations

from datetime import timedelta
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.time import utcnow
from app.modules.checks.models import CheckResult
from app.modules.reports import service as reports_service
from app.modules.reports.enums import ReportJobStatus
from app.workers.maintenance import manage_check_partitions
from tests.factories import make_monitor, make_org, make_project, make_user


@pytest.mark.db
def test_ac_30_1_server_side_pdf_report_generation_and_download(
    pg_client: TestClient,
    db_session: Session,
) -> None:
    password = "StrongPassphrase#2026"
    owner = make_user(db_session, email=f"pdf-{uuid4().hex[:6]}@example.com", password=password)
    other_owner = make_user(
        db_session, email=f"pdf-other-{uuid4().hex[:6]}@example.com", password=password
    )
    org = make_org(db_session, owner=owner, name="PDF Reports Org")
    make_org(db_session, owner=other_owner, name="Other Org")
    proj = make_project(db_session, org=org, name="Checkout Service")
    mon = make_monitor(db_session, project=proj, name="API Edge", url="https://example.com/health")
    manage_check_partitions(db_session)
    db_session.flush()

    now = utcnow()
    for offset_min in (5, 10, 15):
        ts = now - timedelta(minutes=offset_min)
        db_session.add(
            CheckResult(
                checked_at=ts,
                monitor_id=mon.id,
                organization_id=org.id,
                scheduled_at=ts,
                region="us-east",
                attempt=1,
                success=True,
                status_code=200,
                response_time_ms=110,
            )
        )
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

    create_resp = pg_client.post(
        f"/api/v1/projects/{proj.id}/reports",
        json={
            "type": "uptime",
            "format": "pdf",
            "range_start": (now - timedelta(hours=1)).isoformat(),
            "range_end": (now + timedelta(minutes=5)).isoformat(),
        },
        headers=headers,
    )
    assert create_resp.status_code == 202
    report_data = create_resp.json()["data"]
    assert report_data["format"] == "pdf"
    report_id = UUID(report_data["id"])

    generated = reports_service.generate_report(db_session, report_id=report_id)
    assert generated.status == ReportJobStatus.COMPLETED
    assert generated.content_type == "application/pdf"
    assert generated.size_bytes is not None and generated.size_bytes > 200

    download_resp = pg_client.get(f"/api/v1/reports/{report_id}/download")
    assert download_resp.status_code == 200
    assert download_resp.headers["content-type"] == "application/pdf"
    assert download_resp.headers["x-content-type-options"] == "nosniff"
    assert '.pdf"' in download_resp.headers["content-disposition"]
    assert download_resp.content.startswith(b"%PDF-1.4\n")
    assert download_resp.content.endswith(b"%%EOF\n")
    assert b"Checkout Service" in download_resp.content
    assert b"API Edge" in download_resp.content

    # Cross-organization isolation: other tenant receives 404.
    other_login = pg_client.post(
        "/api/v1/auth/login",
        json={"email": other_owner.email, "password": password},
        headers={"Origin": "http://localhost:3000"},
    )
    assert other_login.status_code == 200
    cross_dl = pg_client.get(f"/api/v1/reports/{report_id}/download")
    assert cross_dl.status_code == 404
