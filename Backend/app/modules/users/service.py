"""User account lookup and management service."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, UnauthenticatedError
from app.core.security import (
    hash_password,
    validate_password_policy,
    verify_password,
)
from app.core.time import utcnow
from app.modules.audit import service as audit_service
from app.modules.audit.enums import ActorType
from app.modules.audit.schemas import AuditRequestContext
from app.modules.users.models import User


def get_user_by_id(db: Session, user_id: UUID) -> User | None:
    """Return active, non-deleted user by ID."""
    stmt = select(User).where(
        User.id == user_id,
        User.deleted_at.is_(None),
        User.is_active.is_(True),
    )
    return db.scalar(stmt)


def get_user_by_email(db: Session, email: str) -> User | None:
    """Return active, non-deleted user by case-insensitive email."""
    stmt = select(User).where(
        User.email == email.strip().lower(),
        User.deleted_at.is_(None),
    )
    return db.scalar(stmt)


def to_user_read_dict(user: User) -> dict[str, object]:
    """Serialize a User ORM instance for API responses."""
    return {
        "id": user.id,
        "email": user.email,
        "full_name": user.full_name,
        "email_verified": user.email_verified,
        "created_at": user.created_at,
    }


def update_profile(db: Session, user: User, *, full_name: str) -> User:
    """Update the current user's display name."""
    user.full_name = full_name.strip()
    db.flush()
    return user


def change_password(
    db: Session,
    user: User,
    *,
    current_password: str,
    new_password: str,
    request_ctx: AuditRequestContext | None = None,
) -> None:
    """Verify current password, enforce policy, and update password hash."""
    if not verify_password(current_password, user.password_hash):
        raise UnauthenticatedError(
            code="invalid_credentials",
            message="Current password is incorrect.",
        )
    validate_password_policy(new_password, email=user.email)
    user.password_hash = hash_password(new_password)
    db.flush()
    audit_service.record(
        db,
        organization_id=None,
        actor_type=ActorType.USER,
        actor_user_id=user.id,
        action="auth.password_changed",
        target_type="user",
        target_id=str(user.id),
        request_ctx=request_ctx,
    )


def soft_delete_user(
    db: Session,
    user: User,
    *,
    password: str,
    owns_multi_member_org: bool,
    request_ctx: AuditRequestContext | None = None,
) -> None:
    """Soft-delete user account after verifying password and ownership rules."""
    if not verify_password(password, user.password_hash):
        raise UnauthenticatedError(
            code="invalid_credentials",
            message="Password is incorrect.",
        )
    if owns_multi_member_org:
        raise ConflictError(
            code="last_owner",
            message="Transfer ownership of organizations with other members before deleting.",
        )
    user.deleted_at = utcnow()
    user.is_active = False
    db.flush()
    audit_service.record(
        db,
        organization_id=None,
        actor_type=ActorType.USER,
        actor_user_id=user.id,
        action="user.deleted",
        target_type="user",
        target_id=str(user.id),
        request_ctx=request_ctx,
    )
