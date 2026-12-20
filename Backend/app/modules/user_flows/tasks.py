"""Celery & LocalBeat tasks for scheduled User Flow Monitoring."""

from __future__ import annotations

from datetime import timedelta
from uuid import UUID

import structlog
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import session_scope
from app.core.time import utcnow
from app.modules.projects.models import MaintenanceWindow
from app.modules.user_flows import service as flow_service
from app.modules.user_flows.enums import FlowRunStatus, FlowStatus, FlowTriggerType
from app.modules.user_flows.models import UserFlow, UserFlowExecution
from app.workers.celery_app import celery_app

logger = structlog.get_logger(__name__)

_MAX_DISPATCH_PER_TICK = 5
_ACTIVE_STATUSES = (FlowRunStatus.QUEUED, FlowRunStatus.RUNNING)


def _is_project_in_maintenance(db: Session, project_id: UUID) -> bool:
    """Return True if an active MaintenanceWindow currently covers this project."""
    now = utcnow()
    row = db.scalar(
        select(MaintenanceWindow.id).where(
            MaintenanceWindow.project_id == project_id,
            MaintenanceWindow.starts_at <= now,
            MaintenanceWindow.ends_at >= now,
        )
    )
    return row is not None


def dispatch_due_flows(db: Session, *, max_per_tick: int = _MAX_DISPATCH_PER_TICK) -> int:
    """Select due active flows and enqueue their execution without overlap."""
    settings = get_settings()
    if not settings.flow_browser_enabled:
        return 0

    flow_service.expire_stale_executions(db)
    now = utcnow()
    due_flows = list(
        db.scalars(
            select(UserFlow)
            .where(
                UserFlow.deleted_at.is_(None),
                UserFlow.status == FlowStatus.ACTIVE,
                UserFlow.schedule_enabled.is_(True),
                UserFlow.next_run_at.is_not(None),
                UserFlow.next_run_at <= now,
            )
            .order_by(UserFlow.next_run_at.asc())
            .limit(max_per_tick)
        ).all()
    )

    dispatched = 0
    for flow in due_flows:
        if _is_project_in_maintenance(db, flow.project_id):
            logger.info("user_flow.skipped_maintenance", flow_id=str(flow.id))
            flow.next_run_at = now + timedelta(seconds=flow.interval_seconds)
            continue

        already_running = db.scalar(
            select(UserFlowExecution.id).where(
                UserFlowExecution.flow_id == flow.id,
                UserFlowExecution.status.in_(_ACTIVE_STATUSES),
            )
        )
        if already_running is not None:
            logger.info("user_flow.skipped_already_running", flow_id=str(flow.id))
            continue

        # Advance next_run_at immediately so concurrent beat ticks never duplicate-dispatch.
        flow.next_run_at = now + timedelta(seconds=flow.interval_seconds)
        db.flush()

        try:
            flow_service.queue_flow_execution(
                db,
                flow=flow,
                trigger=FlowTriggerType.SCHEDULED,
                triggered_by_user_id=None,
                enqueue_background=True,
            )
            dispatched += 1
        except Exception as exc:
            logger.warning(
                "user_flow.dispatch_failed",
                flow_id=str(flow.id),
                error=str(exc),
            )

    return dispatched


@celery_app.task(
    name="user_flows.dispatch_due",
    queue="checks",
    soft_time_limit=20,
    time_limit=30,
)
def dispatch_due_flows_task() -> int:
    """Periodic beat task (Celery & LocalBeat) dispatching due user flows."""
    logger.info("task.started", task_name="user_flows.dispatch_due")
    with session_scope() as db:
        count = dispatch_due_flows(db)
    logger.info("task.finished", task_name="user_flows.dispatch_due", dispatched=count)
    return count


@celery_app.task(
    name="user_flows.run_flow",
    queue="checks",
    soft_time_limit=150,
    time_limit=180,
)
def run_flow_task(execution_id: str) -> None:
    """Execute one queued user flow execution."""
    logger.info("task.started", task_name="user_flows.run_flow", execution_id=execution_id)
    flow_service.execute_queued_flow_by_id(UUID(execution_id))
    logger.info("task.finished", task_name="user_flows.run_flow", execution_id=execution_id)
