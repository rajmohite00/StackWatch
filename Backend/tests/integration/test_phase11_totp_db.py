"""PostgreSQL-backed integration & API tests for Phase 11.1 (TOTP 2FA & recovery codes)."""

from __future__ import annotations

import time
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.totp import TOTP_PERIOD_SECONDS, compute_totp_code
from app.modules.audit.models import AuditLog
from app.modules.auth.models import UserRecoveryCode
from tests.factories import make_user


@pytest.mark.db
def test_ac_01_5_totp_enrollment_login_challenge_and_replay_protection(
    pg_client: TestClient,
    db_session: Session,
) -> None:
    password = "StrongPassphrase#2026"
    email = f"totp-{uuid4().hex[:6]}@example.com"
    user = make_user(db_session, email=email, password=password)

    # 1. Baseline login without 2FA issues cookies directly
    login1 = pg_client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password},
        headers={"Origin": "http://localhost:3000"},
    )
    assert login1.status_code == 200
    assert login1.json()["data"]["requires_2fa"] is False
    assert pg_client.cookies.get("sw_session") is not None
    csrf = pg_client.cookies.get("sw_csrf") or ""
    headers = {"X-CSRF-Token": csrf, "Origin": "http://localhost:3000"}

    # 2. Setup requires valid current password
    bad_setup = pg_client.post(
        "/api/v1/users/me/2fa/setup",
        json={"current_password": "WrongPassword#2026"},
        headers=headers,
    )
    assert bad_setup.status_code == 401

    setup_resp = pg_client.post(
        "/api/v1/users/me/2fa/setup",
        json={"current_password": password},
        headers=headers,
    )
    assert setup_resp.status_code == 200
    secret = setup_resp.json()["data"]["secret"]
    assert setup_resp.json()["data"]["otpauth_uri"].startswith("otpauth://totp/")

    # 3. Invalid confirm fails 401; valid code enables 2FA and returns 8 recovery codes
    bad_confirm = pg_client.post(
        "/api/v1/users/me/2fa/confirm",
        json={"code": "000000"},
        headers=headers,
    )
    assert bad_confirm.status_code == 401

    step0_code = compute_totp_code(secret, time_step=int(time.time() // TOTP_PERIOD_SECONDS))
    confirm_resp = pg_client.post(
        "/api/v1/users/me/2fa/confirm",
        json={"code": step0_code},
        headers=headers,
    )
    assert confirm_resp.status_code == 200
    assert confirm_resp.json()["data"]["enabled"] is True
    assert len(confirm_resp.json()["data"]["recovery_codes"]) == 8

    status_resp = pg_client.get("/api/v1/users/me/2fa")
    assert status_resp.status_code == 200
    assert status_resp.json()["data"]["enabled"] is True
    assert status_resp.json()["data"]["remaining_recovery_codes"] == 8

    assert pg_client.post("/api/v1/auth/logout", headers=headers).status_code == 204
    pg_client.cookies.clear()

    # 4. Login with password now returns a 2FA challenge WITHOUT setting session cookies
    ch_resp = pg_client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password},
        headers={"Origin": "http://localhost:3000"},
    )
    assert ch_resp.status_code == 200
    ch_data = ch_resp.json()["data"]
    assert ch_data["requires_2fa"] is True
    challenge1 = ch_data["challenge_token"]
    assert challenge1
    assert pg_client.cookies.get("sw_session") is None

    # Tampered challenge fails 400 invalid_token
    tampered = pg_client.post(
        "/api/v1/auth/2fa/verify",
        json={"challenge_token": f"{challenge1}tamper", "code": step0_code},
        headers={"Origin": "http://localhost:3000"},
    )
    assert tampered.status_code == 400
    assert tampered.json()["error"]["code"] == "invalid_token"

    # Replaying the exact same TOTP code used at confirmation fails 401
    replay_resp = pg_client.post(
        "/api/v1/auth/2fa/verify",
        json={"challenge_token": challenge1, "code": step0_code},
        headers={"Origin": "http://localhost:3000"},
    )
    assert replay_resp.status_code == 401

    # Fresh challenge using next time-step code (+1 step) succeeds and issues cookies
    ch_resp2 = pg_client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password},
        headers={"Origin": "http://localhost:3000"},
    )
    challenge2 = ch_resp2.json()["data"]["challenge_token"]
    next_code = compute_totp_code(secret, time_step=int(time.time() // TOTP_PERIOD_SECONDS) + 1)
    verify_ok = pg_client.post(
        "/api/v1/auth/2fa/verify",
        json={"challenge_token": challenge2, "code": next_code},
        headers={"Origin": "http://localhost:3000"},
    )
    assert verify_ok.status_code == 200
    assert verify_ok.json()["data"]["totp_enabled"] is True
    assert pg_client.cookies.get("sw_session") is not None

    # Challenge token cannot be reused a second time
    reuse_ch = pg_client.post(
        "/api/v1/auth/2fa/verify",
        json={"challenge_token": challenge2, "code": next_code},
        headers={"Origin": "http://localhost:3000"},
    )
    assert reuse_ch.status_code == 400
    assert reuse_ch.json()["error"]["code"] == "invalid_token"

    assert (
        db_session.scalar(
            select(AuditLog.id).where(
                AuditLog.actor_user_id == user.id, AuditLog.action == "auth.totp_enabled"
            )
        )
        is not None
    )


@pytest.mark.db
def test_totp_recovery_codes_regeneration_and_disable(
    pg_client: TestClient,
    db_session: Session,
) -> None:
    password = "StrongPassphrase#2026"
    email = f"totp-rec-{uuid4().hex[:6]}@example.com"
    user = make_user(db_session, email=email, password=password)

    login1 = pg_client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password},
        headers={"Origin": "http://localhost:3000"},
    )
    assert login1.status_code == 200
    csrf = pg_client.cookies.get("sw_csrf") or ""
    headers = {"X-CSRF-Token": csrf, "Origin": "http://localhost:3000"}

    setup_resp = pg_client.post(
        "/api/v1/users/me/2fa/setup",
        json={"current_password": password},
        headers=headers,
    )
    secret = setup_resp.json()["data"]["secret"]
    step0_code = compute_totp_code(secret, time_step=int(time.time() // TOTP_PERIOD_SECONDS))
    confirm_resp = pg_client.post(
        "/api/v1/users/me/2fa/confirm",
        json={"code": step0_code},
        headers=headers,
    )
    codes: list[str] = confirm_resp.json()["data"]["recovery_codes"]

    # 1. Login via recovery code #1 (case/hyphen-insensitive) burns it and decrements count to 7
    pg_client.cookies.clear()
    ch1 = pg_client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password},
        headers={"Origin": "http://localhost:3000"},
    ).json()["data"]["challenge_token"]
    rec_login = pg_client.post(
        "/api/v1/auth/2fa/verify",
        json={"challenge_token": ch1, "code": codes[0].lower().replace("-", "")},
        headers={"Origin": "http://localhost:3000"},
    )
    assert rec_login.status_code == 200
    assert pg_client.get("/api/v1/users/me/2fa").json()["data"]["remaining_recovery_codes"] == 7

    # 2. Reusing burned recovery code #1 fails 401
    pg_client.cookies.clear()
    ch2 = pg_client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password},
        headers={"Origin": "http://localhost:3000"},
    ).json()["data"]["challenge_token"]
    assert (
        pg_client.post(
            "/api/v1/auth/2fa/verify",
            json={"challenge_token": ch2, "code": codes[0]},
            headers={"Origin": "http://localhost:3000"},
        ).status_code
        == 401
    )

    # 3. Complete login with recovery code #2, regenerate codes, then disable 2FA
    ok2 = pg_client.post(
        "/api/v1/auth/2fa/verify",
        json={"challenge_token": ch2, "code": codes[1]},
        headers={"Origin": "http://localhost:3000"},
    )
    assert ok2.status_code == 200
    headers2 = {
        "X-CSRF-Token": pg_client.cookies.get("sw_csrf") or "",
        "Origin": "http://localhost:3000",
    }

    regen_resp = pg_client.post(
        "/api/v1/users/me/2fa/recovery-codes",
        json={"current_password": password},
        headers=headers2,
    )
    assert regen_resp.status_code == 200
    new_codes: list[str] = regen_resp.json()["data"]["recovery_codes"]
    assert len(new_codes) == 8
    assert new_codes[0] != codes[0]

    disable_resp = pg_client.request(
        "DELETE",
        "/api/v1/users/me/2fa",
        json={"current_password": password, "code": new_codes[0]},
        headers=headers2,
    )
    assert disable_resp.status_code == 204
    assert (
        db_session.scalar(
            select(UserRecoveryCode).where(UserRecoveryCode.user_id == user.id).limit(1)
        )
        is None
    )

    # Subsequent login requires no 2FA
    pg_client.cookies.clear()
    after_disable = pg_client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password},
        headers={"Origin": "http://localhost:3000"},
    )
    assert after_disable.status_code == 200
    assert after_disable.json()["data"]["requires_2fa"] is False

    actions = set(
        db_session.scalars(select(AuditLog.action).where(AuditLog.actor_user_id == user.id)).all()
    )
    assert {
        "auth.totp_enabled",
        "auth.totp_recovery_used",
        "auth.totp_recovery_regenerated",
        "auth.totp_disabled",
    }.issubset(actions)
