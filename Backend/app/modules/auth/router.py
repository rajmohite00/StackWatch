"""Authentication API router."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Response, status
from redis import Redis
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.db import get_db
from app.core.deps import AuthContext, get_auth_context, get_redis, get_request_context
from app.core.pagination import SingleResponse
from app.core.ratelimit import rate_limit_dependency
from app.core.security import generate_token
from app.modules.audit.schemas import AuditRequestContext
from app.modules.auth import service as auth_service
from app.modules.auth import totp_service
from app.modules.auth.schemas import (
    AuthMeRead,
    ForgotPasswordRequest,
    LoginRequest,
    LoginResponse,
    ResetPasswordRequest,
    SignupRequest,
    TwoFactorVerifyRequest,
    VerifyEmailRequest,
)
from app.modules.organizations import queries as org_queries
from app.modules.organizations.schemas import OrgWithRoleRead
from app.modules.users import service as users_service
from app.modules.users.schemas import (
    AccountDeleteRequest,
    PasswordChangeRequest,
    SessionRead,
    TotpConfirmRequest,
    TotpConfirmResponse,
    TotpDisableRequest,
    TotpRecoveryCodesResponse,
    TotpRecoveryRegenerateRequest,
    TotpSetupRequest,
    TotpSetupResponse,
    TotpStatusRead,
    UserRead,
)

router = APIRouter(prefix="/auth", tags=["auth"])
user_security_router = APIRouter(prefix="/users", tags=["users"])

SESSION_MAX_AGE = 30 * 24 * 3600


def _set_auth_cookies(
    response: Response, *, session_token: str, csrf_token: str, settings: Settings
) -> None:
    response.set_cookie(
        key="sw_session",
        value=session_token,
        httponly=True,
        secure=settings.session_cookie_secure,
        samesite="none",  # Required for cross-domain cookies
        path="/",
        max_age=SESSION_MAX_AGE,
    )
    response.set_cookie(
        key="sw_csrf",
        value=csrf_token,
        httponly=False,
        secure=settings.session_cookie_secure,
        samesite="none",  # Required for cross-domain cookies
        path="/",
        max_age=SESSION_MAX_AGE,
    )


def _clear_auth_cookies(response: Response) -> None:
    response.delete_cookie("sw_session", path="/")
    response.delete_cookie("sw_csrf", path="/")


@router.post(
    "/signup",
    status_code=status.HTTP_201_CREATED,
    response_model=SingleResponse[UserRead],
    dependencies=[
        Depends(
            rate_limit_dependency(
                scope="auth_signup", limit=3, window_seconds=3600, fail_closed=True
            )
        )
    ],
)
def signup(
    payload: SignupRequest,
    response: Response,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    request_ctx: AuditRequestContext = Depends(get_request_context),
) -> SingleResponse[UserRead]:
    """Register a new account and personal organization."""
    user, session_token, csrf_token = auth_service.signup(db, payload, request_ctx=request_ctx)
    _set_auth_cookies(
        response, session_token=session_token, csrf_token=csrf_token, settings=settings
    )
    return SingleResponse(
        data=UserRead(
            id=user.id,
            email=user.email,
            full_name=user.full_name,
            email_verified=user.email_verified,
            totp_enabled=user.totp_enabled,
            created_at=user.created_at,
        )
    )


@router.post(
    "/login",
    response_model=SingleResponse[LoginResponse],
    dependencies=[
        Depends(
            rate_limit_dependency(scope="auth_login", limit=5, window_seconds=60, fail_closed=True)
        )
    ],
)
def login(
    payload: LoginRequest,
    response: Response,
    db: Session = Depends(get_db),
    redis_client: Redis = Depends(get_redis),
    settings: Settings = Depends(get_settings),
    request_ctx: AuditRequestContext = Depends(get_request_context),
) -> SingleResponse[LoginResponse]:
    """Authenticate with email/password; issue cookies or a 2FA challenge if enabled."""
    user, session_token, csrf_token, challenge_token = auth_service.login_with_optional_2fa(
        db,
        payload,
        redis_client=redis_client,
        request_ctx=request_ctx,
    )
    if challenge_token is not None:
        return SingleResponse(
            data=LoginResponse(requires_2fa=True, challenge_token=challenge_token)
        )
    if session_token is not None and csrf_token is not None:
        _set_auth_cookies(
            response, session_token=session_token, csrf_token=csrf_token, settings=settings
        )
    return SingleResponse(
        data=LoginResponse(
            requires_2fa=False,
            id=user.id,
            email=user.email,
            full_name=user.full_name,
            email_verified=user.email_verified,
            totp_enabled=user.totp_enabled,
            created_at=user.created_at,
        )
    )


@router.post(
    "/2fa/verify",
    response_model=SingleResponse[UserRead],
    dependencies=[
        Depends(
            rate_limit_dependency(scope="auth_2fa", limit=5, window_seconds=60, fail_closed=True)
        )
    ],
)
def verify_two_factor_login(
    payload: TwoFactorVerifyRequest,
    response: Response,
    db: Session = Depends(get_db),
    redis_client: Redis = Depends(get_redis),
    settings: Settings = Depends(get_settings),
    request_ctx: AuditRequestContext = Depends(get_request_context),
) -> SingleResponse[UserRead]:
    """Verify TOTP or single-use recovery code for a pending login challenge."""
    user, session_token, csrf_token = auth_service.complete_2fa_login(
        db,
        challenge_token=payload.challenge_token,
        code=payload.code,
        redis_client=redis_client,
        request_ctx=request_ctx,
    )
    _set_auth_cookies(
        response, session_token=session_token, csrf_token=csrf_token, settings=settings
    )
    return SingleResponse(
        data=UserRead(
            id=user.id,
            email=user.email,
            full_name=user.full_name,
            email_verified=user.email_verified,
            totp_enabled=user.totp_enabled,
            created_at=user.created_at,
        )
    )


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    response: Response,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    request_ctx: AuditRequestContext = Depends(get_request_context),
) -> None:
    """Revoke the active session and clear cookies."""
    auth_service.logout(db, auth.session, request_ctx=request_ctx)
    _clear_auth_cookies(response)


@router.get("/me", response_model=SingleResponse[AuthMeRead])
def get_me(
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> SingleResponse[AuthMeRead]:
    """Return the authenticated user and all organizations they belong to."""
    orgs = org_queries.list_orgs_for_user(db, auth.user.id)
    return SingleResponse(
        data=AuthMeRead(
            user=UserRead(
                id=auth.user.id,
                email=auth.user.email,
                full_name=auth.user.full_name,
                email_verified=auth.user.email_verified,
                totp_enabled=auth.user.totp_enabled,
                created_at=auth.user.created_at,
            ),
            organizations=[
                OrgWithRoleRead(
                    id=org.id,
                    name=org.name,
                    slug=org.slug,
                    is_personal=org.is_personal,
                    created_at=org.created_at,
                    role=role,
                )
                for org, role in orgs
            ],
        )
    )


@router.get("/csrf", status_code=status.HTTP_204_NO_CONTENT)
def refresh_csrf(
    response: Response,
    _auth: AuthContext = Depends(get_auth_context),
    settings: Settings = Depends(get_settings),
) -> None:
    """Issue a refreshed CSRF cookie for the active session."""
    response.set_cookie(
        key="sw_csrf",
        value=generate_token(24),
        httponly=False,
        secure=settings.session_cookie_secure,
        samesite="none",  # Required for cross-domain cookies
        path="/",
        max_age=SESSION_MAX_AGE,
    )


@router.post(
    "/verify-email",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[
        Depends(
            rate_limit_dependency(
                scope="auth_verify", limit=10, window_seconds=3600, fail_closed=True
            )
        )
    ],
)
def verify_email(
    payload: VerifyEmailRequest,
    db: Session = Depends(get_db),
) -> None:
    """Verify a user's email address with a single-use token."""
    auth_service.verify_email(db, payload.token)


@router.post(
    "/resend-verification",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[
        Depends(
            rate_limit_dependency(
                scope="auth_resend", limit=3, window_seconds=3600, fail_closed=True
            )
        )
    ],
)
def resend_verification(
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> None:
    """Queue a new verification email for the authenticated user."""
    auth_service.resend_verification(db, auth.user)


@router.post(
    "/forgot-password",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[
        Depends(
            rate_limit_dependency(
                scope="auth_forgot", limit=10, window_seconds=3600, fail_closed=True
            )
        )
    ],
)
def forgot_password(
    payload: ForgotPasswordRequest,
    db: Session = Depends(get_db),
) -> None:
    """Always return 204 and queue a reset email if the address is registered."""
    auth_service.request_password_reset(db, payload.email)


@router.post(
    "/reset-password",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[
        Depends(
            rate_limit_dependency(
                scope="auth_reset", limit=10, window_seconds=3600, fail_closed=True
            )
        )
    ],
)
def reset_password(
    payload: ResetPasswordRequest,
    db: Session = Depends(get_db),
    request_ctx: AuditRequestContext = Depends(get_request_context),
) -> None:
    """Reset password using a single-use token and revoke all sessions."""
    auth_service.reset_password(
        db,
        raw_token=payload.token,
        new_password=payload.new_password,
        request_ctx=request_ctx,
    )


@user_security_router.post("/me/password", status_code=status.HTTP_204_NO_CONTENT)
def change_password(
    payload: PasswordChangeRequest,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    request_ctx: AuditRequestContext = Depends(get_request_context),
) -> None:
    """Change current user's password and revoke all other active sessions."""
    users_service.change_password(
        db,
        auth.user,
        current_password=payload.current_password,
        new_password=payload.new_password,
        request_ctx=request_ctx,
    )
    auth_service.revoke_other_sessions(db, auth.user.id, auth.session.id)


@user_security_router.get("/me/2fa", response_model=SingleResponse[TotpStatusRead])
def get_my_2fa_status(
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> SingleResponse[TotpStatusRead]:
    """Return TOTP two-factor authentication status and remaining recovery code count."""
    enabled, enabled_at, remaining = totp_service.get_totp_status(db, auth.user)
    return SingleResponse(
        data=TotpStatusRead(
            enabled=enabled,
            enabled_at=enabled_at,
            remaining_recovery_codes=remaining,
        )
    )


@user_security_router.post("/me/2fa/setup", response_model=SingleResponse[TotpSetupResponse])
def setup_my_2fa(
    payload: TotpSetupRequest,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> SingleResponse[TotpSetupResponse]:
    """Generate a pending Base32 secret and otpauth URI after verifying password."""
    secret, otpauth_uri = totp_service.start_totp_setup(
        db,
        auth.user,
        current_password=payload.current_password,
    )
    return SingleResponse(data=TotpSetupResponse(secret=secret, otpauth_uri=otpauth_uri))


@user_security_router.post("/me/2fa/confirm", response_model=SingleResponse[TotpConfirmResponse])
def confirm_my_2fa(
    payload: TotpConfirmRequest,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    redis_client: Redis = Depends(get_redis),
    request_ctx: AuditRequestContext = Depends(get_request_context),
) -> SingleResponse[TotpConfirmResponse]:
    """Verify initial TOTP code, enable 2FA, revoke other sessions, and return recovery codes."""
    recovery_codes = totp_service.confirm_totp_setup(
        db,
        auth.user,
        current_session_id=auth.session.id,
        code=payload.code,
        redis_client=redis_client,
        request_ctx=request_ctx,
    )
    return SingleResponse(data=TotpConfirmResponse(enabled=True, recovery_codes=recovery_codes))


@user_security_router.post(
    "/me/2fa/recovery-codes",
    response_model=SingleResponse[TotpRecoveryCodesResponse],
)
def regenerate_my_2fa_recovery_codes(
    payload: TotpRecoveryRegenerateRequest,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    request_ctx: AuditRequestContext = Depends(get_request_context),
) -> SingleResponse[TotpRecoveryCodesResponse]:
    """Replace all unused recovery codes after verifying password."""
    codes = totp_service.regenerate_recovery_codes(
        db,
        auth.user,
        current_password=payload.current_password,
        request_ctx=request_ctx,
    )
    return SingleResponse(data=TotpRecoveryCodesResponse(recovery_codes=codes))


@user_security_router.delete("/me/2fa", status_code=status.HTTP_204_NO_CONTENT)
def disable_my_2fa(
    payload: TotpDisableRequest,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    redis_client: Redis = Depends(get_redis),
    request_ctx: AuditRequestContext = Depends(get_request_context),
) -> None:
    """Disable two-factor authentication after verifying password and TOTP/recovery code."""
    totp_service.disable_totp(
        db,
        auth.user,
        current_password=payload.current_password,
        code=payload.code,
        redis_client=redis_client,
        request_ctx=request_ctx,
    )


@user_security_router.get("/me/sessions", response_model=SingleResponse[list[SessionRead]])
def list_sessions(
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> SingleResponse[list[SessionRead]]:
    """List active sessions for the authenticated user."""
    sessions = auth_service.list_sessions(db, auth.user.id)
    return SingleResponse(
        data=[
            SessionRead(
                id=s.id,
                ip_address=str(s.ip_address) if s.ip_address else None,
                user_agent=s.user_agent,
                created_at=s.created_at,
                last_seen_at=s.last_seen_at,
                current=s.id == auth.session.id,
            )
            for s in sessions
        ]
    )


@user_security_router.delete("/me/sessions/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
def revoke_session(
    session_id: UUID,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    request_ctx: AuditRequestContext = Depends(get_request_context),
) -> None:
    """Revoke one active session belonging to the current user."""
    auth_service.revoke_session(db, auth.user, session_id, request_ctx=request_ctx)


@user_security_router.delete("/me", status_code=status.HTTP_204_NO_CONTENT)
def delete_me(
    payload: AccountDeleteRequest,
    response: Response,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    request_ctx: AuditRequestContext = Depends(get_request_context),
) -> None:
    """Soft-delete current user's account and clear auth cookies."""
    auth_service.delete_account(db, auth.user, password=payload.password, request_ctx=request_ctx)
    _clear_auth_cookies(response)
