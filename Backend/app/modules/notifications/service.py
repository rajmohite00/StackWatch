"""Notification channel management, recipient opt-in, throttling, and delivery."""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import structlog
from redis.exceptions import RedisError
from sqlalchemy import String, cast, column, func, select, table
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.crypto import decrypt_json, encrypt_json
from app.core.db import after_commit
from app.core.errors import (
    BadRequestError,
    ExternalServiceError,
    LimitReachedError,
    ValidationFailedError,
)
from app.core.redis_fallback import local_store, optional_redis_client
from app.core.security import constant_time_compare, generate_token, hash_token
from app.core.time import format_iso_utc, parse_dt, utcnow
from app.modules.audit import service as audit_service
from app.modules.audit.enums import ActorType
from app.modules.audit.schemas import AuditRequestContext
from app.modules.notifications import queries as notification_queries
from app.modules.notifications.discord import (
    build_discord_embed_payload,
    mask_discord_webhook_url,
    send_discord_webhook,
)
from app.modules.notifications.email import (
    build_confirm_recipient_email_html,
    build_incident_email_body,
    build_incident_email_html,
    build_incident_email_subject,
    format_email_preview,
    get_confirmed_emails,
    render_notification_template,
    send_smtp_emails,
)
from app.modules.notifications.enums import ChannelType, DeliveryStatus
from app.modules.notifications.models import NotificationChannel, NotificationDelivery
from app.modules.notifications.schemas import (
    ALWAYS_DELIVER_EVENTS,
    THROTTLE_WINDOW_SECONDS,
    ChannelCreate,
    ChannelRead,
    ChannelUpdate,
    ConfirmRecipientResponse,
    DeliveryRead,
    NotificationPayload,
    is_valid_discord_webhook_url,
    is_valid_slack_webhook_url,
    normalize_generic_webhook_url,
)
from app.modules.notifications.slack import (
    build_slack_payload,
    mask_slack_webhook_url,
    send_slack_webhook,
)
from app.modules.notifications.webhook import (
    build_webhook_payload,
    mask_webhook_url,
    send_generic_webhook,
)
from app.modules.organizations import queries as org_queries
from app.modules.organizations.models import Membership, Organization
from app.modules.projects.models import Project
from app.modules.users.models import User
from app.workers.celery_app import celery_app

logger = structlog.get_logger(__name__)

_CONFIRM_TOKEN_TTL = timedelta(days=7)


def channel_matches_event(
    events: list[str],
    project_ids: list[UUID] | None,
    *,
    event_type: str,
    project_id: UUID | None,
) -> bool:
    """Return True if a channel subscribes to the event type and optional project filter."""
    if event_type not in events:
        return False
    return not (project_ids and (project_id is None or project_id not in project_ids))


def should_throttle_delivery(
    *,
    event_type: str,
    recent_sent_at: datetime | None,
    now: datetime,
) -> bool:
    """Return True if non-critical notification within 15m throttle window should be suppressed."""
    if event_type in ALWAYS_DELIVER_EVENTS:
        return False
    if recent_sent_at is None:
        return False
    return (now - recent_sent_at).total_seconds() < THROTTLE_WINDOW_SECONDS


def to_channel_read(channel: NotificationChannel) -> ChannelRead:
    """Serialize a NotificationChannel model without encrypted secrets."""
    return ChannelRead(
        id=channel.id,
        organization_id=channel.organization_id,
        type=channel.type,
        name=channel.name,
        config_preview=channel.config_preview,
        events=list(channel.events),
        project_ids=list(channel.project_ids) if channel.project_ids is not None else None,
        enabled=channel.enabled,
        created_by_user_id=channel.created_by_user_id,
        created_at=channel.created_at,
        updated_at=channel.updated_at,
    )


def to_delivery_read(delivery: NotificationDelivery) -> DeliveryRead:
    """Serialize a NotificationDelivery model."""
    return DeliveryRead(
        id=delivery.id,
        organization_id=delivery.organization_id,
        channel_id=delivery.channel_id,
        event_type=delivery.event_type,
        incident_id=delivery.incident_id,
        dedup_key=delivery.dedup_key,
        status=delivery.status,
        attempts=delivery.attempts,
        last_error=delivery.last_error,
        sent_at=delivery.sent_at,
        created_at=delivery.created_at,
    )


def _validate_project_ids(
    db: Session, org_id: UUID, project_ids: list[UUID] | None
) -> list[UUID] | None:
    if not project_ids:
        return None
    unique_ids = list(dict.fromkeys(project_ids))
    rows = db.scalars(
        select(Project.id).where(
            Project.organization_id == org_id,
            Project.id.in_(unique_ids),
            Project.deleted_at.is_(None),
        )
    ).all()
    if len(rows) != len(unique_ids):
        raise ValidationFailedError(
            message="One or more project_ids do not belong to this organization.",
            details={"fields": [{"field": "project_ids", "message": "Invalid project ID."}]},
        )
    return unique_ids


def _org_member_emails(db: Session, org_id: UUID) -> set[str]:
    rows = db.scalars(
        select(func.lower(User.email))
        .join(Membership, Membership.user_id == User.id)
        .where(Membership.organization_id == org_id)
    ).all()
    return {str(email) for email in rows if email}


def _build_email_recipients_state(
    db: Session,
    *,
    org_id: UUID,
    channel_id: UUID,
    emails: list[str],
    existing_config: dict[str, Any] | None = None,
) -> tuple[list[dict[str, Any]], list[tuple[str, str]]]:
    """Build stored recipient entries and return (entries, pending_confirmations)."""
    member_emails = _org_member_emails(db, org_id)
    existing_map: dict[str, dict[str, Any]] = {}
    if existing_config and isinstance(existing_config.get("recipients"), list):
        for item in existing_config["recipients"]:
            if isinstance(item, dict) and item.get("email"):
                existing_map[str(item["email"]).lower()] = item

    now = utcnow()
    entries: list[dict[str, Any]] = []
    pending_confirmations: list[tuple[str, str]] = []

    for email in emails:
        prior = existing_map.get(email)
        if email in member_emails:
            entries.append(
                {
                    "email": email,
                    "confirmed": True,
                    "confirmed_at": format_iso_utc(now),
                    "token_hash": None,
                    "token_expires_at": None,
                }
            )
        elif prior is not None and prior.get("confirmed") is True:
            entries.append(
                {
                    "email": email,
                    "confirmed": True,
                    "confirmed_at": prior.get("confirmed_at") or format_iso_utc(now),
                    "token_hash": None,
                    "token_expires_at": None,
                }
            )
        else:
            raw_token = f"{channel_id}.{generate_token(24)}"
            entries.append(
                {
                    "email": email,
                    "confirmed": False,
                    "confirmed_at": None,
                    "token_hash": hash_token(raw_token),
                    "token_expires_at": format_iso_utc(now + _CONFIRM_TOKEN_TTL),
                }
            )
            pending_confirmations.append((email, raw_token))

    return entries, pending_confirmations


def _schedule_confirmation_emails(
    db: Session,
    *,
    organization_name: str,
    channel_name: str,
    pending: list[tuple[str, str]],
) -> None:
    if not pending:
        return
    base_url = get_settings().public_app_url.rstrip("/")
    for recipient_email, raw_token in pending:
        confirm_url = f"{base_url}/confirm-recipient?token={raw_token}"

        def _enqueue(email: str = recipient_email, url: str = confirm_url) -> None:
            celery_app.send_task(
                "notifications.send_recipient_confirmation",
                args=[email, organization_name, channel_name, url],
                queue="notifications",
            )

        after_commit(db, _enqueue)


def create_channel(
    db: Session,
    *,
    org: Organization,
    actor: User,
    data: ChannelCreate,
    request_ctx: AuditRequestContext | None = None,
) -> NotificationChannel:
    """Create a notification channel with encrypted secrets and optional opt-in tokens."""
    settings = get_settings()
    max_channels = org_queries.get_org_resource_limit(
        db,
        organization_id=org.id,
        limit_key="notification_channels_per_organization",
        default_value=settings.limit_notification_channels_per_org,
    )
    current_count = notification_queries.count_channels_for_org(db, org.id)
    if current_count >= max_channels:
        raise LimitReachedError(
            f"Organizations may have at most {max_channels} notification channels."
        )

    valid_project_ids = _validate_project_ids(db, org.id, data.project_ids)
    channel_id = uuid4()
    pending_confirmations: list[tuple[str, str]] = []

    if data.type == ChannelType.EMAIL:
        entries, pending_confirmations = _build_email_recipients_state(
            db,
            org_id=org.id,
            channel_id=channel_id,
            emails=data.recipients or [],
        )
        config_dict: dict[str, Any] = {"recipients": entries}
        preview = format_email_preview(entries)
    elif data.type == ChannelType.DISCORD:
        webhook_url = data.webhook_url or ""
        config_dict = {"webhook_url": webhook_url}
        preview = mask_discord_webhook_url(webhook_url)
    elif data.type == ChannelType.SLACK:
        webhook_url = data.webhook_url or ""
        config_dict = {"webhook_url": webhook_url}
        preview = mask_slack_webhook_url(webhook_url)
    else:
        webhook_url = data.webhook_url or ""
        config_dict = {"webhook_url": webhook_url}
        if data.signing_secret:
            config_dict["signing_secret"] = data.signing_secret
        preview = mask_webhook_url(webhook_url)
        if data.signing_secret:
            preview = f"{preview} [signed]"[:200]

    channel = NotificationChannel(
        id=channel_id,
        organization_id=org.id,
        type=data.type,
        name=data.name,
        config_encrypted=encrypt_json(config_dict),
        config_preview=preview,
        events=list(data.events),
        project_ids=valid_project_ids,
        enabled=data.enabled,
        created_by_user_id=actor.id,
    )
    db.add(channel)
    db.flush()

    audit_service.record(
        db,
        organization_id=org.id,
        actor_type=ActorType.USER,
        actor_user_id=actor.id,
        action="notification_channel.created",
        target_type="notification_channel",
        target_id=str(channel.id),
        metadata={"type": channel.type.value, "name": channel.name},
        request_ctx=request_ctx,
    )

    _schedule_confirmation_emails(
        db,
        organization_name=org.name,
        channel_name=channel.name,
        pending=pending_confirmations,
    )
    return channel


def update_channel(
    db: Session,
    *,
    channel: NotificationChannel,
    actor: User,
    data: ChannelUpdate,
    request_ctx: AuditRequestContext | None = None,
) -> NotificationChannel:
    """Update notification channel configuration, preserving confirmed recipient state."""
    if data.name is not None:
        channel.name = data.name
    if data.events is not None:
        channel.events = list(data.events)
    if "project_ids" in data.model_fields_set:
        channel.project_ids = _validate_project_ids(db, channel.organization_id, data.project_ids)
    if data.enabled is not None:
        channel.enabled = data.enabled

    pending_confirmations: list[tuple[str, str]] = []
    if data.recipients is not None:
        if channel.type != ChannelType.EMAIL:
            raise ValidationFailedError(
                message="recipients can only be updated on email channels.",
                details={
                    "fields": [{"field": "recipients", "message": "Invalid for channel type."}]
                },
            )
        existing_config = decrypt_json(channel.config_encrypted)
        entries, pending_confirmations = _build_email_recipients_state(
            db,
            org_id=channel.organization_id,
            channel_id=channel.id,
            emails=data.recipients,
            existing_config=existing_config if isinstance(existing_config, dict) else None,
        )
        channel.config_encrypted = encrypt_json({"recipients": entries})
        channel.config_preview = format_email_preview(entries)

    if data.webhook_url is not None or data.signing_secret is not None:
        if channel.type == ChannelType.EMAIL:
            raise ValidationFailedError(
                message="webhook_url and signing_secret are not valid on email channels.",
                details={
                    "fields": [{"field": "webhook_url", "message": "Invalid for channel type."}]
                },
            )
        if data.signing_secret is not None and channel.type != ChannelType.WEBHOOK:
            raise ValidationFailedError(
                message="signing_secret is only valid on generic webhook channels.",
                details={
                    "fields": [{"field": "signing_secret", "message": "Invalid for channel type."}]
                },
            )

        existing_raw = decrypt_json(channel.config_encrypted)
        existing_cfg = dict(existing_raw) if isinstance(existing_raw, dict) else {}
        next_url = str(existing_cfg.get("webhook_url", ""))
        if data.webhook_url is not None:
            if channel.type == ChannelType.DISCORD:
                if not is_valid_discord_webhook_url(data.webhook_url):
                    raise ValidationFailedError(
                        message=(
                            "Discord webhook_url must match "
                            "https://discord.com/api/webhooks/<id>/<token>."
                        ),
                        details={
                            "fields": [
                                {"field": "webhook_url", "message": "Invalid Discord webhook URL."}
                            ]
                        },
                    )
                next_url = data.webhook_url
            elif channel.type == ChannelType.SLACK:
                if not is_valid_slack_webhook_url(data.webhook_url):
                    raise ValidationFailedError(
                        message=(
                            "Slack webhook_url must match "
                            "https://hooks.slack.com/services/<T>/<B>/<token>."
                        ),
                        details={
                            "fields": [
                                {"field": "webhook_url", "message": "Invalid Slack webhook URL."}
                            ]
                        },
                    )
                next_url = data.webhook_url
            else:
                try:
                    next_url = normalize_generic_webhook_url(data.webhook_url)
                except ValueError as exc:
                    raise ValidationFailedError(
                        message=str(exc),
                        details={"fields": [{"field": "webhook_url", "message": str(exc)}]},
                    ) from exc

        updated_cfg: dict[str, Any] = {"webhook_url": next_url}
        if channel.type == ChannelType.WEBHOOK:
            secret_val = (
                data.signing_secret
                if data.signing_secret is not None
                else existing_cfg.get("signing_secret")
            )
            if secret_val:
                updated_cfg["signing_secret"] = str(secret_val)
            preview = mask_webhook_url(next_url)
            channel.config_preview = (
                f"{preview} [signed]"[:200] if updated_cfg.get("signing_secret") else preview
            )
        elif channel.type == ChannelType.SLACK:
            channel.config_preview = mask_slack_webhook_url(next_url)
        else:
            channel.config_preview = mask_discord_webhook_url(next_url)

        channel.config_encrypted = encrypt_json(updated_cfg)

    db.flush()

    audit_service.record(
        db,
        organization_id=channel.organization_id,
        actor_type=ActorType.USER,
        actor_user_id=actor.id,
        action="notification_channel.updated",
        target_type="notification_channel",
        target_id=str(channel.id),
        metadata={"type": channel.type.value, "enabled": channel.enabled},
        request_ctx=request_ctx,
    )

    if pending_confirmations:
        org = db.get(Organization, channel.organization_id)
        org_name = org.name if org is not None else "StackWatch"
        _schedule_confirmation_emails(
            db,
            organization_name=org_name,
            channel_name=channel.name,
            pending=pending_confirmations,
        )

    return channel


def delete_channel(
    db: Session,
    *,
    channel: NotificationChannel,
    actor: User,
    request_ctx: AuditRequestContext | None = None,
) -> None:
    """Delete a notification channel and record an audit event."""
    channel_id = channel.id
    org_id = channel.organization_id
    channel_type = channel.type.value
    channel_name = channel.name

    audit_service.record(
        db,
        organization_id=org_id,
        actor_type=ActorType.USER,
        actor_user_id=actor.id,
        action="notification_channel.deleted",
        target_type="notification_channel",
        target_id=str(channel_id),
        metadata={"type": channel_type, "name": channel_name},
        request_ctx=request_ctx,
    )
    db.delete(channel)
    db.flush()


def confirm_recipient(db: Session, *, raw_token: str) -> ConfirmRecipientResponse:
    """Verify a non-member email opt-in token and mark the recipient confirmed."""
    cleaned = raw_token.strip()
    if "." not in cleaned:
        raise BadRequestError(
            code="invalid_token",
            message="Invalid or expired confirmation token.",
        )

    channel_id_str, _ = cleaned.split(".", 1)
    try:
        channel_id = UUID(channel_id_str)
    except ValueError as exc:
        raise BadRequestError(
            code="invalid_token",
            message="Invalid or expired confirmation token.",
        ) from exc

    channel = db.get(NotificationChannel, channel_id)
    if channel is None or channel.type != ChannelType.EMAIL:
        raise BadRequestError(
            code="invalid_token",
            message="Invalid or expired confirmation token.",
        )

    config = decrypt_json(channel.config_encrypted)
    if not isinstance(config, dict) or not isinstance(config.get("recipients"), list):
        raise BadRequestError(
            code="invalid_token",
            message="Invalid or expired confirmation token.",
        )

    now = utcnow()
    presented_hash = hash_token(cleaned)
    matched_email: str | None = None
    updated_entries: list[dict[str, Any]] = []

    for item in config["recipients"]:
        if not isinstance(item, dict):
            continue
        stored_hash = item.get("token_hash")
        expires_raw = item.get("token_expires_at")
        if isinstance(stored_hash, str) and constant_time_compare(presented_hash, stored_hash):
            if not isinstance(expires_raw, str) or parse_dt(expires_raw) < now:
                raise BadRequestError(
                    code="token_expired",
                    message="This confirmation token has expired.",
                )
            matched_email = str(item.get("email", ""))
            updated_entries.append(
                {
                    "email": matched_email,
                    "confirmed": True,
                    "confirmed_at": format_iso_utc(now),
                    "token_hash": None,
                    "token_expires_at": None,
                }
            )
        else:
            updated_entries.append(item)

    if matched_email is None:
        raise BadRequestError(
            code="invalid_token",
            message="Invalid or expired confirmation token.",
        )

    channel.config_encrypted = encrypt_json({"recipients": updated_entries})
    channel.config_preview = format_email_preview(updated_entries)
    db.flush()

    return ConfirmRecipientResponse(
        confirmed=True,
        email=matched_email,
        channel_id=channel.id,
    )


def send_test_notification(
    db: Session,
    *,
    channel: NotificationChannel,
    org: Organization,
) -> NotificationDelivery:
    """Queue a test notification delivery for the specified channel."""
    now = utcnow()
    settings = get_settings()
    payload = NotificationPayload(
        event_type="channel.test",
        organization_name=org.name,
        organization_slug=org.slug,
        project_name="Workspace",
        monitor_name="Test notification",
        incident_id=None,
        title=f"Test alert for {channel.name}",
        severity="info",
        status="test",
        summary=(
            f"This is a test notification sent to channel '{channel.name}' "
            f"in organization '{org.name}'."
        ),
        occurred_at=format_iso_utc(now),
        incident_url=f"{settings.public_app_url.rstrip('/')}/o/{org.slug}/settings/notifications",
    )

    delivery = NotificationDelivery(
        organization_id=org.id,
        channel_id=channel.id,
        event_type="channel.test",
        incident_id=None,
        dedup_key=f"test:{channel.id}:{uuid4()}",
        status=DeliveryStatus.QUEUED,
        attempts=0,
    )
    db.add(delivery)
    db.flush()

    delivery_id = delivery.id
    payload_dict = asdict(payload)
    after_commit(
        db,
        lambda: celery_app.send_task(
            "notifications.deliver",
            args=[str(delivery_id), payload_dict],
            queue="notifications",
        ),
    )
    return delivery


_FALLBACK_DEFAULT_EVENTS = frozenset(
    {
        "incident.opened",
        "incident.resolved",
        "regression.detected",
        "deployment.failed",
        "ssl.expiring",
    }
)


def _resolve_verified_owner_emails(db: Session, organization_id: UUID) -> list[str]:
    mem_tbl = table(
        "memberships",
        column("organization_id"),
        column("user_id"),
        column("role"),
    )
    users_tbl = table(
        "users",
        column("id"),
        column("email"),
        column("email_verified_at"),
        column("is_active"),
    )
    rows = db.scalars(
        select(users_tbl.c.email)
        .join(mem_tbl, mem_tbl.c.user_id == users_tbl.c.id)
        .where(
            mem_tbl.c.organization_id == organization_id,
            cast(mem_tbl.c.role, String) == "owner",
            users_tbl.c.email_verified_at.is_not(None),
            users_tbl.c.is_active.is_(True),
        )
    ).all()
    seen: set[str] = set()
    emails: list[str] = []
    for raw in rows:
        if isinstance(raw, str) and raw.strip():
            lowered = raw.strip().lower()
            if lowered not in seen:
                seen.add(lowered)
                emails.append(lowered)
    return emails


def _acquire_fallback_alert_slot(
    *,
    organization_id: UUID,
    project_id: UUID | None,
    event_type: str,
    dedup_key: str,
) -> bool:
    """Apply dedup and 5-minute project burst cooldown via Redis for fallback owner emails."""
    dedup_redis_key = f"notify:fallback:dedup:{organization_id}:{dedup_key}"
    burst_key: str | None = None
    if project_id is not None and event_type in ("incident.opened", "incident.resolved"):
        burst_key = f"notify:fallback:burst:{organization_id}:{project_id}:{event_type}"

    client = optional_redis_client()
    if client is None:
        # No Redis (free tier): de-duplicate in-process instead of sending duplicates.
        if not local_store.set_nx(dedup_redis_key, 86400):
            return False
        return burst_key is None or local_store.set_nx(burst_key, 300)
    try:
        if not client.set(dedup_redis_key, "1", nx=True, ex=86400):
            return False
        return burst_key is None or bool(client.set(burst_key, "1", nx=True, ex=300))
    except RedisError:
        return True
    finally:
        client.close()


def enqueue_for_event(
    db: Session,
    *,
    organization_id: UUID,
    event_type: str,
    incident_id: UUID | None,
    project_id: UUID | None,
    dedup_key: str,
    payload: NotificationPayload,
) -> int:
    """Enqueue deliveries for matching channels or fall back to verified owner emails."""
    all_channels = db.scalars(
        select(NotificationChannel).where(
            NotificationChannel.organization_id == organization_id,
        )
    ).all()

    now = utcnow()
    payload_dict = asdict(payload)

    if not all_channels:
        if event_type not in _FALLBACK_DEFAULT_EVENTS:
            return 0
        recipients = _resolve_verified_owner_emails(db, organization_id)
        if not recipients:
            return 0
        if not _acquire_fallback_alert_slot(
            organization_id=organization_id,
            project_id=project_id,
            event_type=event_type,
            dedup_key=dedup_key,
        ):
            return 0

        def _dispatch_fallback(
            recips: list[str] = recipients, data: dict[str, Any] = payload_dict
        ) -> None:
            celery_app.send_task(
                "notifications.deliver_fallback_email",
                args=[recips, data],
                queue="notifications",
            )

        after_commit(db, _dispatch_fallback)
        return 1

    channels = [c for c in all_channels if c.enabled]
    enqueued_count = 0

    for channel in channels:
        if not channel_matches_event(
            list(channel.events),
            list(channel.project_ids) if channel.project_ids is not None else None,
            event_type=event_type,
            project_id=project_id,
        ):
            continue

        recent_sent_at: datetime | None = None
        if incident_id is not None:
            recent_sent_at = db.scalar(
                select(NotificationDelivery.sent_at)
                .where(
                    NotificationDelivery.channel_id == channel.id,
                    NotificationDelivery.incident_id == incident_id,
                    NotificationDelivery.status == DeliveryStatus.SENT,
                    NotificationDelivery.sent_at.is_not(None),
                )
                .order_by(NotificationDelivery.sent_at.desc())
                .limit(1)
            )

        throttled = should_throttle_delivery(
            event_type=event_type,
            recent_sent_at=recent_sent_at,
            now=now,
        )
        if (
            not throttled
            and project_id is not None
            and event_type in ("incident.opened", "incident.resolved")
        ):
            inc_tbl = table("incidents", column("id"), column("project_id"))
            burst_cutoff = now - timedelta(minutes=5)
            recent_project_alert = db.scalar(
                select(NotificationDelivery.id)
                .join(inc_tbl, inc_tbl.c.id == NotificationDelivery.incident_id)
                .where(
                    NotificationDelivery.channel_id == channel.id,
                    NotificationDelivery.event_type == event_type,
                    NotificationDelivery.status.in_((DeliveryStatus.SENT, DeliveryStatus.QUEUED)),
                    NotificationDelivery.created_at >= burst_cutoff,
                    inc_tbl.c.project_id == project_id,
                )
                .limit(1)
            )
            if recent_project_alert is not None:
                throttled = True
        initial_status = DeliveryStatus.THROTTLED if throttled else DeliveryStatus.QUEUED

        delivery_id = uuid4()
        insert_stmt = (
            pg_insert(NotificationDelivery)
            .values(
                id=delivery_id,
                organization_id=organization_id,
                channel_id=channel.id,
                event_type=event_type,
                incident_id=incident_id,
                dedup_key=dedup_key,
                status=initial_status,
                attempts=0,
            )
            .on_conflict_do_nothing(
                index_elements=["channel_id", "dedup_key"],
            )
            .returning(NotificationDelivery.id)
        )
        inserted_id = db.scalar(insert_stmt)
        if inserted_id is None:
            continue

        if not throttled:
            enqueued_count += 1
            did_str = str(inserted_id)

            def _dispatch(target_id: str = did_str) -> None:
                celery_app.send_task(
                    "notifications.deliver",
                    args=[target_id, payload_dict],
                    queue="notifications",
                )

            after_commit(db, _dispatch)

    return enqueued_count


def deliver_notification(
    db: Session,
    *,
    delivery_id: UUID,
    payload_data: dict[str, Any],
) -> None:
    """Execute delivery for a queued NotificationDelivery record."""
    delivery = db.get(NotificationDelivery, delivery_id)
    if delivery is None:
        return
    if delivery.status in (DeliveryStatus.SENT, DeliveryStatus.THROTTLED):
        return

    channel = db.get(NotificationChannel, delivery.channel_id)
    if channel is None:
        delivery.status = DeliveryStatus.FAILED
        delivery.last_error = "Notification channel was deleted."
        db.commit()
        return

    delivery.attempts += 1
    config = decrypt_json(channel.config_encrypted)
    if not isinstance(config, dict):
        delivery.status = DeliveryStatus.FAILED
        delivery.last_error = "Corrupt channel configuration."
        db.commit()
        return

    payload = NotificationPayload(
        event_type=str(payload_data.get("event_type", delivery.event_type)),
        organization_name=str(payload_data.get("organization_name", "StackWatch")),
        organization_slug=str(payload_data.get("organization_slug", "")),
        project_name=str(payload_data.get("project_name", "Project")),
        monitor_name=str(payload_data.get("monitor_name", "Monitor")),
        incident_id=str(payload_data["incident_id"]) if payload_data.get("incident_id") else None,
        title=str(payload_data.get("title", "StackWatch alert")),
        severity=str(payload_data.get("severity", "info")),
        status=str(payload_data.get("status", "open")),
        summary=str(payload_data.get("summary", "")),
        occurred_at=str(payload_data.get("occurred_at", format_iso_utc(utcnow()))),
        incident_url=str(payload_data.get("incident_url", "")),
    )

    try:
        if channel.type == ChannelType.EMAIL:
            confirmed = get_confirmed_emails(config)
            if not confirmed:
                delivery.status = DeliveryStatus.FAILED
                delivery.last_error = "No confirmed email recipients configured."
                db.commit()
                return
            subject = build_incident_email_subject(payload)
            body = build_incident_email_body(payload)
            html_body = build_incident_email_html(payload)
            db.commit()
            send_smtp_emails(confirmed, subject=subject, body=body, html_body=html_body)
        elif channel.type == ChannelType.DISCORD:
            webhook_url = str(config.get("webhook_url", ""))
            embed = build_discord_embed_payload(payload)
            db.commit()
            send_discord_webhook(webhook_url, embed)
        elif channel.type == ChannelType.SLACK:
            webhook_url = str(config.get("webhook_url", ""))
            slack_body = build_slack_payload(payload)
            db.commit()
            send_slack_webhook(webhook_url, slack_body)
        elif channel.type == ChannelType.WEBHOOK:
            webhook_url = str(config.get("webhook_url", ""))
            raw_secret = config.get("signing_secret")
            signing_secret = str(raw_secret) if raw_secret else None
            wh_body = build_webhook_payload(payload)
            allow_private = get_settings().check_allow_private_targets
            db.commit()
            send_generic_webhook(
                webhook_url,
                wh_body,
                signing_secret=signing_secret,
                allow_private=allow_private,
            )
    except ExternalServiceError as exc:
        delivery = db.get(NotificationDelivery, delivery_id)
        if delivery is not None:
            delivery.status = DeliveryStatus.FAILED
            delivery.last_error = str(exc)[:500]
            db.commit()
        raise

    delivery = db.get(NotificationDelivery, delivery_id)
    if delivery is not None:
        delivery.status = DeliveryStatus.SENT
        delivery.last_error = None
        delivery.sent_at = utcnow()
        db.commit()


def deliver_fallback_email(*, recipients: list[str], payload_data: dict[str, Any]) -> None:
    """Send an automatic alert email directly to verified workspace owner(s)."""
    if not recipients:
        return
    payload = NotificationPayload(
        event_type=str(payload_data.get("event_type", "incident.opened")),
        organization_name=str(payload_data.get("organization_name", "StackWatch")),
        organization_slug=str(payload_data.get("organization_slug", "")),
        project_name=str(payload_data.get("project_name", "Project")),
        monitor_name=str(payload_data.get("monitor_name", "Monitor")),
        incident_id=str(payload_data["incident_id"]) if payload_data.get("incident_id") else None,
        title=str(payload_data.get("title", "StackWatch alert")),
        severity=str(payload_data.get("severity", "info")),
        status=str(payload_data.get("status", "open")),
        summary=str(payload_data.get("summary", "")),
        occurred_at=str(payload_data.get("occurred_at", format_iso_utc(utcnow()))),
        incident_url=str(payload_data.get("incident_url", "")),
    )
    subject = build_incident_email_subject(payload)
    body = build_incident_email_body(payload)
    html_body = build_incident_email_html(payload)
    send_smtp_emails(recipients, subject=subject, body=body, html_body=html_body)


def send_recipient_confirmation_email(
    *,
    to_email: str,
    organization_name: str,
    channel_name: str,
    confirm_url: str,
) -> None:
    """Send opt-in confirmation email to a non-member notification recipient."""
    body = render_notification_template(
        "confirm_recipient",
        {
            "organization_name": organization_name,
            "channel_name": channel_name,
            "confirm_url": confirm_url,
        },
    )
    html_body = build_confirm_recipient_email_html(
        organization_name=organization_name,
        channel_name=channel_name,
        confirm_url=confirm_url,
    )
    send_smtp_emails(
        [to_email],
        subject=f"[StackWatch] Confirm alert notifications for {organization_name}",
        body=body,
        html_body=html_body,
    )
    send_smtp_emails(
        [to_email],
        subject=f"Confirm StackWatch alerts for {organization_name}",
        body=body,
    )
