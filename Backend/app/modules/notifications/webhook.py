"""SSRF-guarded generic JSON webhook sender with optional HMAC-SHA256 signing."""

from __future__ import annotations

import hashlib
import hmac
import json
import time
from typing import Any
from urllib.parse import urlsplit

import httpx
import structlog

from app.core.errors import BlockedTargetError, ExternalServiceError, ValidationFailedError
from app.core.http_client import safe_target_client
from app.core.netguard import resolve_and_check
from app.modules.notifications.schemas import NotificationPayload

logger = structlog.get_logger(__name__)


def mask_webhook_url(url: str) -> str:
    """Return a masked preview stripping query strings and long token path suffixes."""
    parts = urlsplit(url.strip())
    path = parts.path or "/"
    if len(path) > 20:
        path = f"{path[:12]}…{path[-4:]}"
    return f"{parts.scheme}://{parts.netloc}{path}"[:200]


def build_webhook_payload(payload: NotificationPayload) -> dict[str, Any]:
    """Construct a structured, sanitized JSON payload for generic webhooks."""
    return {
        "event_type": payload.event_type,
        "occurred_at": payload.occurred_at,
        "organization": {
            "name": payload.organization_name,
            "slug": payload.organization_slug,
        },
        "project": payload.project_name,
        "monitor": payload.monitor_name,
        "incident_id": payload.incident_id,
        "title": payload.title,
        "severity": payload.severity,
        "status": payload.status,
        "summary": payload.summary,
        "incident_url": payload.incident_url,
    }


def sign_webhook_body(body_bytes: bytes, secret: str, *, timestamp: int) -> str:
    """Compute v1 HMAC-SHA256 signature over '<timestamp>.<body>'."""
    signed_payload = f"{timestamp}.".encode() + body_bytes
    digest = hmac.new(secret.encode("utf-8"), signed_payload, hashlib.sha256).hexdigest()
    return f"v1={digest}"


def send_generic_webhook(
    webhook_url: str,
    body: dict[str, Any],
    *,
    signing_secret: str | None = None,
    allow_private: bool = False,
) -> None:
    """Resolve destination safely (SSRF-guarded) and POST JSON with optional HMAC signature."""
    try:
        resolved = resolve_and_check(webhook_url, allow_private=allow_private)
    except (BlockedTargetError, ValidationFailedError) as exc:
        raise ExternalServiceError(f"Webhook target rejected: {exc.message}") from exc

    body_bytes = json.dumps(body, separators=(",", ":"), sort_keys=True).encode("utf-8")
    headers: dict[str, str] = {
        "Content-Type": "application/json",
        "User-Agent": "StackWatch-Webhook/1.0",
        "X-StackWatch-Event": str(body.get("event_type", "unknown")),
    }
    if signing_secret:
        ts = int(time.time())
        headers["X-StackWatch-Timestamp"] = str(ts)
        headers["X-StackWatch-Signature"] = sign_webhook_body(
            body_bytes, signing_secret, timestamp=ts
        )

    try:
        with safe_target_client(resolved, timeout_s=10.0) as client:
            response = client.post(webhook_url, content=body_bytes, headers=headers)
    except httpx.HTTPError as exc:
        logger.warning("notifications.webhook_transport_error", error=str(exc))
        raise ExternalServiceError("Generic webhook delivery failed.") from exc

    if response.status_code < 200 or response.status_code >= 300:
        logger.warning(
            "notifications.webhook_http_error",
            status_code=response.status_code,
        )
        raise ExternalServiceError(f"Generic webhook returned HTTP {response.status_code}.")
