"""Slack incoming webhook sender and URL masking helpers."""

from __future__ import annotations

from typing import Any

import httpx
import structlog

from app.core.errors import ExternalServiceError
from app.core.http_client import external_client
from app.modules.notifications.schemas import NotificationPayload, is_valid_slack_webhook_url

logger = structlog.get_logger(__name__)

_SEVERITY_HEX: dict[str, str] = {
    "critical": "#dc2626",
    "major": "#ea580c",
    "minor": "#ca8a04",
    "resolved": "#16a34a",
    "info": "#2563eb",
}


def mask_slack_webhook_url(url: str) -> str:
    """Mask the secret token suffix of a Slack incoming webhook URL for safe display."""
    cleaned = url.strip()
    if "/" not in cleaned:
        return "hooks.slack.com/services/***"
    base, token = cleaned.rsplit("/", 1)
    suffix = token[-4:] if len(token) >= 4 else "****"
    return f"{base}/••••{suffix}"[:200]


def build_slack_payload(payload: NotificationPayload) -> dict[str, Any]:
    """Construct a sanitized Slack attachment payload with zero secret leakage."""
    if payload.status == "resolved":
        color = _SEVERITY_HEX["resolved"]
    else:
        color = _SEVERITY_HEX.get(payload.severity.lower(), _SEVERITY_HEX["info"])

    title_line = f"[{payload.severity.upper()}] {payload.title}"
    attachment: dict[str, Any] = {
        "color": color,
        "title": title_line[:256],
        "text": payload.summary[:1500],
        "fields": [
            {"title": "Organization", "value": payload.organization_name[:120], "short": True},
            {"title": "Project", "value": payload.project_name[:120], "short": True},
            {"title": "Monitor", "value": payload.monitor_name[:120], "short": True},
            {"title": "Status", "value": payload.status, "short": True},
        ],
        "footer": f"StackWatch · {payload.event_type}",
    }
    if payload.incident_url:
        attachment["title_link"] = payload.incident_url

    return {"text": title_line[:256], "attachments": [attachment]}


def send_slack_webhook(webhook_url: str, body: dict[str, Any]) -> None:
    """POST a formatted alert payload to a validated Slack incoming webhook URL."""
    if not is_valid_slack_webhook_url(webhook_url):
        raise ValueError("Invalid Slack webhook URL.")

    try:
        with external_client(timeout_s=10.0) as client:
            response = client.post(webhook_url, json=body)
    except httpx.HTTPError as exc:
        logger.warning("notifications.slack_transport_error", error=str(exc))
        raise ExternalServiceError("Slack webhook delivery failed.") from exc

    if response.status_code < 200 or response.status_code >= 300:
        logger.warning(
            "notifications.slack_http_error",
            status_code=response.status_code,
        )
        raise ExternalServiceError(f"Slack webhook returned HTTP {response.status_code}.")
