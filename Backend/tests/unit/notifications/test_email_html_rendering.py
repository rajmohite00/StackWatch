"""Unit tests for branded HTML email rendering and HTML/URL sanitization."""

from __future__ import annotations

from dataclasses import replace

from app.core.email_layout import render_email_html
from app.modules.auth.tasks import render_email_html_body
from app.modules.notifications.email import (
    build_confirm_recipient_email_html,
    build_incident_email_html,
    build_incident_email_subject,
)
from app.modules.notifications.schemas import NotificationPayload


def test_auth_html_emails_render_cta_buttons_and_escape_html() -> None:
    verify_html = render_email_html_body(
        "verify_email", {"verify_url": "http://localhost:3000/verify-email?token=abc"}
    )
    assert "Verify Email Address" in verify_html
    assert "http://localhost:3000/verify-email?token=abc" in verify_html

    invite_html = render_email_html_body(
        "invitation",
        {
            "org_name": "<script>alert(1)</script>Acme",
            "invite_url": "https://app.stackwatch.dev/invite/tok",
        },
    )
    assert "<script>" not in invite_html
    assert "&lt;script&gt;alert(1)&lt;/script&gt;Acme" in invite_html
    assert "Accept Invitation" in invite_html

    reset_html = render_email_html_body(
        "reset_password", {"reset_url": "https://app.stackwatch.dev/reset-password?t=1"}
    )
    assert "Reset Password" in reset_html

    lockout_html = render_email_html_body("login_lockout", {})
    assert "SECURITY NOTICE" in lockout_html


def test_incident_html_emails_distinguish_critical_and_resolved() -> None:
    base = NotificationPayload(
        event_type="incident.opened",
        organization_name="Sagar's Workspace",
        organization_slug="sagar",
        project_name="Cafe Site",
        monitor_name="Home",
        incident_id="11111111-1111-1111-1111-111111111111",
        title="Home is down",
        severity="critical",
        status="open",
        summary="HTTP 503 Service Unavailable",
        occurred_at="2026-12-08T01:00:00Z",
        incident_url="http://localhost:3000/o/sagar/incidents/1",
    )
    assert "[CRITICAL]" in build_incident_email_subject(base)
    opened_html = build_incident_email_html(base)
    assert "CRITICAL" in opened_html
    assert "View Incident Details" in opened_html

    resolved = replace(base, event_type="incident.resolved", status="resolved")
    assert "[RESOLVED]" in build_incident_email_subject(resolved)
    resolved_html = build_incident_email_html(resolved)
    assert "RESOLVED" in resolved_html
    assert "has recovered" in resolved_html


def test_confirm_recipient_and_unsafe_cta_url_blocked() -> None:
    confirm_html = build_confirm_recipient_email_html(
        organization_name="Acme",
        channel_name="On-Call",
        confirm_url="https://app.stackwatch.dev/confirm?token=xyz",
    )
    assert "Confirm Email Alerts" in confirm_html

    unsafe = render_email_html(
        badge_text="INFO",
        title="Test",
        intro="Intro",
        cta_label="Click",
        cta_url="javascript:alert(1)",
    )
    assert "javascript:alert" not in unsafe
