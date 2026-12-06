"""TOTP two-factor enrollment, verification, replay protection, and recovery codes."""

from __future__ import annotations

import contextlib
import secrets
import time
from datetime import datetime
from uuid import UUID

from redis import Redis
from redis.exceptions import RedisError
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from app.core.crypto import decrypt_str, encrypt_str
from app.core.errors import (
    BadRequestError,
    ConflictError,
    UnauthenticatedError,
)
from app.core.security import (
    hash_token,
    sign_value,
    verify_password,
    verify_signed_value,
)
from app.core.time import utcnow
from app.core.totp import (
    build_otpauth_uri,
    generate_recovery_codes,
    generate_totp_secret,
    normalize_recovery_code,
    verify_totp_code,
)
from app.modules.audit import service as audit_service
from app.modules.audit.enums import ActorType
from app.modules.audit.schemas import AuditRequestContext
from app.modules.auth.models import UserRecoveryCode, UserSession
from app.modules.users.models import User

_CHALLENGE_TTL_SECONDS = 300
_TOTP_REPLAY_TTL_SECONDS = 90


def get_totp_status(db: Session, user: User) -> tuple[bool, datetime | None, int]:
    """Return (enabled, enabled_at, remaining_unused_recovery_codes)."""
    remaining = int(
        db.scalar(
            select(func.count(UserRecoveryCode.id)).where(
                UserRecoveryCode.user_id == user.id,
                UserRecoveryCode.used_at.is_(None),
            )
        )
        or 0
    )
    return user.totp_enabled, user.totp_enabled_at, remaining


def _is_totp_step_used(redis_client: Redis | None, user_id: UUID, step: int) -> bool:
    if redis_client is None:
        return False
    try:
        key = f"totp:used:{user_id}:{step}"
        acquired = redis_client.set(key, "1", ex=_TOTP_REPLAY_TTL_SECONDS, nx=True)
        return not bool(acquired)
    except RedisError:
        return False


def _replace_recovery_codes(db: Session, user_id: UUID) -> list[str]:
    db.execute(delete(UserRecoveryCode).where(UserRecoveryCode.user_id == user_id))
    raw_codes = generate_recovery_codes()
    for code in raw_codes:
        digest = hash_token(normalize_recovery_code(code))
        db.add(UserRecoveryCode(user_id=user_id, code_hash=digest))
    db.flush()
    return raw_codes


def start_totp_setup(
    db: Session,
    user: User,
    *,
    current_password: str,
) -> tuple[str, str]:
    """Verify current password, store pending encrypted TOTP secret, return (secret, uri)."""
    if not verify_password(current_password, user.password_hash):
        raise UnauthenticatedError(code="invalid_credentials", message="Invalid password.")
    if user.totp_enabled:
        raise ConflictError(
            code="conflict",
            message="Two-factor authentication is already enabled on this account.",
        )
    secret = generate_totp_secret()
    user.totp_pending_secret_encrypted = encrypt_str(secret)
    db.flush()
    return secret, build_otpauth_uri(secret, user.email)


def confirm_totp_setup(
    db: Session,
    user: User,
    *,
    current_session_id: UUID,
    code: str,
    redis_client: Redis | None = None,
    request_ctx: AuditRequestContext | None = None,
) -> list[str]:
    """Verify initial TOTP code, activate 2FA, issue recovery codes, and revoke other sessions."""
    if user.totp_enabled:
        raise ConflictError(
            code="conflict",
            message="Two-factor authentication is already enabled.",
        )
    if user.totp_pending_secret_encrypted is None:
        raise BadRequestError(
            code="bad_request",
            message="No pending TOTP setup found. Start setup again.",
        )
    secret = decrypt_str(user.totp_pending_secret_encrypted)
    matched_step = verify_totp_code(secret, code)
    if matched_step is None or _is_totp_step_used(redis_client, user.id, matched_step):
        raise UnauthenticatedError(
            code="invalid_credentials",
            message="Invalid authenticator verification code.",
        )

    now = utcnow()
    user.totp_secret_encrypted = encrypt_str(secret)
    user.totp_pending_secret_encrypted = None
    user.totp_enabled = True
    user.totp_enabled_at = now
    db.flush()

    recovery_codes = _replace_recovery_codes(db, user.id)

    db.execute(
        update(UserSession)
        .where(
            UserSession.user_id == user.id,
            UserSession.id != current_session_id,
            UserSession.revoked_at.is_(None),
        )
        .values(revoked_at=now)
    )
    db.flush()

    audit_service.record(
        db,
        organization_id=None,
        actor_type=ActorType.USER,
        actor_user_id=user.id,
        action="auth.totp_enabled",
        target_type="user",
        target_id=str(user.id),
        request_ctx=request_ctx,
    )
    return recovery_codes


def regenerate_recovery_codes(
    db: Session,
    user: User,
    *,
    current_password: str,
    request_ctx: AuditRequestContext | None = None,
) -> list[str]:
    """Verify password and replace unused recovery codes with a fresh set."""
    if not user.totp_enabled:
        raise BadRequestError(
            code="bad_request",
            message="Two-factor authentication is not enabled on this account.",
        )
    if not verify_password(current_password, user.password_hash):
        raise UnauthenticatedError(code="invalid_credentials", message="Invalid password.")

    codes = _replace_recovery_codes(db, user.id)
    audit_service.record(
        db,
        organization_id=None,
        actor_type=ActorType.USER,
        actor_user_id=user.id,
        action="auth.totp_recovery_regenerated",
        target_type="user",
        target_id=str(user.id),
        request_ctx=request_ctx,
    )
    return codes


def verify_second_factor_code(
    db: Session,
    user: User,
    *,
    code: str,
    redis_client: Redis | None = None,
    request_ctx: AuditRequestContext | None = None,
) -> str:
    """Verify either a 6-digit TOTP code or a single-use recovery code.

    Returns "totp" or "recovery_code". Raises UnauthenticatedError on mismatch.
    """
    if not user.totp_enabled or user.totp_secret_encrypted is None:
        raise UnauthenticatedError(
            code="invalid_credentials",
            message="Two-factor authentication is not enabled.",
        )

    secret = decrypt_str(user.totp_secret_encrypted)
    matched_step = verify_totp_code(secret, code)
    if matched_step is not None:
        if _is_totp_step_used(redis_client, user.id, matched_step):
            raise UnauthenticatedError(
                code="invalid_credentials",
                message="Verification code has already been used.",
            )
        return "totp"

    normalized = normalize_recovery_code(code)
    if normalized:
        digest = hash_token(normalized)
        row = db.scalar(
            select(UserRecoveryCode).where(
                UserRecoveryCode.user_id == user.id,
                UserRecoveryCode.code_hash == digest,
                UserRecoveryCode.used_at.is_(None),
            )
        )
        if row is not None:
            row.used_at = utcnow()
            db.flush()
            audit_service.record(
                db,
                organization_id=None,
                actor_type=ActorType.USER,
                actor_user_id=user.id,
                action="auth.totp_recovery_used",
                target_type="user_recovery_code",
                target_id=str(row.id),
                request_ctx=request_ctx,
            )
            return "recovery_code"

    raise UnauthenticatedError(
        code="invalid_credentials",
        message="Invalid verification code.",
    )


def disable_totp(
    db: Session,
    user: User,
    *,
    current_password: str,
    code: str,
    redis_client: Redis | None = None,
    request_ctx: AuditRequestContext | None = None,
) -> None:
    """Verify password and active 2FA/recovery code, then disable 2FA cleanly."""
    if not user.totp_enabled:
        raise BadRequestError(
            code="bad_request",
            message="Two-factor authentication is not enabled.",
        )
    if not verify_password(current_password, user.password_hash):
        raise UnauthenticatedError(code="invalid_credentials", message="Invalid password.")

    verify_second_factor_code(
        db,
        user,
        code=code,
        redis_client=redis_client,
        request_ctx=request_ctx,
    )

    user.totp_enabled = False
    user.totp_secret_encrypted = None
    user.totp_pending_secret_encrypted = None
    user.totp_enabled_at = None
    db.execute(delete(UserRecoveryCode).where(UserRecoveryCode.user_id == user.id))
    db.flush()

    audit_service.record(
        db,
        organization_id=None,
        actor_type=ActorType.USER,
        actor_user_id=user.id,
        action="auth.totp_disabled",
        target_type="user",
        target_id=str(user.id),
        request_ctx=request_ctx,
    )


def issue_2fa_challenge(user_id: UUID, redis_client: Redis | None = None) -> str:
    """Create a 5-minute single-use signed challenge token for completing 2FA login."""
    nonce = secrets.token_urlsafe(16)
    exp_ts = int(time.time()) + _CHALLENGE_TTL_SECONDS
    payload = f"{user_id}|{nonce}|{exp_ts}"
    signed = sign_value(payload)
    if redis_client is not None:
        with contextlib.suppress(RedisError):
            redis_client.set(
                f"auth:2fa:{nonce}",
                str(user_id),
                ex=_CHALLENGE_TTL_SECONDS,
            )
    return signed


def consume_2fa_challenge(
    challenge_token: str,
    redis_client: Redis | None = None,
    *,
    delete: bool = True,
) -> UUID:
    """Verify signature, expiry, and nonce presence in Redis, returning user UUID."""
    payload = verify_signed_value(challenge_token)
    if payload is None or payload.count("|") != 2:
        raise BadRequestError(code="invalid_token", message="Invalid or expired 2FA challenge.")
    raw_uid, nonce, raw_exp = payload.split("|", 2)
    try:
        user_id = UUID(raw_uid)
        exp_ts = int(raw_exp)
    except ValueError as exc:
        raise BadRequestError(
            code="invalid_token", message="Invalid or expired 2FA challenge."
        ) from exc
    if exp_ts < int(time.time()):
        raise BadRequestError(code="invalid_token", message="2FA challenge expired.")

    if redis_client is not None:
        key = f"auth:2fa:{nonce}"
        try:
            stored = redis_client.get(key)
            if stored != str(user_id):
                raise BadRequestError(
                    code="invalid_token",
                    message="2FA challenge already used or expired.",
                )
            if delete:
                redis_client.delete(key)
        except RedisError:
            pass

    return user_id


def revoke_2fa_challenge(challenge_token: str, redis_client: Redis | None = None) -> None:
    """Delete a consumed 2FA challenge nonce from Redis once verification succeeds."""
    if redis_client is None:
        return
    payload = verify_signed_value(challenge_token)
    if payload is None or payload.count("|") != 2:
        return
    _raw_uid, nonce, _raw_exp = payload.split("|", 2)
    with contextlib.suppress(RedisError):
        redis_client.delete(f"auth:2fa:{nonce}")
