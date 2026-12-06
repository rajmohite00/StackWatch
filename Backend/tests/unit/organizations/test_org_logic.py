"""Unit tests for organization role hierarchy, slug validation, and invitation rules."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.modules.organizations.enums import MembershipRole, has_min_role
from app.modules.organizations.schemas import (
    InvitationCreate,
    OrganizationCreate,
    OrganizationUpdate,
)


@pytest.mark.parametrize(
    ("actor", "required", "expected"),
    [
        (MembershipRole.OWNER, MembershipRole.OWNER, True),
        (MembershipRole.OWNER, MembershipRole.VIEWER, True),
        (MembershipRole.ADMIN, MembershipRole.OWNER, False),
        (MembershipRole.ADMIN, MembershipRole.ADMIN, True),
        (MembershipRole.MEMBER, MembershipRole.ADMIN, False),
        (MembershipRole.MEMBER, MembershipRole.MEMBER, True),
        (MembershipRole.VIEWER, MembershipRole.MEMBER, False),
        (MembershipRole.VIEWER, MembershipRole.VIEWER, True),
    ],
)
def test_role_hierarchy(actor: MembershipRole, required: MembershipRole, expected: bool) -> None:
    assert has_min_role(actor, required) is expected


def test_organization_slug_validation() -> None:
    org = OrganizationCreate(name="Acme Corp", slug="  Acme-Prod-1 ")
    assert org.slug == "acme-prod-1"

    with pytest.raises(ValidationError):
        OrganizationCreate(name="Acme", slug="-bad-start")
    with pytest.raises(ValidationError):
        OrganizationCreate(name="Acme", slug="a")
    with pytest.raises(ValidationError):
        OrganizationUpdate(slug="UPPER_INVALID")


def test_invitation_cannot_assign_owner_role() -> None:
    inv = InvitationCreate(email="Member@Example.com", role=MembershipRole.ADMIN)
    assert inv.email == "member@example.com"

    with pytest.raises(ValidationError):
        InvitationCreate(email="x@example.com", role=MembershipRole.OWNER)
