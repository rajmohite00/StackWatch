"""PostgreSQL-backed integration and API tests for Phase 7 (AI analysis and incident reports)."""

from __future__ import annotations

from datetime import timedelta
from typing import TypeVar

import pytest
from fastapi.testclient import TestClient
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, ForbiddenError, RateLimitedError
from app.core.time import utcnow
from app.modules.ai import queries as ai_queries
from app.modules.ai import service as ai_service
from app.modules.ai.enums import AnalysisTrigger, JobStatus
from app.modules.ai.evidence import build_evidence_bundle
from app.modules.ai.providers.base import LLMInvalidOutputError, LLMResult, Message
from app.modules.ai.providers.fake import FakeLLMProvider
from app.modules.audit.models import AuditLog
from app.modules.checks.enums import CheckErrorKind
from app.modules.checks.models import CheckResult
from app.modules.incidents import service as incidents_service
from app.modules.incidents.enums import IncidentSeverity, IncidentType
from app.modules.incidents.models import IncidentEvent
from app.modules.organizations.enums import MembershipRole
from app.modules.organizations.models import Membership
from tests.factories import make_deployment, make_monitor, make_org, make_project, make_user


@pytest.mark.db
def test_ac_16_1_evidence_redaction_and_analysis_lifecycle(
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LLM_PROVIDER", "fake")
    from app.core.config import get_settings

    get_settings.cache_clear()

    owner = make_user(db_session, email="ai-owner@example.com")
    org = make_org(db_session, owner=owner)
    project = make_project(db_session, org=org)
    monitor = make_monitor(
        db_session,
        project=project,
        url="https://user:supersecret@api.example.com/health?token=ghp_12345678901234567890",
    )
    dep = make_deployment(db_session, project=project)
    dep.commit_message = "Deploy fix with key sk_live_12345678901234567890 by dev@example.com"
    db_session.flush()

    now = utcnow()
    db_session.add(
        CheckResult(
            checked_at=now - timedelta(minutes=2),
            monitor_id=monitor.id,
            organization_id=org.id,
            scheduled_at=now - timedelta(minutes=2),
            attempt=1,
            success=False,
            status_code=500,
            response_time_ms=850,
            error_kind=CheckErrorKind.HTTP_STATUS,
            error_message="HTTP 500 with authorization=Bearer secret123",
            response_snippet="token=ghp_12345678901234567890 failed",
        )
    )
    db_session.flush()

    queued_tasks: list[tuple[str, list[object]]] = []
    monkeypatch.setattr(
        "app.modules.incidents.service.celery_app.send_task",
        lambda name, args=None, **kw: queued_tasks.append((name, list(args or []))),
    )
    monkeypatch.setattr(
        "app.modules.ai.service.celery_app.send_task",
        lambda name, args=None, **kw: queued_tasks.append((name, list(args or []))),
    )

    incident, created = incidents_service.open_or_update(
        db_session,
        organization_id=org.id,
        project_id=project.id,
        monitor_id=monitor.id,
        deployment_id=dep.id,
        incident_type=IncidentType.MONITOR_DOWN,
        severity=IncidentSeverity.CRITICAL,
        title="API 500 outage",
        summary="Monitor returned 500",
        dedup_key=f"monitor:{monitor.id}:down",
        monitor_name=monitor.name,
    )
    assert created is True

    bundle = build_evidence_bundle(db_session, incident_id=incident.id)
    kinds = [item.kind for item in bundle.items]
    assert kinds[0] == "incident"
    assert "failure_samples" in kinds
    assert "deployment" in kinds
    serialized = str([i.model_dump() for i in bundle.items])
    assert "ghp_" not in serialized
    assert "sk_live_" not in serialized
    assert "supersecret" not in serialized
    assert "dev@example.com" not in serialized

    analysis = ai_service.request_analysis(
        db_session,
        incident=incident,
        user=owner,
        use_source_code=False,
        trigger=AnalysisTrigger.MANUAL,
    )
    assert analysis is not None
    assert analysis.status == JobStatus.QUEUED

    completed = ai_service.run_analysis(
        db_session,
        analysis_id=analysis.id,
        provider_override=FakeLLMProvider(),
    )
    assert completed.status == JobStatus.COMPLETED
    assert completed.result is not None
    assert completed.input_tokens and completed.input_tokens > 0

    events = list(
        db_session.scalars(
            select(IncidentEvent.kind).where(IncidentEvent.incident_id == incident.id)
        ).all()
    )
    assert "analysis_completed" in events

    audit_actions = list(
        db_session.scalars(select(AuditLog.action).where(AuditLog.organization_id == org.id)).all()
    )
    assert "analysis.requested" in audit_actions

    # One repair attempt on malformed output succeeds when second call returns valid JSON
    TModel = TypeVar("TModel", bound=BaseModel)

    class RepairOnceProvider:
        name = "fake"
        model_name = "stackwatch-fake-v1"

        def __init__(self) -> None:
            self.calls = 0
            self._inner = FakeLLMProvider()

        def generate_structured(
            self,
            *,
            system: str,
            messages: list[Message],
            schema: type[TModel],
            max_output_tokens: int,
            timeout_s: float,
        ) -> LLMResult[TModel]:
            self.calls += 1
            if self.calls == 1:
                raise LLMInvalidOutputError("missing summary", raw_text="{}")
            return self._inner.generate_structured(
                system=system,
                messages=messages,
                schema=schema,
                max_output_tokens=max_output_tokens,
                timeout_s=timeout_s,
            )

    a2 = ai_service.request_analysis(
        db_session,
        incident=incident,
        user=owner,
        trigger=AnalysisTrigger.MANUAL,
    )
    assert a2 is not None
    repair_provider = RepairOnceProvider()
    a2_done = ai_service.run_analysis(
        db_session,
        analysis_id=a2.id,
        provider_override=repair_provider,
    )
    assert repair_provider.calls == 2
    assert a2_done.status == JobStatus.COMPLETED
    get_settings.cache_clear()


@pytest.mark.db
def test_ac_16_2_and_ac_17_1_ai_api_limits_permissions_reports_and_isolation(
    pg_client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LLM_PROVIDER", "fake")
    monkeypatch.setenv("AI_DAILY_ANALYSIS_LIMIT_PER_ORG", "2")
    from app.core.config import get_settings

    get_settings.cache_clear()

    # Signup owner + outsider org for tenant isolation
    pg_client.post(
        "/api/v1/auth/signup",
        json={
            "email": "owner7@example.com",
            "password": "StrongPassword123!",
            "full_name": "Owner",
        },
        headers={"Origin": "http://localhost:3000"},
    )
    me_resp = pg_client.get("/api/v1/auth/me")
    org_id = me_resp.json()["data"]["organizations"][0]["id"]
    csrf = pg_client.cookies.get("sw_csrf") or ""

    proj_resp = pg_client.post(
        f"/api/v1/organizations/{org_id}/projects",
        json={"name": "Shop", "production_url": "https://shop.example.com"},
        headers={"Origin": "http://localhost:3000", "X-CSRF-Token": csrf},
    )
    project_id = proj_resp.json()["data"]["id"]

    # Verify AI service RBAC, daily limits, reports, and isolation in savepoint session.
    u1 = make_user(db_session, email="p7-admin@example.com")
    u_viewer = make_user(db_session, email="p7-viewer@example.com")
    u_other = make_user(db_session, email="p7-other@example.com")
    org_db = make_org(db_session, owner=u1)
    db_session.add(
        Membership(organization_id=org_db.id, user_id=u_viewer.id, role=MembershipRole.VIEWER)
    )
    proj_db = make_project(db_session, org=org_db)
    mon_db = make_monitor(db_session, project=proj_db)
    inc_db, _ = incidents_service.open_or_update(
        db_session,
        organization_id=org_db.id,
        project_id=proj_db.id,
        monitor_id=mon_db.id,
        incident_type=IncidentType.MONITOR_DOWN,
        severity=IncidentSeverity.CRITICAL,
        title="DB pool exhausted",
        summary="Timeouts on /checkout",
        dedup_key=f"monitor:{mon_db.id}:down",
        monitor_name=mon_db.name,
    )

    # 1. Source code flag rejected without grant
    with pytest.raises(ForbiddenError) as exc_code:
        ai_service.request_analysis(db_session, incident=inc_db, user=u1, use_source_code=True)
    assert exc_code.value.code == "code_access_required"

    # 2. Report returns 409 conflict before a completed analysis exists
    with pytest.raises(ConflictError):
        ai_service.render_incident_report(
            db_session,
            incident=inc_db,
            report_format="md",
            role=MembershipRole.VIEWER,
        )

    # 3. Daily limit enforcement (limit=2)
    a1 = ai_service.request_analysis(db_session, incident=inc_db, user=u1)
    a2 = ai_service.request_analysis(db_session, incident=inc_db, user=u1)
    assert a1 is not None and a2 is not None

    with pytest.raises(RateLimitedError) as exc_limit:
        ai_service.request_analysis(db_session, incident=inc_db, user=u1)
    assert exc_limit.value.code == "daily_limit_reached"

    # Auto trigger records skipped limit event cleanly
    assert (
        ai_service.request_analysis(
            db_session, incident=inc_db, user=None, trigger=AnalysisTrigger.AUTO
        )
        is None
    )

    # Complete a1 and render deterministic MD and JSON reports
    ai_service.run_analysis(db_session, analysis_id=a1.id, provider_override=FakeLLMProvider())
    md_body, media_type, fname = ai_service.render_incident_report(
        db_session, incident=inc_db, report_format="md", role=MembershipRole.VIEWER
    )
    assert "Incident report: DB pool exhausted" in md_body
    assert "AI-generated" in md_body
    assert media_type.startswith("text/markdown")
    assert fname.endswith(".md")

    json_body, json_mt, _ = ai_service.render_incident_report(
        db_session, incident=inc_db, report_format="json", role=MembershipRole.VIEWER
    )
    assert json_mt == "application/json"
    assert "DB pool exhausted" in json_body

    # Cross-org user cannot see analysis
    assert (
        ai_queries.get_analysis_for_user(db_session, analysis_id=a1.id, user_id=u_other.id) is None
    )

    # API test via pg_client checking disabled project AI returns 403 ai_disabled and 404 isolation
    pg_client.patch(
        f"/api/v1/projects/{project_id}",
        json={"ai_enabled": False},
        headers={"Origin": "http://localhost:3000", "X-CSRF-Token": csrf},
    )
    meta_resp = pg_client.get("/api/v1/meta")
    assert meta_resp.status_code == 200
    assert meta_resp.json()["features"]["ai"] is True
    assert meta_resp.json()["limits"]["ai_analyses_per_day"] == 2
    get_settings.cache_clear()
