"""Celery tasks for notification fanout and delivery."""

from __future__ import annotations

from typing import Any
from uuid import UUID

import structlog

from app.core.db import session_scope
from app.core.errors import ExternalServiceError
from app.modules.notifications import service as notifications_service
from app.modules.notifications.schemas import NotificationPayload
from app.workers.celery_app import celery_app

logger = structlog.get_logger(__name__)


@celery_app.task(
    name="notifications.deliver",
    queue="notifications",
    soft_time_limit=30,
    autoretry_for=(ExternalServiceError,),
    retry_backoff=30,
    retry_backoff_max=600,
    retry_jitter=True,
    max_retries=3,
)
def deliver_task(delivery_id: str, payload_data: dict[str, Any]) -> None:
    """Deliver a queued NotificationDelivery record with retry/backoff."""
    logger.info("task.started", task_name="notifications.deliver", delivery_id=delivery_id)
    with session_scope() as db:
        notifications_service.deliver_notification(
            db,
            delivery_id=UUID(delivery_id),
            payload_data=payload_data,
        )
    logger.info("task.finished", task_name="notifications.deliver", delivery_id=delivery_id)


@celery_app.task(
    name="notifications.deliver_event",
    queue="notifications",
    soft_time_limit=30,
)
def deliver_event_task(
    organization_id: str,
    event_type: str,
    incident_id: str | None,
    project_id: str | None,
    dedup_key: str,
    payload_data: dict[str, Any],
) -> int:
    """Fan out an incident or alert event to matching organization notification channels."""
    logger.info(
        "task.started",
        task_name="notifications.deliver_event",
        organization_id=organization_id,
        event_type=event_type,
    )
    payload = NotificationPayload(**payload_data)
    with session_scope() as db:
        count = notifications_service.enqueue_for_event(
            db,
            organization_id=UUID(organization_id),
            event_type=event_type,
            incident_id=UUID(incident_id) if incident_id else None,
            project_id=UUID(project_id) if project_id else None,
            dedup_key=dedup_key,
            payload=payload,
        )
    logger.info(
        "task.finished",
        task_name="notifications.deliver_event",
        organization_id=organization_id,
        enqueued=count,
    )
    return count


@celery_app.task(
    name="notifications.send_recipient_confirmation",
    queue="notifications",
    soft_time_limit=30,
    autoretry_for=(ExternalServiceError,),
    retry_backoff=True,
    retry_jitter=True,
    max_retries=3,
)
def send_recipient_confirmation_task(
    to_email: str,
    organization_name: str,
    channel_name: str,
    confirm_url: str,
) -> None:
    """Send opt-in confirmation email to an external notification recipient."""
    logger.info(
        "task.started",
        task_name="notifications.send_recipient_confirmation",
        channel_name=channel_name,
    )
    notifications_service.send_recipient_confirmation_email(
        to_email=to_email,
        organization_name=organization_name,
        channel_name=channel_name,
        confirm_url=confirm_url,
    )
    logger.info(
        "task.finished",
        task_name="notifications.send_recipient_confirmation",
        channel_name=channel_name,
    )


@celery_app.task(
    name="notifications.deliver_fallback_email",
    queue="notifications",
    soft_time_limit=30,
    autoretry_for=(ExternalServiceError,),
    retry_backoff=True,
    retry_jitter=True,
    max_retries=3,
)
def deliver_fallback_email_task(recipients: list[str], payload_data: dict[str, Any]) -> None:
    """Deliver default alert email to verified owner(s) when no custom channels are configured."""
    logger.info("task.started", task_name="notifications.deliver_fallback_email")
    notifications_service.deliver_fallback_email(recipients=recipients, payload_data=payload_data)
    logger.info("task.finished", task_name="notifications.deliver_fallback_email")
