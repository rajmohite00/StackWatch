"""Celery tasks for asynchronous AI code suggestion generation."""

from __future__ import annotations

from typing import Any
from uuid import UUID

import structlog
from redis import Redis

from app.core.config import get_settings
from app.core.db import session_scope
from app.core.errors import ExternalServiceError
from app.modules.suggestions import pr_service as suggestions_pr_service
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


@celery_app.task(
    name="suggestions.create_pull_request",
    bind=True,
    max_retries=2,
    soft_time_limit=120,
    time_limit=150,
)
def create_pull_request_task(self: Any, proposal_id: str) -> None:
    """Create a branch and draft GitHub pull request for an approved suggestion."""
    parsed_id = UUID(proposal_id)
    redis_client = Redis.from_url(get_settings().redis_url, decode_responses=True)
    try:
        with session_scope() as db:
            suggestions_pr_service.execute_create_pull_request(
                db,
                proposal_id=parsed_id,
                redis_client=redis_client,
            )
    except ExternalServiceError as exc:
        retries = int(getattr(self.request, "retries", 0))
        max_retries = int(getattr(self.request, "max_retries", 2))
        if retries >= max_retries:
            logger.warning(
                "suggestions.pr_retries_exhausted",
                proposal_id=proposal_id,
                error=str(exc),
            )
            with session_scope() as db:
                suggestions_pr_service.mark_pr_proposal_failed_by_id(
                    db,
                    proposal_id=parsed_id,
                    error_code="provider_timeout",
                )
            return
        countdown = 15 * (2**retries)
        raise self.retry(exc=exc, countdown=countdown) from exc
    finally:
        redis_client.close()


@celery_app.task(
    name="suggestions.process_webhook_event",
    queue="webhooks",
    soft_time_limit=60,
    time_limit=90,
)
def process_suggestions_webhook_event_task(delivery_id: str) -> str:
    """Process Code Access App pull_request, check_suite, check_run, and status events."""
    redis_client = Redis.from_url(get_settings().redis_url, decode_responses=True)
    try:
        with session_scope() as db:
            return suggestions_pr_service.process_suggestions_webhook_event(
                db,
                delivery_id,
                redis_client=redis_client,
            )
    finally:
        redis_client.close()


@celery_app.task(
    name="suggestions.verify_fix_for_deployment",
    queue="analysis",
    soft_time_limit=60,
    time_limit=90,
)
def verify_fix_for_deployment_task(deployment_id: str) -> int:
    """Match a succeeded deployment to any merged PR proposals awaiting rollout."""
    parsed_id = UUID(deployment_id)
    redis_client = Redis.from_url(get_settings().redis_url, decode_responses=True)
    try:
        with session_scope() as db:
            return suggestions_pr_service.match_deployment_to_merged_prs(
                db,
                deployment_id=parsed_id,
                redis_client=redis_client,
            )
    finally:
        redis_client.close()


@celery_app.task(
    name="suggestions.dispatch_due_verifications",
    queue="analysis",
    soft_time_limit=120,
    time_limit=150,
)
def dispatch_due_verifications_task() -> dict[str, int]:
    """Evaluate matured post-fix verification windows and expire stale (>7d) merges."""
    with session_scope() as db:
        return suggestions_pr_service.dispatch_due_verifications(db)
