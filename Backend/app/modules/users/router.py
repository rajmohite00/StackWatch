"""User profile routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.deps import AuthContext, get_auth_context
from app.core.pagination import SingleResponse
from app.modules.users import service as users_service
from app.modules.users.schemas import UserRead, UserUpdate

router = APIRouter(prefix="/users", tags=["users"])


@router.patch("/me", response_model=SingleResponse[UserRead])
def update_me(
    payload: UserUpdate,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> SingleResponse[UserRead]:
    """Update current user's profile."""
    user = users_service.update_profile(db, auth.user, full_name=payload.full_name)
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
