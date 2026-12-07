"""SMTP notification sender, email masking, and plain-text template rendering."""

from __future__ import annotations

import smtplib
from email.message import EmailMessage
from pathlib import Path
from string import Template
from typing import Any

import structlog

from app.core.config import get_settings
from app.core.errors import ExternalServiceError
from app.modules.notifications.schemas import NotificationPayload

logger = structlog.get_logger(__name__)

_TEMPLATES_DIR = Path(__file__).with_name("templates")


def mask_email(email: str) -> str:
    """Mask an email address for safe UI preview (e.g. a***@example.com)."""
    if "@" not in email:
        return "***"
    local, domain = email.split("@", 1)
    prefix = local[0] if local else "*"
    return f"{prefix}***@{domain}"


def format_email_preview(recipients: list[dict[str, Any]]) -> str:
    """Build a masked preview summary for an email channel's recipients."""
    parts: list[str] = []
    for item in recipients:
        masked = mask_email(str(item.get("email", "")))
        if item.get("confirmed") is True:
            parts.append(masked)
        else:
            parts.append(f"{masked} (pending)")
    return ", ".join(parts)[:200]


def get_confirmed_emails(config: dict[str, Any]) -> list[str]:
    """Return only confirmed recipient email addresses from decrypted channel config."""
    raw = config.get("recipients", [])
    if not isinstance(raw, list):
        return []
    return [
        str(item["email"])
        for item in raw
        if isinstance(item, dict) and item.get("confirmed") is True and item.get("email")
    ]


def render_notification_template(template_name: str, context: dict[str, str]) -> str:
    """Render a plain-text notification email template."""
    path = _TEMPLATES_DIR / f"{template_name}.txt"
    raw = path.read_text(encoding="utf-8")
    return Template(raw).safe_substitute(context)


def build_incident_email_subject(payload: NotificationPayload) -> str:
    """Format an alert email subject without exposing target secrets."""
    tag = (
        "RESOLVED"
        if payload.event_type == "incident.resolved" or payload.status == "resolved"
        else payload.severity.upper()
    )
    return f"[StackWatch][{tag}] {payload.organization_name} - {payload.title}"[:200]


def build_incident_email_body(payload: NotificationPayload) -> str:
    """Render plain-text incident notification email body."""
    return render_notification_template(
        "incident_alert",
        {
            "severity": payload.severity.upper(),
            "title": payload.title,
            "organization_name": payload.organization_name,
            "project_name": payload.project_name,
            "monitor_name": payload.monitor_name,
            "event_type": payload.event_type,
            "status": payload.status,
            "occurred_at": payload.occurred_at,
            "summary": payload.summary,
            "incident_url": payload.incident_url,
        },
    )


def send_smtp_emails(to_emails: list[str], *, subject: str, body: str) -> None:
    """Send an individual email to each confirmed recipient via configured SMTP."""
    if not to_emails:
        raise ValueError("No confirmed recipients available for email delivery.")

    settings = get_settings()
    try:
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15) as smtp:
            if settings.smtp_use_tls:
                smtp.starttls()
            username = settings.smtp_username.strip()
            password = settings.smtp_password.get_secret_value()
            if username:
                smtp.login(username, password)
            for recipient in to_emails:
                msg = EmailMessage()
                msg["From"] = settings.email_from
                msg["To"] = recipient
                msg["Subject"] = subject
                msg.set_content(body)
                smtp.send_message(msg)
    except OSError as exc:
        logger.warning("notifications.smtp_failed", error=str(exc))
        raise ExternalServiceError("SMTP notification delivery failed.") from exc
