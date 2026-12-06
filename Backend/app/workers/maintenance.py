"""Database partition and retention maintenance Celery tasks."""

from __future__ import annotations

import structlog

from app.workers.celery_app import celery_app

logger = structlog.get_logger(__name__)


@celery_app.task(name="maintenance.manage_partitions", queue="default", soft_time_limit=300)
def manage_partitions() -> None:
    """Create upcoming daily partitions for check_results (implemented in Phase 3)."""
    logger.info("task.started", task_name="maintenance.manage_partitions")
    logger.info("task.finished", task_name="maintenance.manage_partitions")


@celery_app.task(name="maintenance.retention_cleanup", queue="default", soft_time_limit=600)
def retention_cleanup() -> None:
    """Prune expired rows and partitions per retention policy (implemented per phase)."""
    logger.info("task.started", task_name="maintenance.retention_cleanup")
    logger.info("task.finished", task_name="maintenance.retention_cleanup")
