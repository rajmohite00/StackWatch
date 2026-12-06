"""Notification channels, recipient opt-in confirmation, and delivery log API routes."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.deps import (
    ChannelContext,
    OrgContext,
    get_request_context,
    load_channel_for_user,
    require_org_role,
)
from app.core.errors import BadRequestError
from app.core.pagination import Page, SingleResponse, decode_cursor, encode_cursor
from app.core.ratelimit import rate_limit_dependency
from app.core.time import format_iso_utc, parse_dt
from app.modules.audit.schemas import AuditRequestContext
from app.modules.notifications import queries as notification_queries
from app.modules.notifications import service as notifications_service
from app.modules.notifications.enums import DeliveryStatus
from app.modules.notifications.schemas import (
    ChannelCreate,
    ChannelRead,
    ChannelUpdate,
    ConfirmRecipientRequest,
    ConfirmRecipientResponse,
    DeliveryRead,
    TestNotificationResponse,
)
from app.modules.organizations.enums import MembershipRole

router = APIRouter(tags=["notifications"])


@router.get(
    "/organizations/{org_id}/notification-channels",
    response_model=SingleResponse[list[ChannelRead]],
)
def list_notification_channels(
    ctx: OrgContext = Depends(require_org_role(MembershipRole.MEMBER)),
    db: Session = Depends(get_db),
) -> SingleResponse[list[ChannelRead]]:
    """List notification channels for an organization with masked previews."""
    channels = notification_queries.list_channels_for_org(db, ctx.organization.id)
    return SingleResponse(data=[notifications_service.to_channel_read(c) for c in channels])


@router.post(
    "/organizations/{org_id}/notification-channels",
    status_code=status.HTTP_201_CREATED,
    response_model=SingleResponse[ChannelRead],
)
def create_notification_channel(
    payload: ChannelCreate,
    ctx: OrgContext = Depends(require_org_role(MembershipRole.ADMIN)),
    db: Session = Depends(get_db),
    request_ctx: AuditRequestContext = Depends(get_request_context),
) -> SingleResponse[ChannelRead]:
    """Create a notification channel for an organization."""
    channel = notifications_service.create_channel(
        db,
        org=ctx.organization,
        actor=ctx.user,
        data=payload,
        request_ctx=request_ctx,
    )
    return SingleResponse(data=notifications_service.to_channel_read(channel))


@router.patch(
    "/notification-channels/{channel_id}",
    response_model=SingleResponse[ChannelRead],
)
def update_notification_channel(
    payload: ChannelUpdate,
    ctx: ChannelContext = Depends(load_channel_for_user(MembershipRole.ADMIN)),
    db: Session = Depends(get_db),
    request_ctx: AuditRequestContext = Depends(get_request_context),
) -> SingleResponse[ChannelRead]:
    """Update an existing notification channel."""
    updated = notifications_service.update_channel(
        db,
        channel=ctx.channel,
        actor=ctx.user,
        data=payload,
        request_ctx=request_ctx,
    )
    return SingleResponse(data=notifications_service.to_channel_read(updated))


@router.delete(
    "/notification-channels/{channel_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_model=None,
)
def delete_notification_channel(
    ctx: ChannelContext = Depends(load_channel_for_user(MembershipRole.ADMIN)),
    db: Session = Depends(get_db),
    request_ctx: AuditRequestContext = Depends(get_request_context),
) -> Response:
    """Delete a notification channel."""
    notifications_service.delete_channel(
        db,
        channel=ctx.channel,
        actor=ctx.user,
        request_ctx=request_ctx,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/notification-channels/{channel_id}/test",
    response_model=SingleResponse[TestNotificationResponse],
    dependencies=[
        Depends(
            rate_limit_dependency(
                scope="test_notification",
                limit=5,
                window_seconds=60,
                key_fn=lambda req: str(req.path_params.get("channel_id", "unknown")),
            )
        )
    ],
)
def test_notification_channel(
    ctx: ChannelContext = Depends(load_channel_for_user(MembershipRole.ADMIN)),
    db: Session = Depends(get_db),
) -> SingleResponse[TestNotificationResponse]:
    """Send a test notification through the specified channel."""
    delivery = notifications_service.send_test_notification(
        db,
        channel=ctx.channel,
        org=ctx.organization,
    )
    return SingleResponse(
        data=TestNotificationResponse(delivery_id=delivery.id, status=delivery.status)
    )


@router.post(
    "/notification-recipients/confirm",
    response_model=SingleResponse[ConfirmRecipientResponse],
    dependencies=[
        Depends(
            rate_limit_dependency(
                scope="confirm_recipient",
                limit=10,
                window_seconds=3600,
            )
        )
    ],
)
def confirm_notification_recipient(
    payload: ConfirmRecipientRequest,
    db: Session = Depends(get_db),
) -> SingleResponse[ConfirmRecipientResponse]:
    """Confirm a non-member email recipient opt-in token."""
    result = notifications_service.confirm_recipient(db, raw_token=payload.token)
    return SingleResponse(data=result)


@router.get(
    "/organizations/{org_id}/notification-deliveries",
    response_model=Page[DeliveryRead],
)
def list_notification_deliveries(
    ctx: OrgContext = Depends(require_org_role(MembershipRole.MEMBER)),
    db: Session = Depends(get_db),
    channel_id: UUID | None = Query(default=None),
    delivery_status: DeliveryStatus | None = Query(default=None, alias="status"),
    cursor: str | None = Query(default=None),
    limit: int = Query(default=25, ge=1, le=100),
) -> Page[DeliveryRead]:
    """List recent notification deliveries for an organization."""
    cursor_created_at = None
    cursor_id = None
    if cursor:
        parsed = decode_cursor(cursor)
        raw_dt = parsed.get("created_at")
        raw_id = parsed.get("id")
        if not isinstance(raw_dt, str) or not isinstance(raw_id, str):
            raise BadRequestError(code="bad_request", message="Invalid pagination cursor.")
        try:
            cursor_created_at = parse_dt(raw_dt)
            cursor_id = UUID(raw_id)
        except ValueError as exc:
            raise BadRequestError(code="bad_request", message="Invalid pagination cursor.") from exc

    rows = notification_queries.list_deliveries_for_org(
        db,
        organization_id=ctx.organization.id,
        channel_id=channel_id,
        status=delivery_status,
        cursor_created_at=cursor_created_at,
        cursor_id=cursor_id,
        limit=limit,
    )
    has_more = len(rows) > limit
    page_items = rows[:limit]
    next_cursor = None
    if has_more and page_items:
        last = page_items[-1]
        next_cursor = encode_cursor(
            {"created_at": format_iso_utc(last.created_at), "id": str(last.id)}
        )

    return Page(
        data=[notifications_service.to_delivery_read(r) for r in page_items],
        next_cursor=next_cursor,
    )
