"""Celery tasks for asynchronous GitHub deployment webhook ingestion."""

from __future__ import annotations

import structlog

from app.core.db import session_scope
from app.modules.deployments import service as deployments_service
from app.workers.celery_app import celery_app

logger = structlog.get_logger(__name__)


@celery_app.task(
    name="deployments.process_webhook_event",
    queue="default",
    soft_time_limit=60,
    max_retries=3,
)
def process_webhook_event_task(delivery_id: str) -> str:
    """Convert a deployment/workflow_run/push webhook delivery into Deployment rows."""
    logger.info(
        "task.started", task_name="deployments.process_webhook_event", delivery_id=delivery_id
    )
    with session_scope() as db:
        outcome = deployments_service.process_webhook_deployment_event(db, delivery_id)
    logger.info(
        "task.finished",
        task_name="deployments.process_webhook_event",
        delivery_id=delivery_id,
        outcome=outcome,
    )
    return outcome
