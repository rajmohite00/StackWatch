"""Celery tasks for synthetic check dispatching, execution, and hourly rollups."""

from __future__ import annotations

from uuid import UUID

import structlog

from app.core.db import session_scope
from app.core.time import parse_dt
from app.modules.checks import service as checks_service
from app.workers.celery_app import celery_app

logger = structlog.get_logger(__name__)


@celery_app.task(
    name="checks.dispatch_due",
    queue="checks",
    soft_time_limit=10,
    time_limit=14,
)
def dispatch_due_task() -> int:
    """Periodic task selecting due active monitors and enqueueing checks.run_check."""
    logger.info("task.started", task_name="checks.dispatch_due")
    with session_scope() as db:
        count = checks_service.dispatch_due_checks(db)
    logger.info("task.finished", task_name="checks.dispatch_due", dispatched=count)
    return count


@celery_app.task(
    name="checks.run_check",
    queue="checks",
    soft_time_limit=40,
    time_limit=45,
)
def run_check_task(
    monitor_id: str,
    scheduled_at: str,
    attempt: int = 1,
    region: str = "us-east",
) -> None:
    """Execute one scheduled HTTP/API monitor check."""
    logger.info(
        "task.started",
        task_name="checks.run_check",
        monitor_id=monitor_id,
        attempt=attempt,
        region=region,
    )
    with session_scope() as db:
        checks_service.run_check(
            db, UUID(monitor_id), parse_dt(scheduled_at), attempt, region=region
        )
    logger.info("task.finished", task_name="checks.run_check", monitor_id=monitor_id, region=region)


@celery_app.task(
    name="checks.rollup_hour",
    queue="default",
    soft_time_limit=120,
    time_limit=150,
    max_retries=3,
)
def rollup_hour_task() -> int:
    """Aggregate recent raw check results into check_rollups_hourly."""
    logger.info("task.started", task_name="checks.rollup_hour")
    with session_scope() as db:
        count = checks_service.rollup_hour(db)
    logger.info("task.finished", task_name="checks.rollup_hour", upserted=count)
    return count


@celery_app.task(
    name="checks.dispatch_ssl_due",
    queue="checks",
    soft_time_limit=30,
    time_limit=40,
)
def dispatch_ssl_due_task() -> int:
    """Hourly beat task dispatching SSL checks for active HTTPS monitors."""
    logger.info("task.started", task_name="checks.dispatch_ssl_due")
    with session_scope() as db:
        count = checks_service.dispatch_ssl_due(db)
    logger.info("task.finished", task_name="checks.dispatch_ssl_due", dispatched=count)
    return count


@celery_app.task(
    name="checks.run_ssl_check",
    queue="checks",
    soft_time_limit=20,
    time_limit=25,
    max_retries=1,
)
def run_ssl_check_task(monitor_id: str) -> None:
    """Inspect TLS certificate for a single HTTPS monitor."""
    logger.info("task.started", task_name="checks.run_ssl_check", monitor_id=monitor_id)
    with session_scope() as db:
        checks_service.run_ssl_check(db, UUID(monitor_id))
    logger.info("task.finished", task_name="checks.run_ssl_check", monitor_id=monitor_id)
