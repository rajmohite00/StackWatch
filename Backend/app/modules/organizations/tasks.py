"""Background tasks for organization cleanup."""

from __future__ import annotations

from uuid import UUID

import structlog

from app.core.db import session_scope
from app.workers.celery_app import celery_app

logger = structlog.get_logger(__name__)


@celery_app.task(name="organizations.delete_organization", queue="default", soft_time_limit=300)
def delete_organization_task(organization_id: str) -> None:
    """Finalize soft-deleted organization cleanup (cascades added as modules arrive)."""
    logger.info(
        "task.started", task_name="organizations.delete_organization", org_id=organization_id
    )
    with session_scope() as _db:
        _ = UUID(organization_id)
    logger.info(
        "task.finished", task_name="organizations.delete_organization", org_id=organization_id
    )
