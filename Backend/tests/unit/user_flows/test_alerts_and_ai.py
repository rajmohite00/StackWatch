"""Phase 6 & 7 tests for flow failure alerts, cooldown deduplication, and AI redaction."""

from __future__ import annotations

from datetime import timedelta

import pytest
from cryptography.fernet import Fernet
from sqlalchemy import create_engine
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import sessionmaker
from sqlalchemy.sql.elements import TextClause

from app.core.config import get_settings
from app.core.crypto import encrypt_json
from app.core.db import Base
from app.core.time import utcnow
from app.modules.notifications.enums import ChannelType
from app.modules.notifications.models import NotificationChannel, NotificationDelivery
from app.modules.organizations.models import Organization
from app.modules.projects.models import MaintenanceWindow, Project
from app.modules.user_flows import ai_analysis as flow_ai
from app.modules.user_flows import alerts as flow_alerts
from app.modules.user_flows.enums import FlowRunStatus
from app.modules.user_flows.models import UserFlow, UserFlowExecution
from app.modules.users.models import User


@compiles(TextClause, "sqlite")
def _compile_pg_text_for_sqlite(element, compiler, **kw):  # type: ignore[no-untyped-def]
    sql = element.text
    sql = sql.replace("::jsonb", "")
    sql = sql.replace("gen_random_uuid()", "lower(hex(randomblob(16)))")
    return sql


def _build_session():
    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(
        engine,
        tables=[
            User.__table__,
            Organization.__table__,
            Project.__table__,
            MaintenanceWindow.__table__,
            NotificationChannel.__table__,
            NotificationDelivery.__table__,
            UserFlow.__table__,
            UserFlowExecution.__table__,
        ],
    )
    return sessionmaker(bind=engine, expire_on_commit=False)


def test_failure_alert_sends_once_and_respects_cooldown(monkeypatch: pytest.MonkeyPatch) -> None:
    fernet_key = Fernet.generate_key().decode("utf-8")
    monkeypatch.setenv("ENCRYPTION_KEYS", fernet_key)
    get_settings.cache_clear()

    sent_batches: list[list[object]] = []
    monkeypatch.setattr(flow_alerts, "send_emails", lambda msgs: sent_batches.append(list(msgs)))

    try:
        SessionLocal = _build_session()
        now = utcnow()
        with SessionLocal() as db:
            org = Organization(name="Acme", slug="acme", limits="{}")  # type: ignore[arg-type]
            db.add(org)
            db.flush()

            project = Project(organization_id=org.id, name="Web", slug="web")
            db.add(project)
            db.flush()

            channel = NotificationChannel(
                organization_id=org.id,
                type=ChannelType.EMAIL,
                name="Alerts",
                config_encrypted=encrypt_json(
                    {"recipients": [{"email": "ops@example.com", "confirmed": True}]}
                ),
                config_preview="o***@example.com",
                events="[]",  # type: ignore[arg-type]
                enabled=True,
            )
            flow = UserFlow(
                organization_id=org.id,
                project_id=project.id,
                name="Login Flow",
                base_url="https://example.com",
            )
            db.add_all([channel, flow])
            db.flush()

            execution = UserFlowExecution(
                organization_id=org.id,
                project_id=project.id,
                flow_id=flow.id,
                status=FlowRunStatus.FAILED,
                failed_step_order=2,
                failed_step_name="Click Sign In",
                error_message="Timeout waiting for button password=mysecret",
                finished_at=now,
            )
            db.add(execution)
            db.flush()

            first = flow_alerts.send_flow_failure_alerts(db, flow=flow, execution=execution)
            assert first == 1
            assert len(sent_batches) == 1
            email_obj = sent_batches[0][0]
            assert "Login Flow" in email_obj.subject  # type: ignore[attr-defined]
            assert "Click Sign In" in email_obj.text  # type: ignore[attr-defined]
            assert "mysecret" not in email_obj.text  # type: ignore[attr-defined]

            # Second consecutive failure within cooldown window -> suppressed
            second = flow_alerts.send_flow_failure_alerts(db, flow=flow, execution=execution)
            assert second == 0
            assert len(sent_batches) == 1
    finally:
        get_settings.cache_clear()


def test_failure_alert_suppressed_during_maintenance(monkeypatch: pytest.MonkeyPatch) -> None:
    sent_batches: list[list[object]] = []
    monkeypatch.setattr(flow_alerts, "send_emails", lambda msgs: sent_batches.append(list(msgs)))

    SessionLocal = _build_session()
    now = utcnow()
    with SessionLocal() as db:
        org = Organization(name="Acme", slug="acme", limits="{}")  # type: ignore[arg-type]
        db.add(org)
        db.flush()
        project = Project(organization_id=org.id, name="Web", slug="web")
        db.add(project)
        db.flush()
        db.add(
            MaintenanceWindow(
                organization_id=org.id,
                project_id=project.id,
                title="Deploy",
                starts_at=now - timedelta(minutes=5),
                ends_at=now + timedelta(minutes=15),
            )
        )
        flow = UserFlow(
            organization_id=org.id,
            project_id=project.id,
            name="Signup Flow",
            base_url="https://example.com",
        )
        db.add(flow)
        db.flush()
        execution = UserFlowExecution(
            organization_id=org.id,
            project_id=project.id,
            flow_id=flow.id,
            status=FlowRunStatus.FAILED,
            failed_step_name="Submit",
            error_message="Boom",
        )
        db.add(execution)
        db.flush()

        assert flow_alerts.send_flow_failure_alerts(db, flow=flow, execution=execution) == 0
        assert sent_batches == []


def test_ai_prompt_redacts_secrets_and_skips_when_disabled(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    prompt = flow_ai.build_safe_diagnostic_prompt(
        flow_name="Checkout Flow",
        base_url="https://example.com/pay?api_key=sk-1234567890abcdefghij",
        failed_step_name="Submit form",
        failed_step_order=3,
        error_message="Failed with password=TopSecretValue token=eyJhbGciOiJIUzI1NiJ9.abcdefg.hijklmn",
        diagnostics={"console_errors": ["Auth failed for alice@example.com"]},
    )
    assert "TopSecretValue" not in prompt
    assert "sk-1234567890abcdefghij" not in prompt
    assert "alice@example.com" not in prompt
    assert "[REDACTED]" in prompt

    monkeypatch.setenv("LLM_PROVIDER", "")
    get_settings.cache_clear()
    try:
        assert (
            flow_ai.analyze_flow_failure(
                flow_name="Checkout Flow",
                base_url="https://example.com",
                failed_step_name="Submit",
                failed_step_order=3,
                error_message="Timeout",
                diagnostics={},
            )
            is None
        )
    finally:
        get_settings.cache_clear()
