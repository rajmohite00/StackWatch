"""Phase 5 tests for User Flow scheduling, maintenance windows, and overlap prevention."""

from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy import create_engine
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import sessionmaker
from sqlalchemy.sql.elements import TextClause

from app.core.config import get_settings
from app.core.db import Base
from app.core.time import utcnow
from app.modules.organizations.models import Organization
from app.modules.projects.models import MaintenanceWindow, Project
from app.modules.user_flows import tasks as flow_tasks
from app.modules.user_flows.enums import FlowRunStatus, FlowStatus, FlowStepType
from app.modules.user_flows.models import (
    UserFlow,
    UserFlowExecution,
    UserFlowStep,
    UserFlowStepResult,
)
from app.modules.users.models import User
from app.workers.celery_app import celery_app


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
            UserFlow.__table__,
            UserFlowStep.__table__,
            UserFlowExecution.__table__,
            UserFlowStepResult.__table__,
        ],
    )
    return sessionmaker(bind=engine, expire_on_commit=False)


def test_beat_schedule_includes_user_flows_dispatch() -> None:
    schedule = celery_app.conf.beat_schedule
    assert "user-flows-dispatch-due" in schedule
    assert schedule["user-flows-dispatch-due"]["task"] == "user_flows.dispatch_due"


def test_dispatch_due_respects_maintenance_overlap_and_limit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("FLOW_BROWSER_ENABLED", "true")
    get_settings.cache_clear()

    dispatched_ids: list[str] = []

    def _fake_queue(db, *, flow, trigger, triggered_by_user_id, enqueue_background):  # type: ignore[no-untyped-def]
        dispatched_ids.append(flow.name)
        return None

    monkeypatch.setattr(flow_tasks.flow_service, "queue_flow_execution", _fake_queue)

    try:
        SessionLocal = _build_session()
        now = utcnow()
        with SessionLocal() as db:
            org = Organization(name="Acme", slug="acme", limits="{}")  # type: ignore[arg-type]
            db.add(org)
            db.flush()

            p_normal = Project(organization_id=org.id, name="Main", slug="main")
            p_maint = Project(organization_id=org.id, name="Maint", slug="maint")
            db.add_all([p_normal, p_maint])
            db.flush()

            # Maintenance window active right now for p_maint
            db.add(
                MaintenanceWindow(
                    organization_id=org.id,
                    project_id=p_maint.id,
                    title="DB upgrade",
                    starts_at=now - timedelta(minutes=10),
                    ends_at=now + timedelta(minutes=30),
                )
            )

            # 1) Due normal flow -> MUST dispatch
            f_due = UserFlow(
                organization_id=org.id,
                project_id=p_normal.id,
                name="Login Flow",
                base_url="https://example.com",
                status=FlowStatus.ACTIVE,
                schedule_enabled=True,
                interval_seconds=1800,
                next_run_at=now - timedelta(seconds=30),
            )
            # 2) Due flow in maintenance window -> MUST skip
            f_maint = UserFlow(
                organization_id=org.id,
                project_id=p_maint.id,
                name="Maint Flow",
                base_url="https://example.com",
                status=FlowStatus.ACTIVE,
                schedule_enabled=True,
                interval_seconds=1800,
                next_run_at=now - timedelta(seconds=30),
            )
            # 3) Due flow already running -> MUST skip
            f_busy = UserFlow(
                organization_id=org.id,
                project_id=p_normal.id,
                name="Busy Flow",
                base_url="https://example.com",
                status=FlowStatus.ACTIVE,
                schedule_enabled=True,
                interval_seconds=1800,
                next_run_at=now - timedelta(seconds=30),
            )
            db.add_all([f_due, f_maint, f_busy])
            db.flush()

            db.add(
                UserFlowStep(
                    flow_id=f_due.id,
                    step_order=1,
                    name="Check",
                    step_type=FlowStepType.VERIFY_PAGE_LOADED,
                )
            )
            db.add(
                UserFlowExecution(
                    organization_id=org.id,
                    project_id=p_normal.id,
                    flow_id=f_busy.id,
                    status=FlowRunStatus.RUNNING,
                )
            )
            db.flush()

            count = flow_tasks.dispatch_due_flows(db, max_per_tick=5)
            assert count == 1
            assert dispatched_ids == ["Login Flow"]
            assert f_due.next_run_at is not None and f_due.next_run_at > now
    finally:
        get_settings.cache_clear()
