"""Celery tasks for deployment comparisons and monitor baseline caching."""

from __future__ import annotations

from uuid import UUID

import structlog
from redis import Redis

from app.core.config import get_settings
from app.core.db import session_scope
from app.modules.comparisons import service as comparisons_service
from app.modules.comparisons.enums import ComparisonPhase
from app.workers.celery_app import celery_app

logger = structlog.get_logger(__name__)


@celery_app.task(
    name="comparisons.dispatch_due",
    queue="default",
    soft_time_limit=30,
    time_limit=45,
)
def dispatch_due_task() -> int:
    """Beat task dispatching due early (T+16m) and final (T+61m) deployment comparisons."""
    logger.info("task.started", task_name="comparisons.dispatch_due")
    with session_scope() as db:
        count = comparisons_service.dispatch_due_comparisons(db)
    logger.info("task.finished", task_name="comparisons.dispatch_due", dispatched=count)
    return count


@celery_app.task(
    name="comparisons.evaluate_deployment",
    queue="default",
    soft_time_limit=60,
    time_limit=75,
    max_retries=2,
)
def evaluate_deployment_task(deployment_id: str, phase: str) -> int:
    """Compute before/after monitor comparisons for one deployment and phase."""
    logger.info(
        "task.started",
        task_name="comparisons.evaluate_deployment",
        deployment_id=deployment_id,
        phase=phase,
    )
    with session_scope() as db:
        rows = comparisons_service.evaluate_deployment(
            db,
            deployment_id=UUID(deployment_id),
            phase=ComparisonPhase(phase),
        )
    logger.info(
        "task.finished",
        task_name="comparisons.evaluate_deployment",
        deployment_id=deployment_id,
        phase=phase,
        count=len(rows),
    )
    return len(rows)


@celery_app.task(
    name="comparisons.compute_baselines",
    queue="default",
    soft_time_limit=120,
    time_limit=150,
)
def compute_baselines_task() -> int:
    """Hourly task computing 7-day rolling baselines cached in Redis."""
    logger.info("task.started", task_name="comparisons.compute_baselines")
    redis_client = Redis.from_url(get_settings().redis_url, decode_responses=True)
    try:
        with session_scope() as db:
            count = comparisons_service.compute_all_baselines(db, redis_client=redis_client)
    finally:
        redis_client.close()
    logger.info("task.finished", task_name="comparisons.compute_baselines", monitors=count)
    return count
