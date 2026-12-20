"""Phase 3 tests for User Flow Monitoring schemas, executor, security, and DB service."""

from __future__ import annotations

import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from uuid import uuid4

import pytest
from cryptography.fernet import Fernet
from pydantic import ValidationError
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.config import get_settings
from app.core.db import Base
from app.core.errors import ConflictError
from app.modules.organizations.models import Organization
from app.modules.projects.models import Project
from app.modules.user_flows import service as flow_service
from app.modules.user_flows.enums import FlowRunStatus, FlowStepStatus, FlowStepType
from app.modules.user_flows.executor import StepSpec, StepUpdateEvent, execute_flow
from app.modules.user_flows.models import (
    UserFlow,
    UserFlowExecution,
    UserFlowStep,
    UserFlowStepResult,
)
from app.modules.user_flows.schemas import (
    FlowStepInput,
    RunnerStepProgressPayload,
    UserFlowCreate,
)
from app.modules.users.models import User


class _DemoHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802
        if self.path.startswith("/done"):
            body = b"<html><head><title>Done Page</title></head><body><h1>Welcome back</h1></body></html>"
        else:
            body = (
                b"<!doctype html><html><head><title>Demo Login</title></head><body>"
                b"<input id='email' type='text' />"
                b"<select id='role'><option value='member'>Member</option><option value='admin'>Admin</option></select>"
                b"<button id='submit' onclick=\"window.location='/done'\">Sign In</button>"
                b"<div id='status'>Ready</div>"
                b"</body></html>"
            )
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002
        return


@pytest.fixture()
def demo_server_url() -> str:
    server = HTTPServer(("127.0.0.1", 0), _DemoHandler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        server.shutdown()
        server.server_close()


def test_schema_validation_rules() -> None:
    # Missing selector on click step fails
    with pytest.raises(ValidationError):
        FlowStepInput(name="Click button", step_type=FlowStepType.CLICK)

    # Missing expected_value on verify_text fails
    with pytest.raises(ValidationError):
        FlowStepInput(name="Check text", step_type=FlowStepType.VERIFY_TEXT)

    # Invalid interval fails
    with pytest.raises(ValidationError):
        UserFlowCreate(
            name="Bad interval",
            base_url="https://example.com",
            interval_seconds=60,
            steps=[FlowStepInput(name="Load", step_type=FlowStepType.VERIFY_PAGE_LOADED)],
        )

    # Invalid secret key fails
    with pytest.raises(ValidationError):
        UserFlowCreate(
            name="Bad secret",
            base_url="https://example.com",
            secrets={"123-bad key!": "secret"},
            steps=[FlowStepInput(name="Load", step_type=FlowStepType.VERIFY_PAGE_LOADED)],
        )


def test_runner_token_sign_and_verify() -> None:
    exec_id = uuid4()
    token = flow_service.sign_runner_token(exec_id)
    assert flow_service.verify_runner_token(exec_id, token) is True
    assert flow_service.verify_runner_token(uuid4(), token) is False
    assert flow_service.verify_runner_token(exec_id, "invalid.token") is False


def test_normalize_selector_handles_plain_text_and_css() -> None:
    from app.modules.user_flows.executor import normalize_selector

    assert normalize_selector("My Orders") == "text=My Orders >> visible=true"
    assert normalize_selector("text=Sign In") == "text=Sign In >> visible=true"
    assert normalize_selector("text=Sign In >> visible=true") == "text=Sign In >> visible=true"
    assert normalize_selector("h1") == "h1"
    assert normalize_selector("button") == "button"
    assert normalize_selector('input[type="email"]') == 'input[type="email"]'
    assert normalize_selector("#submit-btn") == "#submit-btn"


def test_executor_runs_all_step_types_and_emits_live_events(demo_server_url: str) -> None:
    events: list[StepUpdateEvent] = []
    steps = [
        StepSpec(step_order=1, name="Open login", step_type=FlowStepType.NAVIGATE, value="/"),
        StepSpec(step_order=2, name="Page loaded", step_type=FlowStepType.VERIFY_PAGE_LOADED, expected_value="Demo Login"),
        StepSpec(step_order=3, name="Wait input", step_type=FlowStepType.WAIT_FOR_ELEMENT, selector="#email"),
        StepSpec(step_order=4, name="Enter email", step_type=FlowStepType.ENTER_TEXT, selector="#email", value="{{secret.TEST_EMAIL}}"),
        StepSpec(step_order=5, name="Pick role", step_type=FlowStepType.SELECT_OPTION, selector="#role", value="admin"),
        StepSpec(step_order=6, name="Check button", step_type=FlowStepType.VERIFY_ELEMENT_EXISTS, selector="#submit"),
        StepSpec(step_order=7, name="Click submit", step_type=FlowStepType.CLICK, selector="#submit"),
        StepSpec(step_order=8, name="Verify URL", step_type=FlowStepType.VERIFY_URL, expected_value="/done"),
        StepSpec(step_order=9, name="Verify welcome", step_type=FlowStepType.VERIFY_TEXT, selector="h1", expected_value="Welcome back"),
    ]

    result = execute_flow(
        base_url=demo_server_url,
        start_path="/",
        steps=steps,
        secrets={"TEST_EMAIL": "qa-user@example.com"},
        allow_private_targets=True,
        on_step_update=events.append,
    )

    assert result.status == FlowRunStatus.PASSED
    assert result.completed_steps == 9
    assert result.total_steps == 9
    assert result.failed_step_order is None
    assert any(e.status == FlowStepStatus.RUNNING for e in events)
    assert sum(1 for e in events if e.status == FlowStepStatus.PASSED) == 9


def test_executor_identifies_failed_step_skips_rest_and_redacts_secrets(
    demo_server_url: str,
) -> None:
    events: list[StepUpdateEvent] = []
    secret_val = "SuperSecretValue123!"
    steps = [
        StepSpec(step_order=1, name="Open login", step_type=FlowStepType.NAVIGATE, value="/"),
        StepSpec(step_order=2, name="Missing secret text", step_type=FlowStepType.VERIFY_TEXT, expected_value=secret_val),
        StepSpec(step_order=3, name="Never reached", step_type=FlowStepType.VERIFY_URL, expected_value="/done"),
    ]

    result = execute_flow(
        base_url=demo_server_url,
        start_path="/",
        steps=steps,
        secrets={"TEST_PASS": secret_val},
        allow_private_targets=True,
        on_step_update=events.append,
    )

    assert result.status == FlowRunStatus.FAILED
    assert result.failed_step_order == 2
    assert result.failed_step_name == "Missing secret text"
    assert result.error_message is not None
    assert secret_val not in result.error_message
    assert "[REDACTED]" in result.error_message
    assert any(e.step_order == 3 and e.status == FlowStepStatus.SKIPPED for e in events)


def test_service_crud_secret_encryption_and_overlap_guard(monkeypatch: pytest.MonkeyPatch) -> None:
    fernet_key = Fernet.generate_key().decode("utf-8")
    monkeypatch.setenv("ENCRYPTION_KEYS", fernet_key)
    monkeypatch.setenv("CHECK_ALLOW_PRIVATE_TARGETS", "true")
    get_settings.cache_clear()

    try:
        from sqlalchemy.ext.compiler import compiles
        from sqlalchemy.sql.elements import TextClause

        @compiles(TextClause, "sqlite")
        def _compile_pg_text_for_sqlite(element, compiler, **kw):  # type: ignore[no-untyped-def]
            sql = element.text
            sql = sql.replace("::jsonb", "")
            sql = sql.replace("gen_random_uuid()", "lower(hex(randomblob(16)))")
            return sql

        engine = create_engine("sqlite:///:memory:", future=True)
        Base.metadata.create_all(
            engine,
            tables=[
                User.__table__,
                Organization.__table__,
                Project.__table__,
                UserFlow.__table__,
                UserFlowStep.__table__,
                UserFlowExecution.__table__,
                UserFlowStepResult.__table__,
            ],
        )
        SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)

        with SessionLocal() as db:
            user = User(email="owner@example.com", password_hash="x", full_name="Owner")
            org = Organization(name="Acme", slug="acme", limits="{}")  # type: ignore[arg-type]
            db.add_all([user, org])
            db.flush()

            project = Project(organization_id=org.id, name="Web", slug="web")
            db.add(project)
            db.flush()

            created = flow_service.create_flow(
                db,
                organization_id=org.id,
                project_id=project.id,
                user_id=user.id,
                payload=UserFlowCreate(
                    name="Login Journey",
                    base_url="https://example.com",
                    start_path="/login",
                    secrets={"TEST_EMAIL": "qa@example.com"},
                    steps=[
                        FlowStepInput(name="Open", step_type=FlowStepType.NAVIGATE, value="/login"),
                        FlowStepInput(name="Check", step_type=FlowStepType.VERIFY_PAGE_LOADED),
                    ],
                ),
            )
            assert created.secret_keys == ["TEST_EMAIL"]
            assert "qa@example.com" not in created.model_dump_json()

            listed = flow_service.list_flows_for_project(db, project_id=project.id)
            assert listed.stats.total_flows == 1
            assert listed.stats.never_run_flows == 1

            flow_row = db.get(UserFlow, created.id)
            assert flow_row is not None

            queued = flow_service.queue_flow_execution(
                db, flow=flow_row, triggered_by_user_id=user.id, enqueue_background=False
            )
            assert queued.status == FlowRunStatus.QUEUED
            assert len(queued.steps) == 2

            # Second concurrent run must be rejected with 409 ConflictError
            with pytest.raises(ConflictError):
                flow_service.queue_flow_execution(
                    db, flow=flow_row, triggered_by_user_id=user.id, enqueue_background=False
                )

            # Simulate public GitHub Actions runner reporting step progress
            flow_service.apply_runner_progress(
                db,
                execution_id=queued.id,
                payload=RunnerStepProgressPayload(
                    step_order=1, step_status=FlowStepStatus.PASSED, step_duration_ms=210
                ),
            )
            flow_service.apply_runner_progress(
                db,
                execution_id=queued.id,
                payload=RunnerStepProgressPayload(
                    step_order=2,
                    step_status=FlowStepStatus.PASSED,
                    step_duration_ms=110,
                    run_status=FlowRunStatus.PASSED,
                    run_duration_ms=320,
                ),
            )
            db.refresh(flow_row)
            assert flow_row.last_status == FlowRunStatus.PASSED
            assert flow_row.last_duration_ms == 320
    finally:
        get_settings.cache_clear()


def test_fastapi_routes_registered() -> None:
    from app.main import app

    paths = set(app.openapi()["paths"].keys())
    assert "/api/v1/projects/{project_id}/flows" in paths
    assert "/api/v1/flows/{flow_id}" in paths
    assert "/api/v1/flows/{flow_id}/run" in paths
    assert "/api/v1/flows/{flow_id}/executions" in paths
    assert "/api/v1/flows/executions/{execution_id}" in paths
    assert "/api/v1/flows/runner/executions/{execution_id}/payload" in paths
    assert "/api/v1/flows/runner/executions/{execution_id}/progress" in paths
