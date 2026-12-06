"""Celery tasks for asynchronous AI analysis execution and auto-triggering."""

from __future__ import annotations

from typing import Any
from uuid import UUID

import structlog
from redis import Redis

from app.core.config import get_settings
from app.core.db import session_scope
from app.core.errors import ExternalServiceError
from app.modules.ai import queries as ai_queries
from app.modules.ai import service as ai_service
from app.modules.ai.enums import AnalysisTrigger
from app.modules.incidents.models import Incident
from app.workers.celery_app import celery_app

logger = structlog.get_logger(__name__)


@celery_app.task(
    name="ai.run_analysis",
    bind=True,
    max_retries=2,
    soft_time_limit=180,
    time_limit=200,
)
def run_analysis_task(self: Any, analysis_id: str) -> None:
    """Execute one queued AI analysis with retry/backoff on transient LLM errors."""
    parsed_id = UUID(analysis_id)
    redis_client = Redis.from_url(get_settings().redis_url, decode_responses=True)
    try:
        with session_scope() as db:
            ai_service.run_analysis(db, analysis_id=parsed_id, redis_client=redis_client)
    except ExternalServiceError as exc:
        retries = int(getattr(self.request, "retries", 0))
        max_retries = int(getattr(self, "max_retries", 2))
        if retries >= max_retries:
            logger.warning("ai.analysis_retries_exhausted", analysis_id=analysis_id, error=str(exc))
            with session_scope() as db:
                ai_service.mark_analysis_failed(
                    db,
                    analysis_id=parsed_id,
                    error_code="provider_timeout",
                )
            return
        countdown = 15 * (2**retries)
        raise self.retry(exc=exc, countdown=countdown) from exc
    finally:
        redis_client.close()


@celery_app.task(name="ai.auto_trigger_for_incident")
def auto_trigger_for_incident_task(incident_id: str) -> None:
    """Auto-request an AI analysis for a newly opened incident if eligible."""
    parsed_id = UUID(incident_id)
    with session_scope() as db:
        incident = db.get(Incident, parsed_id)
        if incident is None:
            return
        existing = ai_queries.list_incident_analyses(db, incident_id=incident.id, limit=1)
        if existing:
            return
        ai_service.request_analysis(
            db,
            incident=incident,
            user=None,
            use_source_code=False,
            trigger=AnalysisTrigger.AUTO,
        )
