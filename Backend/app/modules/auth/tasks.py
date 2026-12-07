"""Celery email sending task for auth and invitation messages."""

from __future__ import annotations

import smtplib
from email.message import EmailMessage
from pathlib import Path
from string import Template

import structlog

from app.core.config import get_settings
from app.core.email_layout import render_email_html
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


def render_email_html_body(template_name: str, context: dict[str, str]) -> str:
    """Render a branded HTML version of an auth/invitation email."""
    if template_name == "verify_email":
        return render_email_html(
            badge_text="VERIFY EMAIL",
            badge_tone="info",
            title="Verify your email address",
            intro=(
                "Welcome to StackWatch! Click the button below to confirm your email "
                "and unlock monitor creation and GitHub integrations."
            ),
            cta_label="Verify Email Address",
            cta_url=context.get("verify_url"),
            footer_note="This verification link expires in 48 hours.",
        )
    if template_name == "invitation":
        org_name = context.get("org_name", "a workspace")
        return render_email_html(
            badge_text="INVITATION",
            badge_tone="info",
            title=f"You're invited to {org_name}",
            intro=f"You have been invited to collaborate inside {org_name} on StackWatch.",
            details=[("Workspace", org_name), ("Valid for", "7 days")],
            cta_label="Accept Invitation",
            cta_url=context.get("invite_url"),
            footer_note="If you did not expect this invitation, you can safely ignore this email.",
        )
    if template_name == "reset_password":
        return render_email_html(
            badge_text="PASSWORD RESET",
            badge_tone="warning",
            title="Reset your StackWatch password",
            intro=(
                "We received a request to reset your password. Click below to choose a new "
                "password within 30 minutes."
            ),
            cta_label="Reset Password",
            cta_url=context.get("reset_url"),
            footer_note="If you did not request a password reset, no action is needed.",
        )
    return render_email_html(
        badge_text="SECURITY NOTICE",
        badge_tone="critical",
        title="Multiple failed sign-in attempts detected",
        intro=(
            "Sign-in to your StackWatch account was temporarily paused for 15 minutes after "
            "repeated failed attempts. If this was not you, consider resetting your password."
        ),
        footer_note="Security alert from StackWatch authentication protection.",
    )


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
    msg.add_alternative(render_email_html_body(template_name, context), subtype="html")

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
