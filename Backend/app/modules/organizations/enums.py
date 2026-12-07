"""Organization membership role enums."""

from __future__ import annotations

from enum import IntEnum, StrEnum


class MembershipRole(StrEnum):
    """Roles assigned to organization members."""

    OWNER = "owner"
    ADMIN = "admin"
    MEMBER = "member"
    VIEWER = "viewer"


class PlanTier(StrEnum):
    """Organization billing plan tiers."""

    FREE = "free"
    PRO = "pro"
    TEAM = "team"


class RoleLevel(IntEnum):
    """Numeric hierarchy for role comparisons: owner > admin > member > viewer."""

    VIEWER = 1
    MEMBER = 2
    ADMIN = 3
    OWNER = 4


ROLE_LEVEL_MAP: dict[MembershipRole, RoleLevel] = {
    MembershipRole.VIEWER: RoleLevel.VIEWER,
    MembershipRole.MEMBER: RoleLevel.MEMBER,
    MembershipRole.ADMIN: RoleLevel.ADMIN,
    MembershipRole.OWNER: RoleLevel.OWNER,
}


def has_min_role(role: MembershipRole, min_role: MembershipRole) -> bool:
    """Return True if role is at least as privileged as min_role."""
    return ROLE_LEVEL_MAP[role] >= ROLE_LEVEL_MAP[min_role]
