"""Outbound email delivery shared by auth emails and alert notifications.

Render's FREE web services block outbound SMTP ports 25/465/587 (since Sept 2025),
so Gmail SMTP silently times out there. HTTPS (port 443) keeps working, so:

* ``gmail_script`` - sends from YOUR Gmail through a Google Apps Script web app
  (see Backend/scripts/gmail_relay.gs). Free, 100 recipients/day on gmail.com.
* ``brevo``        - Brevo transactional email HTTPS API (free 300 emails/day).
* ``smtp``         - classic SMTP. Works locally and on paid Render instances.

``EMAIL_PROVIDER=auto`` (default) uses gmail_script if ``GMAIL_SCRIPT_URL`` is set,
else brevo if ``BREVO_API_KEY`` is set, else SMTP.
"""

from __future__ import annotations

import smtplib
from dataclasses import dataclass
from email.message import EmailMessage
from email.utils import formatdate, make_msgid, parseaddr

import httpx
import structlog

from app.core.config import get_settings
from app.core.errors import ExternalServiceError

logger = structlog.get_logger(__name__)

RESEND_SEND_URL = "https://api.resend.com/emails"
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
    """Return the active transport: ``resend``, ``gmail_script``, ``brevo``, or ``smtp``."""
    settings = get_settings()
    choice = settings.email_provider.strip().lower()
    if choice in ("resend", "gmail_script", "brevo", "smtp"):
        return choice
    if settings.gmail_script_url.strip():
        return "gmail_script"
    if settings.brevo_api_key.get_secret_value().strip():
        return "brevo"
    if settings.resend_api_key.get_secret_value().strip():
        return "resend"
    return "smtp"


def send_emails(messages: list[OutgoingEmail]) -> None:
    """Send every message, raising ExternalServiceError when delivery fails."""
    if not messages:
        return
    provider = active_provider()
    if provider == "resend":
        _send_via_resend(messages)
    elif provider == "gmail_script":
        _send_via_gmail_script(messages)
    elif provider == "brevo":
        _send_via_brevo(messages)
    else:
        _send_via_smtp(messages)
    logger.info("email.sent", provider=provider, count=len(messages))


def _sender() -> dict[str, str]:
    name, address = parseaddr(get_settings().email_from)
    return {"name": name or "StackWatch", "email": address}


def _send_via_resend(messages: list[OutgoingEmail]) -> None:
    settings = get_settings()
    api_key = settings.resend_api_key.get_secret_value().strip()
    if not api_key:
        raise ExternalServiceError("RESEND_API_KEY is not configured.")
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    try:
        with httpx.Client(timeout=_HTTP_TIMEOUT_SECONDS) as client:
            for message in messages:
                body: dict[str, object] = {
                    "from": settings.email_from,
                    "to": [message.to],
                    "subject": message.subject,
                    "text": message.text,
                }
                if message.html:
                    body["html"] = message.html
                response = client.post(RESEND_SEND_URL, json=body, headers=headers)
                if response.status_code >= 400:
                    logger.warning(
                        "email.resend_rejected",
                        status=response.status_code,
                        response=response.text[:300],
                    )
                    raise ExternalServiceError(
                        f"Resend rejected the email (HTTP {response.status_code})."
                    )
    except httpx.HTTPError as exc:
        logger.warning("email.resend_failed", error=str(exc))
        raise ExternalServiceError("Resend email API request failed.") from exc


def _send_via_gmail_script(messages: list[OutgoingEmail]) -> None:
    """POST each email to the Apps Script relay, which sends it with MailApp."""
    settings = get_settings()
    url = settings.gmail_script_url.strip()
    secret = settings.gmail_script_secret.get_secret_value().strip()
    if not url or not secret:
        raise ExternalServiceError("GMAIL_SCRIPT_URL and GMAIL_SCRIPT_SECRET must both be set.")

    from_name = _sender()["name"]
    try:
        # Apps Script answers with a 302 to script.googleusercontent.com that holds the
        # result, so redirects must be followed.
        with httpx.Client(timeout=30, follow_redirects=True) as client:
            for message in messages:
                response = client.post(
                    url,
                    json={
                        "secret": secret,
                        "to": message.to,
                        "subject": message.subject,
                        "text": message.text,
                        "html": message.html or "",
                        "from_name": from_name,
                    },
                )
                try:
                    result = response.json()
                except ValueError:
                    result = {}
                if response.status_code >= 400 or not result.get("ok"):
                    error = str(result.get("error") or f"HTTP {response.status_code}")[:200]
                    logger.warning("email.gmail_script_rejected", error=error)
                    raise ExternalServiceError(f"Gmail relay could not send the email: {error}")
    except httpx.HTTPError as exc:
        logger.warning("email.gmail_script_failed", error=str(exc))
        raise ExternalServiceError("Gmail relay request failed.") from exc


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
                msg["Date"] = formatdate(localtime=True)
                msg["Message-ID"] = make_msgid()
                msg.set_content(message.text)
                if message.html:
                    msg.add_alternative(message.html, subtype="html")
                smtp.send_message(msg)
    except OSError as exc:  # smtplib.SMTPException is an OSError subclass
        logger.warning("email.smtp_failed", host=settings.smtp_host, error=str(exc))
        raise ExternalServiceError("SMTP delivery failed.") from exc
