"""Celery email sending task for auth and invitation messages."""

from __future__ import annotations

import smtplib
from email.message import EmailMessage
from pathlib import Path
from string import Template

import structlog

from app.core.config import get_settings
from app.core.errors import ExternalServiceError
from app.workers.celery_app import celery_app

logger = structlog.get_logger(__name__)

_TEMPLATES_DIR = Path(__file__).with_name("templates")

_SUBJECTS = {
    "verify_email": "Verify your StackWatch email",
    "reset_password": "Reset your StackWatch password",
    "invitation": "You're invited to StackWatch",
    "login_lockout": "StackWatch security notice: multiple failed sign-in attempts",
}


def render_email_body(template_name: str, context: dict[str, str]) -> str:
    """Render a plain-text email template."""
    if template_name == "login_lockout":
        return (
            "Multiple failed sign-in attempts were detected on your StackWatch account. "
            "Sign-in has been temporarily paused for 15 minutes. "
            "If this was not you, consider resetting your password."
        )
    path = _TEMPLATES_DIR / f"{template_name}.txt"
    raw = path.read_text(encoding="utf-8")
    return Template(raw).safe_substitute(context)


@celery_app.task(
    name="auth.send_email",
    queue="notifications",
    soft_time_limit=30,
    autoretry_for=(ExternalServiceError,),
    retry_backoff=True,
    retry_jitter=True,
    max_retries=3,
)
def send_email_task(template_name: str, to_email: str, context: dict[str, str]) -> None:
    """Send a transactional auth/invitation email via SMTP."""
    settings = get_settings()
    logger.info("task.started", task_name="auth.send_email", template=template_name)

    msg = EmailMessage()
    msg["From"] = settings.email_from
    msg["To"] = to_email
    msg["Subject"] = _SUBJECTS.get(template_name, "StackWatch notification")
    msg.set_content(render_email_body(template_name, context))

    try:
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15) as smtp:
            if settings.smtp_use_tls:
                smtp.starttls()
            username = settings.smtp_username.strip()
            password = settings.smtp_password.get_secret_value()
            if username:
                smtp.login(username, password)
            smtp.send_message(msg)
    except OSError as exc:
        logger.warning("auth.email_send_failed", template=template_name, error=str(exc))
        raise ExternalServiceError("SMTP delivery failed.") from exc

    logger.info("task.finished", task_name="auth.send_email", template=template_name)
