"""Celery tasks for asynchronous report generation."""

from __future__ import annotations

from uuid import UUID

import structlog

from app.core.db import session_scope
from app.modules.reports import service as reports_service
from app.workers.celery_app import celery_app

logger = structlog.get_logger(__name__)


@celery_app.task(
    name="reports.generate",
    queue="default",
    soft_time_limit=180,
    time_limit=210,
)
def generate_report_task(report_id: str) -> str:
    """Materialize a queued CSV/JSON report in the background."""
    parsed_id = UUID(report_id)
    with session_scope() as db:
        report = reports_service.generate_report(db, report_id=parsed_id)
        logger.info("reports.generated", report_id=report_id, status=report.status.value)
        return report.status.value
