"""Integration tests for authentication service flows (AC-01.1 - AC-01.4)."""

from __future__ import annotations

import pytest
from sqlalchemy.orm import Session

from app.core.errors import BadRequestError, ConflictError, UnauthenticatedError
from app.modules.auth import service as auth_service
from app.modules.auth.enums import EmailTokenPurpose
from app.modules.auth.schemas import LoginRequest, SignupRequest
from app.modules.organizations import queries as org_queries
from tests.factories import make_email_token, make_user


@pytest.mark.db
def test_ac_01_1_signup_creates_personal_org_and_session(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    queued: list[tuple[str, list[object]]] = []
    monkeypatch.setattr(
        "app.modules.auth.service.celery_app.send_task",
        lambda name, args=None, **kw: queued.append((name, list(args or []))),
    )

    user, session_tok, csrf_tok = auth_service.signup(
        db_session,
        SignupRequest(
            email="priya@example.com",
            password="StrongPassphrase#2026",
            full_name="Priya Sharma",
        ),
    )
    assert user.email == "priya@example.com"
    assert session_tok and csrf_tok

    orgs = org_queries.list_orgs_for_user(db_session, user.id)
    assert len(orgs) == 1
    org, role = orgs[0]
    assert org.name == "Priya Sharma's workspace"
    assert org.is_personal is True
    assert role.value == "owner"

    with pytest.raises(ConflictError) as exc_info:
        auth_service.signup(
            db_session,
            SignupRequest(
                email="priya@example.com",
                password="StrongPassphrase#2026",
                full_name="Priya",
            ),
        )
    assert exc_info.value.code == "email_taken"


@pytest.mark.db
def test_ac_01_3_reset_token_single_use_and_revokes_sessions(db_session: Session) -> None:
    user = make_user(db_session, email="reset@example.com", password="OldPassphrase#2026")
    _, sess_tok, _ = auth_service.login(
        db_session, LoginRequest(email="reset@example.com", password="OldPassphrase#2026")
    )
    _, raw_reset = make_email_token(db_session, user=user, purpose=EmailTokenPurpose.RESET_PASSWORD)

    auth_service.reset_password(
        db_session, raw_token=raw_reset, new_password="NewStrongPassphrase#2026"
    )

    with pytest.raises(UnauthenticatedError):
        auth_service.resolve_session(db_session, sess_tok)

    with pytest.raises(BadRequestError) as exc_info:
        auth_service.reset_password(
            db_session, raw_token=raw_reset, new_password="AnotherStrongPassword#2026"
        )
    assert exc_info.value.code == "invalid_token"
