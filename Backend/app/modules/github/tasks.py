"""Celery tasks for GitHub installation sync and webhook processing."""

from __future__ import annotations

from uuid import UUID

import structlog
from redis import Redis

from app.core.config import get_settings
from app.core.db import session_scope
from app.core.errors import ExternalServiceError
from app.modules.github import service as github_service
from app.workers.celery_app import celery_app

logger = structlog.get_logger(__name__)


@celery_app.task(
    name="github.sync_installation",
    queue="default",
    soft_time_limit=60,
    autoretry_for=(ExternalServiceError,),
    retry_backoff=True,
    retry_jitter=True,
    max_retries=3,
)
def sync_installation_task(installation_id: str) -> int:
    """Sync accessible repositories for a linked GitHub App installation."""
    logger.info(
        "task.started", task_name="github.sync_installation", installation_id=installation_id
    )
    redis_client = Redis.from_url(get_settings().redis_url, decode_responses=True)
    try:
        with session_scope() as db:
            count = github_service.sync_installation_repositories(
                db,
                installation_id=UUID(installation_id),
                redis_client=redis_client,
            )
    finally:
        redis_client.close()
    logger.info(
        "task.finished",
        task_name="github.sync_installation",
        installation_id=installation_id,
        count=count,
    )
    return count


@celery_app.task(
    name="github.process_webhook",
    queue="default",
    soft_time_limit=60,
    autoretry_for=(ExternalServiceError,),
    retry_backoff=True,
    retry_jitter=True,
    max_retries=3,
)
def process_webhook_task(delivery_id: str) -> str:
    """Asynchronously dispatch a persisted GitHub webhook delivery."""
    logger.info("task.started", task_name="github.process_webhook", delivery_id=delivery_id)
    with session_scope() as db:
        outcome = github_service.process_webhook_delivery(db, delivery_id)
    logger.info(
        "task.finished",
        task_name="github.process_webhook",
        delivery_id=delivery_id,
        outcome=outcome,
    )
    return outcome
