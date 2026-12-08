"""Outbound email delivery shared by auth emails and alert notifications.

Two transports are supported:

* ``brevo`` - Brevo transactional email HTTPS API (port 443).
  Render's FREE web services block outbound SMTP ports 25/465/587 (since Sept 2025),
  so Gmail SMTP silently times out there. The HTTPS API keeps working on the free tier.
* ``smtp``  - classic SMTP (Gmail etc.). Works locally and on paid Render instances.

``EMAIL_PROVIDER=auto`` (default) uses Brevo when ``BREVO_API_KEY`` is set, else SMTP.
"""

from __future__ import annotations

import smtplib
from dataclasses import dataclass
from email.message import EmailMessage
from email.utils import parseaddr

import httpx
import structlog

from app.core.config import get_settings
from app.core.errors import ExternalServiceError

logger = structlog.get_logger(__name__)

BREVO_SEND_URL = "https://api.brevo.com/v3/smtp/email"
_HTTP_TIMEOUT_SECONDS = 15


@dataclass(frozen=True)
class OutgoingEmail:
    """One email to one recipient."""

    to: str
    subject: str
    text: str
    html: str | None = None


def active_provider() -> str:
    """Return the transport that will be used: ``brevo`` or ``smtp``."""
    settings = get_settings()
    choice = settings.email_provider.strip().lower()
    if choice in ("brevo", "smtp"):
        return choice
    return "brevo" if settings.brevo_api_key.get_secret_value().strip() else "smtp"


def send_emails(messages: list[OutgoingEmail]) -> None:
    """Send every message, raising ExternalServiceError when delivery fails."""
    if not messages:
        return
    provider = active_provider()
    if provider == "brevo":
        _send_via_brevo(messages)
    else:
        _send_via_smtp(messages)
    logger.info("email.sent", provider=provider, count=len(messages))


def _sender() -> dict[str, str]:
    name, address = parseaddr(get_settings().email_from)
    return {"name": name or "StackWatch", "email": address}


def _send_via_brevo(messages: list[OutgoingEmail]) -> None:
    api_key = get_settings().brevo_api_key.get_secret_value().strip()
    if not api_key:
        raise ExternalServiceError("EMAIL_PROVIDER=brevo but BREVO_API_KEY is not set.")

    sender = _sender()
    headers = {"api-key": api_key, "accept": "application/json"}
    try:
        with httpx.Client(timeout=_HTTP_TIMEOUT_SECONDS) as client:
            for message in messages:
                body: dict[str, object] = {
                    "sender": sender,
                    "to": [{"email": message.to}],
                    "subject": message.subject,
                    "textContent": message.text,
                }
                if message.html:
                    body["htmlContent"] = message.html
                response = client.post(BREVO_SEND_URL, json=body, headers=headers)
                if response.status_code >= 400:
                    logger.warning(
                        "email.brevo_rejected",
                        status=response.status_code,
                        response=response.text[:300],
                    )
                    raise ExternalServiceError(
                        f"Brevo rejected the email (HTTP {response.status_code})."
                    )
    except httpx.HTTPError as exc:
        logger.warning("email.brevo_failed", error=str(exc))
        raise ExternalServiceError("Brevo email API request failed.") from exc


def _send_via_smtp(messages: list[OutgoingEmail]) -> None:
    settings = get_settings()
    try:
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15) as smtp:
            if settings.smtp_use_tls:
                smtp.starttls()
            username = settings.smtp_username.strip()
            if username:
                smtp.login(username, settings.smtp_password.get_secret_value())
            for message in messages:
                msg = EmailMessage()
                msg["From"] = settings.email_from
                msg["To"] = message.to
                msg["Subject"] = message.subject
                msg.set_content(message.text)
                if message.html:
                    msg.add_alternative(message.html, subtype="html")
                smtp.send_message(msg)
    except OSError as exc:  # smtplib.SMTPException is an OSError subclass
        logger.warning("email.smtp_failed", host=settings.smtp_host, error=str(exc))
        raise ExternalServiceError("SMTP delivery failed.") from exc
