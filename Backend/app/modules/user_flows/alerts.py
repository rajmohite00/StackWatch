"""Failure alert notifications for User Flow Monitoring (reuses existing mailer & channels)."""

from __future__ import annotations

from datetime import timedelta
from uuid import UUID

import structlog
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.crypto import decrypt_json
from app.core.email_layout import render_email_html
from app.core.mailer import OutgoingEmail, send_emails
from app.core.redaction import redact_text
from app.core.time import format_iso_utc, utcnow
from app.modules.notifications.email import get_confirmed_emails
from app.modules.notifications.enums import ChannelType, DeliveryStatus
from app.modules.notifications.models import NotificationChannel, NotificationDelivery
from app.modules.projects.models import MaintenanceWindow
from app.modules.user_flows.models import UserFlow, UserFlowExecution

logger = structlog.get_logger(__name__)

ALERT_COOLDOWN_SECONDS = 15 * 60


def _is_in_maintenance(db: Session, project_id: UUID) -> bool:
    now = utcnow()
    return (
        db.scalar(
            select(MaintenanceWindow.id).where(
                MaintenanceWindow.project_id == project_id,
                MaintenanceWindow.starts_at <= now,
                MaintenanceWindow.ends_at >= now,
            )
        )
        is not None
    )


def _should_suppress_for_cooldown(
    db: Session,
    *,
    organization_id: UUID,
    channel_id: UUID,
    dedup_key: str,
) -> bool:
    cutoff = utcnow() - timedelta(seconds=ALERT_COOLDOWN_SECONDS)
    recent = db.scalar(
        select(NotificationDelivery.id).where(
            NotificationDelivery.organization_id == organization_id,
            NotificationDelivery.channel_id == channel_id,
            NotificationDelivery.dedup_key == dedup_key,
            NotificationDelivery.status == DeliveryStatus.SENT,
            NotificationDelivery.sent_at >= cutoff,
        )
    )
    return recent is not None


def send_flow_failure_alerts(
    db: Session,
    *,
    flow: UserFlow,
    execution: UserFlowExecution,
) -> int:
    """Send deduplicated failure alert emails via org email channels.

    Returns the number of channels notified. Never raises so execution completion
    is never disrupted by a notification failure.
    """
    if _is_in_maintenance(db, flow.project_id):
        logger.info("user_flow.alert_skipped_maintenance", flow_id=str(flow.id))
        return 0

    try:
        channels = list(
            db.scalars(
                select(NotificationChannel).where(
                    NotificationChannel.organization_id == flow.organization_id,
                    NotificationChannel.type == ChannelType.EMAIL,
                    NotificationChannel.enabled.is_(True),
                )
            ).all()
        )
    except Exception as exc:
        logger.warning("user_flow.alert_channel_query_failed", error=str(exc))
        return 0

    if not channels:
        return 0

    failed_step = execution.failed_step_name or flow.last_failed_step_name or "Unknown step"
    failure_time = format_iso_utc(execution.finished_at or utcnow())
    safe_error = redact_text((execution.error_message or "Flow execution failed.")[:400])
    dedup_key = f"user_flow_failed:{flow.id}"
    subject = f"[StackWatch] User Flow Failed: {flow.name}"
    plain_body = (
        f"User flow '{flow.name}' failed.\n\n"
        f"Failed step: {failed_step}\n"
        f"Failure time: {failure_time}\n"
        f"Error: {safe_error}\n"
    )
    html_body = render_email_html(
        badge_text="USER FLOW ALERT",
        badge_tone="critical",
        title=f"{flow.name} failed",
        intro=f"A monitored user journey stopped working at step: {failed_step}.",
        details=[
            ("Flow", flow.name),
            ("Failed step", failed_step),
            ("Failure time", failure_time),
            ("Error", safe_error),
        ],
    )

    sent_count = 0
    for channel in channels:
        # Respect optional project scoping on the notification channel.
        if channel.project_ids and flow.project_id not in channel.project_ids:
            continue

        if _should_suppress_for_cooldown(
            db,
            organization_id=flow.organization_id,
            channel_id=channel.id,
            dedup_key=dedup_key,
        ):
            logger.info(
                "user_flow.alert_throttled",
                flow_id=str(flow.id),
                channel_id=str(channel.id),
            )
            continue

        try:
            config = decrypt_json(channel.config_encrypted)
            recipients = get_confirmed_emails(config if isinstance(config, dict) else {})
            if not recipients:
                continue

            messages = [
                OutgoingEmail(
                    to=addr,
                    subject=subject,
                    text=plain_body,
                    html=html_body,
                )
                for addr in recipients
            ]
            send_emails(messages)
            now = utcnow()
            db.add(
                NotificationDelivery(
                    organization_id=flow.organization_id,
                    channel_id=channel.id,
                    event_type="user_flow.failed",
                    dedup_key=dedup_key,
                    status=DeliveryStatus.SENT,
                    attempts=1,
                    sent_at=now,
                )
            )
            db.flush()
            sent_count += 1
        except Exception as exc:
            logger.warning(
                "user_flow.alert_send_failed",
                flow_id=str(flow.id),
                channel_id=str(channel.id),
                error=redact_text(str(exc)),
            )

    return sent_count
