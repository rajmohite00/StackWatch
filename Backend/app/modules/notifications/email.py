"""SMTP notification sender, email masking, and plain-text template rendering."""

from __future__ import annotations

import smtplib
from email.message import EmailMessage
from pathlib import Path
from string import Template
from typing import Any

import structlog

from app.core.config import get_settings
from app.core.email_layout import render_email_html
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


def build_incident_email_html(payload: NotificationPayload) -> str:
    """Render branded HTML incident alert card alongside plain-text fallback."""
    is_resolved = payload.event_type == "incident.resolved" or payload.status == "resolved"
    if is_resolved:
        badge_text = "RESOLVED"
        badge_tone = "resolved"
    elif payload.severity.lower() == "critical":
        badge_text = "CRITICAL"
        badge_tone = "critical"
    elif payload.severity.lower() in ("major", "warning"):
        badge_text = payload.severity.upper()
        badge_tone = "warning"
    else:
        badge_text = payload.severity.upper()
        badge_tone = "info"

    intro = (
        f"Monitor {payload.monitor_name} in {payload.project_name} has recovered."
        if is_resolved
        else f"Alert triggered in {payload.project_name} ({payload.organization_name})."
    )
    return render_email_html(
        badge_text=badge_text,
        badge_tone=badge_tone,
        title=payload.title,
        intro=intro,
        details=[
            ("Workspace", payload.organization_name),
            ("Project", payload.project_name),
            ("Monitor", payload.monitor_name),
            ("Event", payload.event_type),
            ("Status", payload.status),
            ("Occurred at", payload.occurred_at),
        ],
        summary_text=payload.summary,
        cta_label="View Incident Details",
        cta_url=payload.incident_url,
    )


def build_confirm_recipient_email_html(
    *,
    organization_name: str,
    channel_name: str,
    confirm_url: str,
) -> str:
    """Render branded HTML opt-in confirmation email for notification recipients."""
    return render_email_html(
        badge_text="CONFIRM ALERTS",
        badge_tone="info",
        title="Confirm your alert subscription",
        intro=(
            f"You were added to notification channel '{channel_name}' for "
            f"{organization_name} on StackWatch."
        ),
        details=[
            ("Workspace", organization_name),
            ("Channel", channel_name),
        ],
        cta_label="Confirm Email Alerts",
        cta_url=confirm_url,
        footer_note="This confirmation link expires in 7 days.",
    )


def send_smtp_emails(
    to_emails: list[str],
    *,
    subject: str,
    body: str,
    html_body: str | None = None,
) -> None:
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
                if html_body:
                    msg.add_alternative(html_body, subtype="html")
                smtp.send_message(msg)
    except OSError as exc:
        logger.warning("notifications.smtp_failed", error=str(exc))
        raise ExternalServiceError("SMTP notification delivery failed.") from exc
