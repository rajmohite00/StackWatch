"""Authentication, session management, email verification, and password reset service."""

from __future__ import annotations

from datetime import timedelta
from uuid import UUID

from redis import Redis
from redis.exceptions import RedisError
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import after_commit, set_rls_context
from app.core.errors import (
    BadRequestError,
    ConflictError,
    NotFoundError,
    RateLimitedError,
    UnauthenticatedError,
)
from app.core.security import (
    generate_token,
    hash_password,
    hash_token,
    needs_password_rehash,
    validate_password_policy,
    verify_password,
)
from app.core.time import utcnow
from app.modules.audit import service as audit_service
from app.modules.audit.enums import ActorType
from app.modules.audit.schemas import AuditRequestContext
from app.modules.auth import totp_service
from app.modules.auth.enums import EmailTokenPurpose
from app.modules.auth.models import EmailToken, UserSession
from app.modules.auth.schemas import LoginRequest, SignupRequest
from app.modules.organizations import queries as org_queries
from app.modules.organizations import service as org_service
from app.modules.users import service as users_service
from app.modules.users.models import User
from app.workers.celery_app import celery_app

SESSION_IDLE_TIMEOUT = timedelta(days=7)
SESSION_ABSOLUTE_LIFETIME = timedelta(days=30)
SESSION_LAST_SEEN_THROTTLE = timedelta(minutes=5)
VERIFY_EMAIL_TTL = timedelta(hours=48)
RESET_PASSWORD_TTL = timedelta(minutes=30)
LOGIN_LOCKOUT_THRESHOLD = 10
LOGIN_LOCKOUT_WINDOW_SECONDS = 3600
LOGIN_LOCKOUT_DURATION_SECONDS = 900


def _create_session(
    db: Session,
    user: User,
    *,
    request_ctx: AuditRequestContext | None = None,
) -> tuple[UserSession, str, str]:
    now = utcnow()
    raw_session_token = generate_token(32)
    csrf_token = generate_token(24)
    ctx = request_ctx or AuditRequestContext()
    session = UserSession(
        user_id=user.id,
        token_hash=hash_token(raw_session_token),
        ip_address=ctx.ip_address,
        user_agent=ctx.user_agent[:512] if ctx.user_agent else None,
        created_at=now,
        last_seen_at=now,
        expires_at=now + SESSION_ABSOLUTE_LIFETIME,
    )
    db.add(session)
    db.flush()
    return session, raw_session_token, csrf_token


def _issue_email_token(
    db: Session,
    user: User,
    *,
    purpose: EmailTokenPurpose,
    ttl: timedelta,
) -> str:
    raw_token = generate_token(32)
    db.add(
        EmailToken(
            user_id=user.id,
            purpose=purpose,
            token_hash=hash_token(raw_token),
            expires_at=utcnow() + ttl,
        )
    )
    db.flush()
    return raw_token


def signup(
    db: Session,
    data: SignupRequest,
    *,
    request_ctx: AuditRequestContext | None = None,
) -> tuple[User, str, str]:
    """Create a new user, personal workspace, session, and verification email."""
    validate_password_policy(data.password, email=data.email)

    existing = users_service.get_user_by_email(db, data.email)
    if existing is not None:
        raise ConflictError(
            code="email_taken", message="An account with this email already exists."
        )

    user = User(
        email=data.email,
        password_hash=hash_password(data.password),
        full_name=data.full_name.strip(),
        last_login_at=utcnow(),
    )
    db.add(user)
    db.flush()
    set_rls_context(db, user_id=user.id)

    org_service.create_personal_organization(db, user, request_ctx=request_ctx)
    _session, raw_session_token, csrf_token = _create_session(db, user, request_ctx=request_ctx)
    raw_verify_token = _issue_email_token(
        db, user, purpose=EmailTokenPurpose.VERIFY_EMAIL, ttl=VERIFY_EMAIL_TTL
    )

    audit_service.record(
        db,
        organization_id=None,
        actor_type=ActorType.USER,
        actor_user_id=user.id,
        action="auth.signup",
        target_type="user",
        target_id=str(user.id),
        request_ctx=request_ctx,
    )

    settings = get_settings()
    verify_url = f"{settings.public_app_url.rstrip('/')}/verify-email?token={raw_verify_token}"
    to_email = user.email
    after_commit(
        db,
        lambda: celery_app.send_task(
            "auth.send_email",
            args=["verify_email", to_email, {"verify_url": verify_url}],
        ),
    )

    return user, raw_session_token, csrf_token


def _check_email_lockout(redis_client: Redis | None, email: str) -> None:
    if redis_client is None or not get_settings().rate_limit_enabled:
        return
    email_digest = hash_token(email)
    try:
        if redis_client.get(f"auth:lockout:{email_digest}"):
            raise RateLimitedError(
                retry_after=LOGIN_LOCKOUT_DURATION_SECONDS,
                message="Too many failed sign-in attempts. Please wait 15 minutes.",
            )
    except RedisError:
        return


def _record_failed_login(redis_client: Redis | None, email: str, user: User | None) -> None:
    if redis_client is None or not get_settings().rate_limit_enabled:
        return
    email_digest = hash_token(email)
    fail_key = f"auth:fail:{email_digest}"
    lock_key = f"auth:lockout:{email_digest}"
    try:
        pipe = redis_client.pipeline(transaction=True)
        pipe.incr(fail_key)
        pipe.expire(fail_key, LOGIN_LOCKOUT_WINDOW_SECONDS)
        count = int(pipe.execute()[0])
        if count >= LOGIN_LOCKOUT_THRESHOLD:
            was_set = redis_client.set(lock_key, "1", ex=LOGIN_LOCKOUT_DURATION_SECONDS, nx=True)
            if was_set and user is not None:
                celery_app.send_task("auth.send_email", args=["login_lockout", user.email, {}])
    except RedisError:
        return


def _clear_failed_logins(redis_client: Redis | None, email: str) -> None:
    if redis_client is None:
        return
    email_digest = hash_token(email)
    try:
        redis_client.delete(f"auth:fail:{email_digest}", f"auth:lockout:{email_digest}")
    except RedisError:
        return


def login(
    db: Session,
    data: LoginRequest,
    *,
    redis_client: Redis | None = None,
    request_ctx: AuditRequestContext | None = None,
) -> tuple[User, str, str]:
    """Verify credentials, rotate session, and return (user, session_token, csrf_token)."""
    _check_email_lockout(redis_client, data.email)

    user = users_service.get_user_by_email(db, data.email)
    if user is None or not user.is_active or not verify_password(data.password, user.password_hash):
        _record_failed_login(redis_client, data.email, user)
        audit_service.record(
            db,
            organization_id=None,
            actor_type=ActorType.USER,
            actor_user_id=user.id if user else None,
            action="auth.login_failed",
            target_type="user",
            target_id=str(user.id) if user else None,
            metadata={"email_hash": hash_token(data.email)},
            request_ctx=request_ctx,
        )
        raise UnauthenticatedError(code="invalid_credentials", message="Invalid email or password.")

    if needs_password_rehash(user.password_hash):
        user.password_hash = hash_password(data.password)

    user.last_login_at = utcnow()
    db.flush()
    set_rls_context(db, user_id=user.id)

    _clear_failed_logins(redis_client, data.email)
    _session, raw_session_token, csrf_token = _create_session(db, user, request_ctx=request_ctx)

    audit_service.record(
        db,
        organization_id=None,
        actor_type=ActorType.USER,
        actor_user_id=user.id,
        action="auth.login_succeeded",
        target_type="user",
        target_id=str(user.id),
        request_ctx=request_ctx,
    )
    return user, raw_session_token, csrf_token


def login_with_optional_2fa(
    db: Session,
    data: LoginRequest,
    *,
    redis_client: Redis | None = None,
    request_ctx: AuditRequestContext | None = None,
) -> tuple[User, str | None, str | None, str | None]:
    """Verify password and either create session cookies or issue a 2FA challenge."""
    _check_email_lockout(redis_client, data.email)

    user = users_service.get_user_by_email(db, data.email)
    if user is None or not user.is_active or not verify_password(data.password, user.password_hash):
        _record_failed_login(redis_client, data.email, user)
        audit_service.record(
            db,
            organization_id=None,
            actor_type=ActorType.USER,
            actor_user_id=user.id if user else None,
            action="auth.login_failed",
            target_type="user",
            target_id=str(user.id) if user else None,
            metadata={"email_hash": hash_token(data.email)},
            request_ctx=request_ctx,
        )
        raise UnauthenticatedError(code="invalid_credentials", message="Invalid email or password.")

    if needs_password_rehash(user.password_hash):
        user.password_hash = hash_password(data.password)
        db.flush()

    if user.totp_enabled:
        challenge_token = totp_service.issue_2fa_challenge(user.id, redis_client=redis_client)
        return user, None, None, challenge_token

    user.last_login_at = utcnow()
    db.flush()
    set_rls_context(db, user_id=user.id)

    _clear_failed_logins(redis_client, data.email)
    _session, raw_session_token, csrf_token = _create_session(db, user, request_ctx=request_ctx)
    audit_service.record(
        db,
        organization_id=None,
        actor_type=ActorType.USER,
        actor_user_id=user.id,
        action="auth.login_succeeded",
        target_type="user",
        target_id=str(user.id),
        request_ctx=request_ctx,
    )
    return user, raw_session_token, csrf_token, None


def complete_2fa_login(
    db: Session,
    *,
    challenge_token: str,
    code: str,
    redis_client: Redis | None = None,
    request_ctx: AuditRequestContext | None = None,
) -> tuple[User, str, str]:
    """Verify 2FA or recovery code for an active challenge token and start a session."""
    user_id = totp_service.consume_2fa_challenge(
        challenge_token,
        redis_client=redis_client,
        delete=False,
    )
    user = users_service.get_user_by_id(db, user_id)
    if user is None or not user.is_active or not user.totp_enabled:
        raise UnauthenticatedError(code="invalid_credentials", message="Invalid verification code.")

    _check_email_lockout(redis_client, user.email)
    try:
        method = totp_service.verify_second_factor_code(
            db,
            user,
            code=code,
            redis_client=redis_client,
            request_ctx=request_ctx,
        )
    except UnauthenticatedError:
        _record_failed_login(redis_client, user.email, user)
        audit_service.record(
            db,
            organization_id=None,
            actor_type=ActorType.USER,
            actor_user_id=user.id,
            action="auth.login_failed",
            target_type="user",
            target_id=str(user.id),
            metadata={"email_hash": hash_token(user.email), "reason": "invalid_2fa"},
            request_ctx=request_ctx,
        )
        raise

    totp_service.revoke_2fa_challenge(challenge_token, redis_client=redis_client)
    user.last_login_at = utcnow()
    db.flush()
    set_rls_context(db, user_id=user.id)
    _clear_failed_logins(redis_client, user.email)
    _session, raw_session_token, csrf_token = _create_session(db, user, request_ctx=request_ctx)
    audit_service.record(
        db,
        organization_id=None,
        actor_type=ActorType.USER,
        actor_user_id=user.id,
        action="auth.login_succeeded",
        target_type="user",
        target_id=str(user.id),
        metadata={"two_factor": method},
        request_ctx=request_ctx,
    )
    return user, raw_session_token, csrf_token


def logout(
    db: Session,
    session: UserSession,
    *,
    request_ctx: AuditRequestContext | None = None,
) -> None:
    """Revoke the current session."""
    session.revoked_at = utcnow()
    db.flush()
    audit_service.record(
        db,
        organization_id=None,
        actor_type=ActorType.USER,
        actor_user_id=session.user_id,
        action="auth.logout",
        target_type="user_session",
        target_id=str(session.id),
        request_ctx=request_ctx,
    )


def resolve_session(db: Session, raw_token: str) -> tuple[UserSession, User]:
    """Validate session cookie token, enforce idle/absolute timeouts, and return (session, user)."""
    token_digest = hash_token(raw_token)
    session = db.scalar(select(UserSession).where(UserSession.token_hash == token_digest))
    now = utcnow()
    if (
        session is None
        or session.revoked_at is not None
        or session.expires_at <= now
        or (now - session.last_seen_at) > SESSION_IDLE_TIMEOUT
    ):
        raise UnauthenticatedError()

    user = users_service.get_user_by_id(db, session.user_id)
    if user is None:
        raise UnauthenticatedError()

    if (now - session.last_seen_at) >= SESSION_LAST_SEEN_THROTTLE:
        session.last_seen_at = now
        db.flush()

    return session, user


def verify_email(db: Session, raw_token: str) -> None:
    """Consume a single-use verification token and mark user's email verified."""
    token_digest = hash_token(raw_token)
    token = db.scalar(
        select(EmailToken).where(
            EmailToken.token_hash == token_digest,
            EmailToken.purpose == EmailTokenPurpose.VERIFY_EMAIL,
        )
    )
    now = utcnow()
    if token is None or token.used_at is not None or token.expires_at <= now:
        raise BadRequestError(
            code="invalid_token", message="Verification token is invalid or expired."
        )

    user = users_service.get_user_by_id(db, token.user_id)
    if user is None:
        raise BadRequestError(
            code="invalid_token", message="Verification token is invalid or expired."
        )

    token.used_at = now
    if user.email_verified_at is None:
        user.email_verified_at = now
    db.flush()


def resend_verification(db: Session, user: User) -> None:
    """Queue a fresh email verification link if the user is not yet verified."""
    if user.email_verified:
        return
    raw_token = _issue_email_token(
        db, user, purpose=EmailTokenPurpose.VERIFY_EMAIL, ttl=VERIFY_EMAIL_TTL
    )
    settings = get_settings()
    verify_url = f"{settings.public_app_url.rstrip('/')}/verify-email?token={raw_token}"
    to_email = user.email
    after_commit(
        db,
        lambda: celery_app.send_task(
            "auth.send_email",
            args=["verify_email", to_email, {"verify_url": verify_url}],
        ),
    )


def request_password_reset(db: Session, email: str) -> None:
    """Queue a password reset email if the user exists (never reveals existence)."""
    user = users_service.get_user_by_email(db, email)
    if user is None or not user.is_active:
        return

    raw_token = _issue_email_token(
        db, user, purpose=EmailTokenPurpose.RESET_PASSWORD, ttl=RESET_PASSWORD_TTL
    )
    settings = get_settings()
    reset_url = f"{settings.public_app_url.rstrip('/')}/reset-password?token={raw_token}"
    to_email = user.email
    after_commit(
        db,
        lambda: celery_app.send_task(
            "auth.send_email",
            args=["reset_password", to_email, {"reset_url": reset_url}],
        ),
    )


def reset_password(
    db: Session,
    *,
    raw_token: str,
    new_password: str,
    request_ctx: AuditRequestContext | None = None,
) -> None:
    """Verify single-use reset token, update password, and revoke all user sessions."""
    token_digest = hash_token(raw_token)
    token = db.scalar(
        select(EmailToken).where(
            EmailToken.token_hash == token_digest,
            EmailToken.purpose == EmailTokenPurpose.RESET_PASSWORD,
        )
    )
    now = utcnow()
    if token is None or token.used_at is not None or token.expires_at <= now:
        raise BadRequestError(code="invalid_token", message="Reset token is invalid or expired.")

    user = users_service.get_user_by_id(db, token.user_id)
    if user is None:
        raise BadRequestError(code="invalid_token", message="Reset token is invalid or expired.")

    validate_password_policy(new_password, email=user.email)
    token.used_at = now
    user.password_hash = hash_password(new_password)

    db.execute(
        update(UserSession)
        .where(UserSession.user_id == user.id, UserSession.revoked_at.is_(None))
        .values(revoked_at=now)
    )
    db.flush()

    audit_service.record(
        db,
        organization_id=None,
        actor_type=ActorType.USER,
        actor_user_id=user.id,
        action="auth.password_reset",
        target_type="user",
        target_id=str(user.id),
        request_ctx=request_ctx,
    )


def list_sessions(db: Session, user_id: UUID) -> list[UserSession]:
    """List non-revoked, non-expired sessions for a user."""
    now = utcnow()
    stmt = (
        select(UserSession)
        .where(
            UserSession.user_id == user_id,
            UserSession.revoked_at.is_(None),
            UserSession.expires_at > now,
        )
        .order_by(UserSession.last_seen_at.desc())
    )
    return list(db.scalars(stmt).all())


def revoke_session(
    db: Session,
    user: User,
    session_id: UUID,
    *,
    request_ctx: AuditRequestContext | None = None,
) -> None:
    """Revoke a specific session belonging to the user."""
    session = db.scalar(
        select(UserSession).where(
            UserSession.id == session_id,
            UserSession.user_id == user.id,
            UserSession.revoked_at.is_(None),
        )
    )
    if session is None:
        raise NotFoundError("Session not found.")
    session.revoked_at = utcnow()
    db.flush()

    audit_service.record(
        db,
        organization_id=None,
        actor_type=ActorType.USER,
        actor_user_id=user.id,
        action="auth.session_revoked",
        target_type="user_session",
        target_id=str(session.id),
        request_ctx=request_ctx,
    )


def revoke_other_sessions(db: Session, user_id: UUID, current_session_id: UUID) -> None:
    """Revoke all active sessions for a user except the current one."""
    now = utcnow()
    db.execute(
        update(UserSession)
        .where(
            UserSession.user_id == user_id,
            UserSession.id != current_session_id,
            UserSession.revoked_at.is_(None),
        )
        .values(revoked_at=now)
    )
    db.flush()


def revoke_all_sessions(db: Session, user_id: UUID) -> None:
    """Revoke every active session for a user."""
    now = utcnow()
    db.execute(
        update(UserSession)
        .where(UserSession.user_id == user_id, UserSession.revoked_at.is_(None))
        .values(revoked_at=now)
    )
    db.flush()


def delete_account(
    db: Session,
    user: User,
    *,
    password: str,
    request_ctx: AuditRequestContext | None = None,
) -> None:
    """Soft-delete user account after checking organization ownership and revoking sessions."""
    owns_multi = org_queries.user_owns_multi_member_org(db, user.id)
    users_service.soft_delete_user(
        db,
        user,
        password=password,
        owns_multi_member_org=owns_multi,
        request_ctx=request_ctx,
    )
    revoke_all_sessions(db, user.id)
