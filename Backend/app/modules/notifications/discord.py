"""Discord webhook sender and URL masking helpers."""

from __future__ import annotations

from typing import Any

import httpx
import structlog

from app.core.errors import ExternalServiceError
from app.core.http_client import external_client
from app.modules.notifications.schemas import NotificationPayload, is_valid_discord_webhook_url

logger = structlog.get_logger(__name__)

_SEVERITY_COLORS: dict[str, int] = {
    "critical": 0xDC2626,  # red-600
    "major": 0xEA580C,  # orange-600
    "minor": 0xCA8A04,  # yellow-600
    "resolved": 0x16A34A,  # green-600
    "info": 0x2563EB,  # blue-600
}


def mask_discord_webhook_url(url: str) -> str:
    """Mask the secret token suffix of a Discord webhook URL for safe UI display."""
    cleaned = url.strip()
    if "/" not in cleaned:
        return "discord.com/api/webhooks/***"
    base, token = cleaned.rsplit("/", 1)
    suffix = token[-4:] if len(token) >= 4 else "****"
    return f"{base}/••••{suffix}"[:200]


def build_discord_embed_payload(payload: NotificationPayload) -> dict[str, Any]:
    """Construct a safe Discord webhook JSON body with zero secret leakage."""
    if payload.status == "resolved":
        color = _SEVERITY_COLORS["resolved"]
    else:
        color = _SEVERITY_COLORS.get(payload.severity.lower(), _SEVERITY_COLORS["info"])

    embed: dict[str, Any] = {
        "title": f"[{payload.severity.upper()}] {payload.title}"[:256],
        "description": payload.summary[:1024],
        "color": color,
        "fields": [
            {"name": "Organization", "value": payload.organization_name[:256], "inline": True},
            {"name": "Project", "value": payload.project_name[:256], "inline": True},
            {"name": "Monitor", "value": payload.monitor_name[:256], "inline": True},
            {"name": "Event", "value": payload.event_type, "inline": True},
            {"name": "Status", "value": payload.status, "inline": True},
        ],
        "timestamp": payload.occurred_at,
    }
    if payload.incident_url:
        embed["url"] = payload.incident_url

    return {
        "username": "StackWatch",
        "embeds": [embed],
    }


def send_discord_webhook(webhook_url: str, body: dict[str, Any]) -> None:
    """POST an embed payload to a validated Discord webhook URL."""
    if not is_valid_discord_webhook_url(webhook_url):
        raise ValueError("Invalid Discord webhook URL.")

    try:
        with external_client(timeout_s=10.0) as client:
            response = client.post(webhook_url, json=body)
    except httpx.HTTPError as exc:
        logger.warning("notifications.discord_transport_error", error=str(exc))
        raise ExternalServiceError("Discord webhook delivery failed.") from exc

    if response.status_code < 200 or response.status_code >= 300:
        logger.warning(
            "notifications.discord_http_error",
            status_code=response.status_code,
        )
        raise ExternalServiceError(f"Discord webhook returned HTTP {response.status_code}.")
