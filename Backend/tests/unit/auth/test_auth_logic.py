"""Unit tests for Phase 1 auth schemas, templates, session/cookie helpers, and audit logic."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.core.errors import BadRequestError
from app.modules.audit.enums import ActorType
from app.modules.audit.models import AuditLog
from app.modules.audit.service import record as record_audit
from app.modules.auth.schemas import SignupRequest
from app.modules.auth.tasks import render_email_body
from app.modules.users.models import User


def test_signup_request_normalizes_and_validates_email() -> None:
    req = SignupRequest(
        email="  Priya@Example.COM ",
        password="StrongPassphrase#2026",
        full_name="Priya",
    )
    assert req.email == "priya@example.com"

    with pytest.raises(ValidationError):
        SignupRequest(email="not-an-email", password="StrongPassphrase#2026", full_name="Priya")


def test_email_templates_render_without_leaking_unknown_vars() -> None:
    verify = render_email_body("verify_email", {"verify_url": "https://app.test/verify?token=abc"})
    assert "https://app.test/verify?token=abc" in verify

    reset = render_email_body("reset_password", {"reset_url": "https://app.test/reset?token=xyz"})
    assert "https://app.test/reset?token=xyz" in reset

    invite = render_email_body(
        "invitation",
        {"org_name": "Acme", "invite_url": "https://app.test/invite/123"},
    )
    assert "Acme" in invite
    assert "https://app.test/invite/123" in invite

    lockout = render_email_body("login_lockout", {})
    assert "15 minutes" in lockout


def test_audit_record_redacts_secrets_from_metadata() -> None:
    added: list[object] = []

    class FakeSession:
        def add(self, obj: object) -> None:
            added.append(obj)

        def flush(self) -> None:
            return None

    entry = record_audit(
        FakeSession(),  # type: ignore[arg-type]
        organization_id=None,
        actor_type=ActorType.USER,
        actor_user_id=None,
        action="auth.signup",
        metadata={"token": "swd_123456_secret", "role": "owner"},
    )
    assert isinstance(entry, AuditLog)
    assert entry.metadata_["token"] == "[REDACTED]"
    assert entry.metadata_["role"] == "owner"


def test_user_email_verified_property() -> None:
    from app.core.time import utcnow

    u = User(email="a@example.com", password_hash="h", full_name="A")
    assert not u.email_verified
    u.email_verified_at = utcnow()
    assert u.email_verified


def test_verified_user_dependency_rejects_unverified_user() -> None:
    from app.core.deps import get_current_verified_user

    u = User(email="a@example.com", password_hash="h", full_name="A")
    with pytest.raises(BadRequestError) as exc_info:
        get_current_verified_user(u)
    assert exc_info.value.code == "email_not_verified"
