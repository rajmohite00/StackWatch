"""Integration tests for organization invitations, roles, and ownership rules."""

from __future__ import annotations

import pytest
from sqlalchemy.orm import Session

from app.core.errors import BadRequestError, ConflictError, ForbiddenError
from app.modules.organizations import service as org_service
from app.modules.organizations.enums import MembershipRole
from app.modules.organizations.schemas import InvitationCreate
from tests.factories import make_invitation, make_membership, make_org, make_user


@pytest.mark.db
def test_ac_24_2_invitation_email_mismatch_fails(db_session: Session) -> None:
    owner = make_user(db_session, email="owner@example.com")
    org = make_org(db_session, owner=owner)
    _, raw_token = make_invitation(
        db_session, org=org, email="invited@example.com", invited_by=owner
    )
    wrong_user = make_user(db_session, email="other@example.com")

    with pytest.raises(BadRequestError) as exc_info:
        org_service.accept_invitation(db_session, wrong_user, raw_token)
    assert exc_info.value.code == "invitation_email_mismatch"


@pytest.mark.db
def test_admin_cannot_modify_owner_and_last_owner_protected(db_session: Session) -> None:
    owner = make_user(db_session, email="owner2@example.com")
    admin = make_user(db_session, email="admin2@example.com")
    org = make_org(db_session, owner=owner)
    owner_mem = next(m for m, _u in org_service.org_queries.list_members(db_session, org.id))
    make_membership(db_session, org=org, user=admin, role=MembershipRole.ADMIN)

    with pytest.raises(ForbiddenError):
        org_service.change_member_role(
            db_session, org, owner_mem.id, MembershipRole.MEMBER, admin, MembershipRole.ADMIN
        )

    with pytest.raises(ConflictError) as exc_info:
        org_service.change_member_role(
            db_session, org, owner_mem.id, MembershipRole.ADMIN, owner, MembershipRole.OWNER
        )
    assert exc_info.value.code == "last_owner"

    inv = org_service.invite_member(
        db_session,
        org,
        admin,
        InvitationCreate(email="newbie@example.com", role=MembershipRole.MEMBER),
    )
    assert inv.role == MembershipRole.MEMBER
