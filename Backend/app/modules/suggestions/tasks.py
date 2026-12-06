"""Celery tasks for asynchronous AI code suggestion generation."""

from __future__ import annotations

from typing import Any
from uuid import UUID

import structlog
from redis import Redis

from app.core.config import get_settings
from app.core.db import session_scope
from app.core.errors import ExternalServiceError
from app.modules.suggestions import service as suggestions_service
from app.workers.celery_app import celery_app

logger = structlog.get_logger(__name__)


@celery_app.task(
    name="suggestions.generate",
    bind=True,
    max_retries=2,
    soft_time_limit=180,
    time_limit=200,
)
def generate_suggestion_task(self: Any, suggestion_id: str) -> None:
    """Generate a validated code suggestion diff inside an isolated background worker."""
    parsed_id = UUID(suggestion_id)
    redis_client = Redis.from_url(get_settings().redis_url, decode_responses=True)
    try:
        with session_scope() as db:
            suggestions_service.generate_code_suggestion(
                db,
                suggestion_id=parsed_id,
                redis_client=redis_client,
            )
    except ExternalServiceError as exc:
        retries = int(getattr(self.request, "retries", 0))
        max_retries = int(getattr(self, "max_retries", 2))
        if retries >= max_retries:
            logger.warning(
                "suggestions.retries_exhausted",
                suggestion_id=suggestion_id,
                error=str(exc),
            )
            with session_scope() as db:
                suggestions_service.mark_suggestion_failed_by_id(
                    db,
                    suggestion_id=parsed_id,
                    reason="provider_timeout",
                )
            return
        countdown = 15 * (2**retries)
        raise self.retry(exc=exc, countdown=countdown) from exc
    finally:
        redis_client.close()
