"""Business logic for User Flow Monitoring CRUD, execution, and runner dispatch."""

from __future__ import annotations

import hashlib
import hmac
import time
from datetime import timedelta
from typing import Any
from uuid import UUID

import httpx
import structlog
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.crypto import decrypt_json, encrypt_json
from app.core.db import after_commit, session_scope
from app.core.errors import (
    BadRequestError,
    ConflictError,
    LimitReachedError,
    NotFoundError,
    ValidationFailedError,
)
from app.core.netguard import validate_url
from app.core.redaction import redact_text, strip_url_secrets
from app.core.time import utcnow
from app.modules.user_flows import ai_analysis as flow_ai
from app.modules.user_flows import alerts as flow_alerts
from app.modules.user_flows.enums import (
    FlowRunStatus,
    FlowStatus,
    FlowStepStatus,
    FlowTriggerType,
)
from app.modules.user_flows.executor import StepSpec, StepUpdateEvent, execute_flow
from app.modules.user_flows.models import (
    UserFlow,
    UserFlowExecution,
    UserFlowStep,
    UserFlowStepResult,
)
from app.modules.user_flows.schemas import (
    FlowExecutionRead,
    FlowStepInput,
    FlowStepRead,
    FlowStepResultRead,
    RunnerStepProgressPayload,
    UserFlowCreate,
    UserFlowDashboardStats,
    UserFlowDetailRead,
    UserFlowListResponse,
    UserFlowSummaryRead,
    UserFlowUpdate,
)

logger = structlog.get_logger(__name__)

_ACTIVE_RUN_STATUSES = (FlowRunStatus.QUEUED, FlowRunStatus.RUNNING)
_RUNNER_TOKEN_TTL_SECONDS = 900  # 15 minutes
_STALE_EXECUTION_MINUTES = 5


def expire_stale_executions(db: Session, *, flow_id: UUID | None = None) -> int:
    """Mark stuck queued/running executions older than 5 min as ERROR so flows never deadlock."""
    cutoff = utcnow() - timedelta(minutes=_STALE_EXECUTION_MINUTES)
    stmt = select(UserFlowExecution).where(
        UserFlowExecution.status.in_(_ACTIVE_RUN_STATUSES),
        UserFlowExecution.created_at < cutoff,
    )
    if flow_id is not None:
        stmt = stmt.where(UserFlowExecution.flow_id == flow_id)
    stale_rows = list(db.scalars(stmt).all())
    now = utcnow()
    for execution in stale_rows:
        execution.status = FlowRunStatus.ERROR
        execution.error_message = (
            "Execution timed out waiting for the browser runner (no callback received within 5 minutes)."
        )
        execution.current_step_order = None
        execution.current_step_name = None
        execution.finished_at = now
        logger.warning("user_flow.execution_expired_stale", execution_id=str(execution.id))
    if stale_rows:
        db.flush()
    return len(stale_rows)


def _encrypt_secrets_dict(secrets: dict[str, str]) -> bytes:
    if not secrets:
        return b""
    try:
        return encrypt_json(secrets)
    except RuntimeError as exc:
        raise BadRequestError(
            code="encryption_not_configured",
            message="ENCRYPTION_KEYS must be configured to store test credentials.",
        ) from exc


def _decrypt_secrets_dict(token: bytes | None) -> dict[str, str]:
    if not token:
        return {}
    data = decrypt_json(token)
    if not isinstance(data, dict):
        return {}
    return {str(k): str(v) for k, v in data.items()}


def _check_base_url_for_env(url: str) -> None:
    settings = get_settings()
    validate_url(url, allow_private=settings.check_allow_private_targets)


def sign_runner_token(execution_id: UUID, *, expires_at: int | None = None) -> str:
    """Create a short-lived HMAC token authorizing the external runner for one execution."""
    settings = get_settings()
    secret = (
        settings.flow_runner_callback_secret.get_secret_value().strip()
        or settings.secret_key.get_secret_value()
    )
    exp = expires_at or int(time.time()) + _RUNNER_TOKEN_TTL_SECONDS
    payload = f"{execution_id}:{exp}".encode()
    sig = hmac.new(secret.encode("utf-8"), payload, hashlib.sha256).hexdigest()
    return f"{exp}.{sig}"


def verify_runner_token(execution_id: UUID, token: str | None) -> bool:
    """Verify a short-lived HMAC token for an external runner callback."""
    if not token or "." not in token:
        return False
    exp_str, provided_sig = token.split(".", 1)
    try:
        exp = int(exp_str)
    except ValueError:
        return False
    if exp < int(time.time()):
        return False
    expected = sign_runner_token(execution_id, expires_at=exp)
    expected_sig = expected.split(".", 1)[1]
    return hmac.compare_digest(provided_sig, expected_sig)


def to_summary_read(flow: UserFlow, *, step_count: int = 0) -> UserFlowSummaryRead:
    return UserFlowSummaryRead(
        id=flow.id,
        organization_id=flow.organization_id,
        project_id=flow.project_id,
        name=flow.name,
        description=flow.description,
        base_url=flow.base_url,
        start_path=flow.start_path,
        secret_keys=list(flow.secret_keys or []),
        is_test_environment_confirmed=flow.is_test_environment_confirmed,
        status=flow.status,
        schedule_enabled=flow.schedule_enabled,
        interval_seconds=flow.interval_seconds,
        timeout_ms=flow.timeout_ms,
        block_heavy_assets=flow.block_heavy_assets,
        last_status=flow.last_status,
        last_duration_ms=flow.last_duration_ms,
        last_error_summary=flow.last_error_summary,
        last_failed_step_name=flow.last_failed_step_name,
        last_run_at=flow.last_run_at,
        next_run_at=flow.next_run_at,
        consecutive_failures=flow.consecutive_failures,
        step_count=step_count,
        created_at=flow.created_at,
        updated_at=flow.updated_at,
    )


def to_detail_read(flow: UserFlow, steps: list[UserFlowStep]) -> UserFlowDetailRead:
    ordered = sorted(steps, key=lambda s: s.step_order)
    base = to_summary_read(flow, step_count=len(ordered))
    return UserFlowDetailRead(
        **base.model_dump(),
        steps=[
            FlowStepRead(
                id=s.id,
                step_order=s.step_order,
                name=s.name,
                step_type=s.step_type,
                selector=s.selector,
                value=s.value,
                expected_value=s.expected_value,
                timeout_ms=s.timeout_ms,
                config=dict(s.config or {}),
            )
            for s in ordered
        ],
    )


def to_execution_read(
    execution: UserFlowExecution,
    step_results: list[UserFlowStepResult],
    *,
    flow_name: str | None = None,
) -> FlowExecutionRead:
    ordered = sorted(step_results, key=lambda s: s.step_order)
    return FlowExecutionRead(
        id=execution.id,
        organization_id=execution.organization_id,
        project_id=execution.project_id,
        flow_id=execution.flow_id,
        flow_name=flow_name,
        trigger=execution.trigger,
        status=execution.status,
        runner_mode=execution.runner_mode,
        total_steps=execution.total_steps,
        completed_steps=execution.completed_steps,
        current_step_order=execution.current_step_order,
        current_step_name=execution.current_step_name,
        failed_step_order=execution.failed_step_order,
        failed_step_name=execution.failed_step_name,
        error_message=execution.error_message,
        diagnostics=dict(execution.diagnostics or {}),
        ai_analysis=execution.ai_analysis,
        duration_ms=execution.duration_ms,
        started_at=execution.started_at,
        finished_at=execution.finished_at,
        created_at=execution.created_at,
        steps=[
            FlowStepResultRead(
                id=r.id,
                step_order=r.step_order,
                step_name=r.step_name,
                step_type=r.step_type,
                status=r.status,
                duration_ms=r.duration_ms,
                error_message=r.error_message,
                page_url=r.page_url,
                started_at=r.started_at,
                finished_at=r.finished_at,
            )
            for r in ordered
        ],
    )


def _replace_steps(db: Session, flow_id: UUID, step_inputs: list[FlowStepInput]) -> list[UserFlowStep]:
    db.query(UserFlowStep).filter(UserFlowStep.flow_id == flow_id).delete()
    db.flush()
    created: list[UserFlowStep] = []
    for idx, step_in in enumerate(step_inputs, start=1):
        step = UserFlowStep(
            flow_id=flow_id,
            step_order=idx,
            name=step_in.name,
            step_type=step_in.step_type,
            selector=step_in.selector,
            value=step_in.value,
            expected_value=step_in.expected_value,
            timeout_ms=step_in.timeout_ms,
            config=dict(step_in.config or {}),
        )
        db.add(step)
        created.append(step)
    db.flush()
    return created


def list_flows_for_project(db: Session, *, project_id: UUID) -> UserFlowListResponse:
    flows = list(
        db.scalars(
            select(UserFlow)
            .where(UserFlow.project_id == project_id, UserFlow.deleted_at.is_(None))
            .order_by(UserFlow.created_at.desc())
        ).all()
    )
    flow_ids = [f.id for f in flows]
    step_counts: dict[UUID, int] = {}
    if flow_ids:
        rows = db.execute(
            select(UserFlowStep.flow_id, func.count(UserFlowStep.id))
            .where(UserFlowStep.flow_id.in_(flow_ids))
            .group_by(UserFlowStep.flow_id)
        ).all()
        step_counts = {fid: int(cnt) for fid, cnt in rows}

    passing = sum(1 for f in flows if f.last_status == FlowRunStatus.PASSED)
    failing = sum(1 for f in flows if f.last_status in (FlowRunStatus.FAILED, FlowRunStatus.ERROR))
    never_run = sum(1 for f in flows if f.last_status is None)
    active = sum(1 for f in flows if f.status == FlowStatus.ACTIVE)

    return UserFlowListResponse(
        stats=UserFlowDashboardStats(
            total_flows=len(flows),
            active_flows=active,
            passing_flows=passing,
            failing_flows=failing,
            never_run_flows=never_run,
        ),
        items=[to_summary_read(f, step_count=step_counts.get(f.id, 0)) for f in flows],
    )


def create_flow(
    db: Session,
    *,
    organization_id: UUID,
    project_id: UUID,
    user_id: UUID | None,
    payload: UserFlowCreate,
) -> UserFlowDetailRead:
    settings = get_settings()
    _check_base_url_for_env(payload.base_url)

    current_count = int(
        db.scalar(
            select(func.count(UserFlow.id)).where(
                UserFlow.organization_id == organization_id,
                UserFlow.deleted_at.is_(None),
            )
        )
        or 0
    )
    if current_count >= settings.limit_flows_per_org:
        raise LimitReachedError(
            f"Organization limit of {settings.limit_flows_per_org} user flows reached."
        )
    if len(payload.steps) > settings.limit_steps_per_flow:
        raise ValidationFailedError(
            code="too_many_steps",
            message=f"A flow can contain at most {settings.limit_steps_per_flow} steps.",
        )

    secrets_encrypted: bytes | None = None
    secret_keys: list[str] = []
    if payload.secrets:
        secrets_encrypted = _encrypt_secrets_dict(payload.secrets)
        secret_keys = sorted(payload.secrets.keys())

    now = utcnow()
    next_run_at = now + timedelta(seconds=payload.interval_seconds) if payload.schedule_enabled else None

    flow = UserFlow(
        organization_id=organization_id,
        project_id=project_id,
        name=payload.name,
        description=payload.description,
        base_url=payload.base_url,
        start_path=payload.start_path,
        secrets_encrypted=secrets_encrypted,
        secret_keys=secret_keys,
        is_test_environment_confirmed=payload.is_test_environment_confirmed,
        status=FlowStatus.ACTIVE,
        schedule_enabled=payload.schedule_enabled,
        interval_seconds=payload.interval_seconds,
        timeout_ms=payload.timeout_ms,
        block_heavy_assets=payload.block_heavy_assets,
        next_run_at=next_run_at,
        created_by_user_id=user_id,
    )
    db.add(flow)
    db.flush()

    steps = _replace_steps(db, flow.id, payload.steps)
    return to_detail_read(flow, steps)


def get_flow_detail(db: Session, flow: UserFlow) -> UserFlowDetailRead:
    steps = list(
        db.scalars(
            select(UserFlowStep)
            .where(UserFlowStep.flow_id == flow.id)
            .order_by(UserFlowStep.step_order.asc())
        ).all()
    )
    return to_detail_read(flow, steps)


def update_flow(
    db: Session,
    flow: UserFlow,
    payload: UserFlowUpdate,
) -> UserFlowDetailRead:
    if payload.base_url is not None:
        _check_base_url_for_env(payload.base_url)
        flow.base_url = payload.base_url
    if payload.name is not None:
        flow.name = payload.name
    if payload.description is not None:
        flow.description = payload.description
    if payload.start_path is not None:
        flow.start_path = payload.start_path
    if payload.is_test_environment_confirmed is not None:
        flow.is_test_environment_confirmed = payload.is_test_environment_confirmed
    if payload.status is not None:
        flow.status = payload.status
    if payload.schedule_enabled is not None:
        flow.schedule_enabled = payload.schedule_enabled
    if payload.interval_seconds is not None:
        flow.interval_seconds = payload.interval_seconds
    if payload.timeout_ms is not None:
        flow.timeout_ms = payload.timeout_ms
    if payload.block_heavy_assets is not None:
        flow.block_heavy_assets = payload.block_heavy_assets

    if payload.secrets is not None or payload.remove_secret_keys is not None:
        current_secrets = _decrypt_secrets_dict(flow.secrets_encrypted) if flow.secrets_encrypted else {}
        if payload.remove_secret_keys:
            for key in payload.remove_secret_keys:
                current_secrets.pop(key.strip().upper(), None)
        if payload.secrets:
            current_secrets.update(payload.secrets)
        if current_secrets:
            flow.secrets_encrypted = _encrypt_secrets_dict(current_secrets)
            flow.secret_keys = sorted(current_secrets.keys())
        else:
            flow.secrets_encrypted = None
            flow.secret_keys = []

    if flow.status == FlowStatus.ACTIVE and flow.schedule_enabled:
        if flow.next_run_at is None:
            flow.next_run_at = utcnow() + timedelta(seconds=flow.interval_seconds)
    else:
        flow.next_run_at = None

    if payload.steps is not None:
        settings = get_settings()
        if len(payload.steps) > settings.limit_steps_per_flow:
            raise ValidationFailedError(
                code="too_many_steps",
                message=f"A flow can contain at most {settings.limit_steps_per_flow} steps.",
            )
        steps = _replace_steps(db, flow.id, payload.steps)
    else:
        steps = list(
            db.scalars(
                select(UserFlowStep)
                .where(UserFlowStep.flow_id == flow.id)
                .order_by(UserFlowStep.step_order.asc())
            ).all()
        )

    db.flush()
    return to_detail_read(flow, steps)


def delete_flow(db: Session, flow: UserFlow) -> None:
    flow.deleted_at = utcnow()
    flow.schedule_enabled = False
    flow.next_run_at = None
    db.flush()


def _effective_runner_mode() -> str:
    """Resolve runner mode safely (prefer github_actions whenever repo + token are set)."""
    settings = get_settings()
    mode = (settings.flow_runner_mode or "").strip().lower()
    if mode == "github_actions":
        return "github_actions"
    if (
        settings.flow_github_repo.strip()
        and settings.flow_github_token.get_secret_value().strip()
    ):
        return "github_actions"
    return "local"


def queue_flow_execution(
    db: Session,
    *,
    flow: UserFlow,
    trigger: FlowTriggerType = FlowTriggerType.MANUAL,
    triggered_by_user_id: UUID | None = None,
    enqueue_background: bool = True,
) -> FlowExecutionRead:
    """Create a queued execution record and dispatch it in the configured runner mode."""
    settings = get_settings()
    if not settings.flow_browser_enabled:
        raise BadRequestError(
            code="flow_runner_disabled",
            message="User flow browser execution is currently disabled on this instance.",
        )

    # Clear any stuck runs older than 5 minutes so the flow can never deadlock.
    expire_stale_executions(db, flow_id=flow.id)

    # Prevent overlapping runs of the same flow.
    existing_active = db.scalar(
        select(UserFlowExecution.id).where(
            UserFlowExecution.flow_id == flow.id,
            UserFlowExecution.status.in_(_ACTIVE_RUN_STATUSES),
        )
    )
    if existing_active is not None:
        raise ConflictError(
            code="flow_already_running",
            message="A run for this flow is already queued or in progress.",
        )

    steps = list(
        db.scalars(
            select(UserFlowStep)
            .where(UserFlowStep.flow_id == flow.id)
            .order_by(UserFlowStep.step_order.asc())
        ).all()
    )
    if not steps:
        raise ValidationFailedError(
            code="flow_has_no_steps",
            message="Add at least one step before running this flow.",
        )

    runner_mode = _effective_runner_mode()
    execution = UserFlowExecution(
        organization_id=flow.organization_id,
        project_id=flow.project_id,
        flow_id=flow.id,
        trigger=trigger,
        status=FlowRunStatus.QUEUED,
        runner_mode=runner_mode,
        total_steps=len(steps),
        completed_steps=0,
        diagnostics={},
        triggered_by_user_id=triggered_by_user_id,
    )
    db.add(execution)
    db.flush()

    step_results: list[UserFlowStepResult] = []
    for step in steps:
        sr = UserFlowStepResult(
            execution_id=execution.id,
            step_order=step.step_order,
            step_name=step.name,
            step_type=step.step_type,
            status=FlowStepStatus.PENDING,
        )
        db.add(sr)
        step_results.append(sr)
    db.flush()

    exec_id = execution.id
    if enqueue_background:
        if runner_mode == "github_actions":
            after_commit(db, lambda: _dispatch_github_actions_runner(exec_id))
        else:
            after_commit(db, lambda: _dispatch_local_execution(exec_id))

    return to_execution_read(execution, step_results, flow_name=flow.name)


def _dispatch_local_execution(execution_id: UUID) -> None:
    """Run the flow in a background thread so the API stays completely responsive."""
    import threading

    thread = threading.Thread(
        target=execute_queued_flow_by_id,
        args=(execution_id,),
        name=f"sw-flow-{str(execution_id)[:8]}",
        daemon=True,
    )
    thread.start()


def _dispatch_github_actions_runner(execution_id: UUID) -> None:
    """Trigger the public GitHub Actions runner repo with zero secrets in logs."""
    settings = get_settings()
    repo = settings.flow_github_repo.strip()
    token = settings.flow_github_token.get_secret_value().strip()
    workflow = settings.flow_github_workflow.strip() or "run-flow.yml"
    api_base = settings.public_app_url.rstrip("/")

    if not repo or not token:
        logger.warning(
            "user_flow.github_runner_unconfigured",
            execution_id=str(execution_id),
        )
        _mark_execution_error(
            execution_id,
            "GitHub Actions runner is not configured (set FLOW_GITHUB_REPO and FLOW_GITHUB_TOKEN).",
        )
        return

    runner_token = sign_runner_token(execution_id)
    url = f"https://api.github.com/repos/{repo}/actions/workflows/{workflow}/dispatches"
    payload = {
        "ref": "main",
        "inputs": {
            "execution_id": str(execution_id),
            "api_base_url": api_base,
            "runner_token": runner_token,
        },
    }
    logger.info(
        "user_flow.github_dispatch_started",
        execution_id=str(execution_id),
        repo=repo,
        workflow=workflow,
    )
    try:
        resp = httpx.post(
            url,
            json=payload,
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
            },
            timeout=10.0,
        )
        logger.info(
            "user_flow.github_dispatch_response",
            execution_id=str(execution_id),
            status_code=resp.status_code,
        )
        if resp.status_code not in (200, 201, 204):
            detail = redact_text((resp.text or "")[:200])
            _mark_execution_error(
                execution_id,
                f"Failed to dispatch GitHub Actions runner (HTTP {resp.status_code}): {detail}",
            )
    except Exception as exc:
        _mark_execution_error(
            execution_id,
            redact_text(f"Failed to contact GitHub Actions runner: {exc}"),
        )


def _mark_execution_error(execution_id: UUID, message: str) -> None:
    with session_scope() as db:
        execution = db.get(UserFlowExecution, execution_id)
        if execution is None:
            return
        now = utcnow()
        execution.status = FlowRunStatus.ERROR
        execution.error_message = message[:600]
        execution.finished_at = now
        flow = db.get(UserFlow, execution.flow_id)
        if flow is not None:
            flow.last_status = FlowRunStatus.ERROR
            flow.last_error_summary = message[:500]
            flow.last_run_at = now
            flow.consecutive_failures += 1


def _persist_step_update(execution_id: UUID, event: StepUpdateEvent) -> None:
    """Persist live step progress immediately so frontend polling sees every step."""
    with session_scope() as db:
        execution = db.get(UserFlowExecution, execution_id)
        sr = db.scalar(
            select(UserFlowStepResult).where(
                UserFlowStepResult.execution_id == execution_id,
                UserFlowStepResult.step_order == event.step_order,
            )
        )
        if execution is not None:
            if event.status == FlowStepStatus.RUNNING:
                execution.current_step_order = event.step_order
                execution.current_step_name = event.step_name
            elif event.status == FlowStepStatus.PASSED:
                execution.completed_steps = max(execution.completed_steps, event.step_order)
        if sr is not None:
            sr.status = event.status
            if event.status == FlowStepStatus.RUNNING and sr.started_at is None:
                sr.started_at = event.timestamp
            if event.status in (
                FlowStepStatus.PASSED,
                FlowStepStatus.FAILED,
                FlowStepStatus.SKIPPED,
            ):
                sr.finished_at = event.timestamp
            if event.duration_ms is not None:
                sr.duration_ms = event.duration_ms
            if event.error_message is not None:
                sr.error_message = event.error_message[:600]
            if event.page_url is not None:
                sr.page_url = event.page_url[:2048]


def execute_queued_flow_by_id(execution_id: UUID) -> None:
    """Execute a queued UserFlowExecution locally using Playwright."""
    settings = get_settings()
    with session_scope() as db:
        execution = db.get(UserFlowExecution, execution_id)
        if execution is None:
            return
        flow = db.get(UserFlow, execution.flow_id)
        if flow is None or flow.deleted_at is not None:
            execution.status = FlowRunStatus.ERROR
            execution.error_message = "Flow was deleted before execution started."
            execution.finished_at = utcnow()
            return

        steps = list(
            db.scalars(
                select(UserFlowStep)
                .where(UserFlowStep.flow_id == flow.id)
                .order_by(UserFlowStep.step_order.asc())
            ).all()
        )
        step_specs = [
            StepSpec(
                step_order=s.step_order,
                name=s.name,
                step_type=s.step_type,
                selector=s.selector,
                value=s.value,
                expected_value=s.expected_value,
                timeout_ms=s.timeout_ms,
                config=dict(s.config or {}),
            )
            for s in steps
        ]
        secrets = _decrypt_secrets_dict(flow.secrets_encrypted) if flow.secrets_encrypted else {}
        base_url = flow.base_url
        start_path = flow.start_path
        block_heavy_assets = flow.block_heavy_assets
        timeout_ms = flow.timeout_ms

        execution.status = FlowRunStatus.RUNNING
        execution.started_at = utcnow()

    result = execute_flow(
        base_url=base_url,
        start_path=start_path,
        steps=step_specs,
        secrets=secrets,
        block_heavy_assets=block_heavy_assets,
        allow_private_targets=settings.check_allow_private_targets,
        total_timeout_ms=timeout_ms,
        on_step_update=lambda ev: _persist_step_update(execution_id, ev),
    )

    now = utcnow()
    with session_scope() as db:
        execution = db.get(UserFlowExecution, execution_id)
        if execution is None:
            return
        execution.status = result.status
        execution.duration_ms = result.duration_ms
        execution.completed_steps = result.completed_steps
        execution.current_step_order = None
        execution.current_step_name = None
        execution.failed_step_order = result.failed_step_order
        execution.failed_step_name = result.failed_step_name
        execution.error_message = result.error_message[:600] if result.error_message else None
        execution.diagnostics = result.diagnostics
        execution.finished_at = now

        flow = db.get(UserFlow, execution.flow_id)
        if flow is not None:
            flow.last_status = result.status
            flow.last_duration_ms = result.duration_ms
            flow.last_run_at = now
            flow.last_failed_step_name = result.failed_step_name
            flow.last_error_summary = (
                result.error_message[:500] if result.error_message else None
            )
            if result.status == FlowRunStatus.PASSED:
                flow.consecutive_failures = 0
            else:
                flow.consecutive_failures += 1
            if flow.status == FlowStatus.ACTIVE and flow.schedule_enabled:
                flow.next_run_at = now + timedelta(seconds=flow.interval_seconds)

            if result.status in (FlowRunStatus.FAILED, FlowRunStatus.ERROR):
                analysis = flow_ai.analyze_flow_failure(
                    flow_name=flow.name,
                    base_url=flow.base_url,
                    failed_step_name=result.failed_step_name,
                    failed_step_order=result.failed_step_order,
                    error_message=result.error_message,
                    diagnostics=result.diagnostics,
                )
                if analysis is not None:
                    execution.ai_analysis = analysis
                flow_alerts.send_flow_failure_alerts(db, flow=flow, execution=execution)


def build_runner_payload(db: Session, execution_id: UUID) -> dict[str, Any]:
    """Return execution instructions for the external GitHub Actions runner."""
    execution = db.get(UserFlowExecution, execution_id)
    if execution is None:
        raise NotFoundError("Execution not found.")
    flow = db.get(UserFlow, execution.flow_id)
    if flow is None or flow.deleted_at is not None:
        raise NotFoundError("Flow not found.")

    steps = list(
        db.scalars(
            select(UserFlowStep)
            .where(UserFlowStep.flow_id == flow.id)
            .order_by(UserFlowStep.step_order.asc())
        ).all()
    )
    secrets = _decrypt_secrets_dict(flow.secrets_encrypted) if flow.secrets_encrypted else {}
    execution.status = FlowRunStatus.RUNNING
    execution.started_at = utcnow()
    db.flush()

    return {
        "execution_id": str(execution.id),
        "base_url": flow.base_url,
        "start_path": flow.start_path,
        "timeout_ms": flow.timeout_ms,
        "block_heavy_assets": flow.block_heavy_assets,
        "secrets": secrets,
        "steps": [
            {
                "step_order": s.step_order,
                "name": s.name,
                "step_type": s.step_type.value,
                "selector": s.selector,
                "value": s.value,
                "expected_value": s.expected_value,
                "timeout_ms": s.timeout_ms,
                "config": dict(s.config or {}),
            }
            for s in steps
        ],
    }


def apply_runner_progress(
    db: Session,
    *,
    execution_id: UUID,
    payload: RunnerStepProgressPayload,
) -> None:
    """Apply live step updates or final status sent by the external runner."""
    execution = db.get(UserFlowExecution, execution_id)
    if execution is None:
        raise NotFoundError("Execution not found.")
    flow = db.get(UserFlow, execution.flow_id)
    now = utcnow()

    if payload.step_order is not None and payload.step_status is not None:
        sr = db.scalar(
            select(UserFlowStepResult).where(
                UserFlowStepResult.execution_id == execution_id,
                UserFlowStepResult.step_order == payload.step_order,
            )
        )
        if sr is not None:
            sr.status = payload.step_status
            if payload.step_status == FlowStepStatus.RUNNING:
                sr.started_at = sr.started_at or now
                execution.current_step_order = sr.step_order
                execution.current_step_name = sr.step_name
            elif payload.step_status in (
                FlowStepStatus.PASSED,
                FlowStepStatus.FAILED,
                FlowStepStatus.SKIPPED,
            ):
                sr.finished_at = now
                if payload.step_status == FlowStepStatus.PASSED:
                    execution.completed_steps = max(execution.completed_steps, sr.step_order)
                elif payload.step_status == FlowStepStatus.FAILED:
                    execution.failed_step_order = sr.step_order
                    execution.failed_step_name = sr.step_name
            if payload.step_duration_ms is not None:
                sr.duration_ms = payload.step_duration_ms
            if payload.step_error is not None:
                sr.error_message = redact_text(payload.step_error[:600])
            if payload.page_url is not None:
                sr.page_url = strip_url_secrets(payload.page_url)[:2048]

    if payload.run_status is not None:
        execution.status = payload.run_status
        if payload.run_status == FlowRunStatus.RUNNING and execution.started_at is None:
            execution.started_at = now
        if payload.run_status in (FlowRunStatus.PASSED, FlowRunStatus.FAILED, FlowRunStatus.ERROR):
            execution.finished_at = now
            execution.current_step_order = None
            execution.current_step_name = None
            if payload.run_duration_ms is not None:
                execution.duration_ms = payload.run_duration_ms
            if payload.run_error is not None:
                execution.error_message = redact_text(payload.run_error[:600])
            if payload.diagnostics is not None:
                execution.diagnostics = payload.diagnostics
            if flow is not None:
                flow.last_status = payload.run_status
                flow.last_duration_ms = execution.duration_ms
                flow.last_run_at = now
                flow.last_failed_step_name = execution.failed_step_name
                flow.last_error_summary = (
                    execution.error_message[:500] if execution.error_message else None
                )
                if payload.run_status == FlowRunStatus.PASSED:
                    flow.consecutive_failures = 0
                else:
                    flow.consecutive_failures += 1
                if flow.status == FlowStatus.ACTIVE and flow.schedule_enabled:
                    flow.next_run_at = now + timedelta(seconds=flow.interval_seconds)

                if payload.run_status in (FlowRunStatus.FAILED, FlowRunStatus.ERROR):
                    exec_id = execution.id
                    after_commit(db, lambda: _run_post_failure_hooks(exec_id))

    db.flush()


def _run_post_failure_hooks(execution_id: UUID) -> None:
    """Run AI failure analysis and email alerts asynchronously after final status commits."""
    import threading

    def _worker() -> None:
        try:
            with session_scope() as db:
                execution = db.get(UserFlowExecution, execution_id)
                if execution is None:
                    return
                flow = db.get(UserFlow, execution.flow_id)
                if flow is None:
                    return
                analysis = flow_ai.analyze_flow_failure(
                    flow_name=flow.name,
                    base_url=flow.base_url,
                    failed_step_name=execution.failed_step_name,
                    failed_step_order=execution.failed_step_order,
                    error_message=execution.error_message,
                    diagnostics=execution.diagnostics,
                )
                if analysis is not None:
                    execution.ai_analysis = analysis
                flow_alerts.send_flow_failure_alerts(db, flow=flow, execution=execution)
        except Exception as exc:
            logger.warning(
                "user_flow.post_failure_hooks_failed",
                execution_id=str(execution_id),
                error=redact_text(str(exc)),
            )

    threading.Thread(
        target=_worker,
        name=f"sw-flow-hooks-{str(execution_id)[:8]}",
        daemon=True,
    ).start()


def list_executions_for_flow(
    db: Session,
    *,
    flow: UserFlow,
    limit: int = 25,
) -> list[FlowExecutionRead]:
    executions = list(
        db.scalars(
            select(UserFlowExecution)
            .where(UserFlowExecution.flow_id == flow.id)
            .order_by(UserFlowExecution.created_at.desc())
            .limit(min(max(limit, 1), 100))
        ).all()
    )
    exec_ids = [e.id for e in executions]
    steps_by_exec: dict[UUID, list[UserFlowStepResult]] = {}
    if exec_ids:
        rows = db.scalars(
            select(UserFlowStepResult)
            .where(UserFlowStepResult.execution_id.in_(exec_ids))
            .order_by(UserFlowStepResult.step_order.asc())
        ).all()
        for row in rows:
            steps_by_exec.setdefault(row.execution_id, []).append(row)

    return [
        to_execution_read(e, steps_by_exec.get(e.id, []), flow_name=flow.name)
        for e in executions
    ]


def get_execution_detail(
    db: Session,
    *,
    execution: UserFlowExecution,
    flow_name: str | None = None,
) -> FlowExecutionRead:
    step_results = list(
        db.scalars(
            select(UserFlowStepResult)
            .where(UserFlowStepResult.execution_id == execution.id)
            .order_by(UserFlowStepResult.step_order.asc())
        ).all()
    )
    return to_execution_read(execution, step_results, flow_name=flow_name)
