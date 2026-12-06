"""Development database seed script (refuses to run in production)."""

from __future__ import annotations

import sys

from sqlalchemy import select

from app.core.config import get_settings
from app.core.db import session_scope
from app.core.security import hash_password
from app.core.time import utcnow
from app.modules.audit import models as _audit_models  # noqa: F401
from app.modules.auth import models as _auth_models  # noqa: F401
from app.modules.checks import models as _check_models  # noqa: F401
from app.modules.comparisons import models as _comparison_models  # noqa: F401
from app.modules.deployments import models as _deployment_models  # noqa: F401
from app.modules.github import models as _github_models  # noqa: F401
from app.modules.incidents import models as _incident_models  # noqa: F401
from app.modules.monitors import models as _monitor_models  # noqa: F401
from app.modules.notifications import models as _notification_models  # noqa: F401
from app.modules.organizations.enums import MembershipRole
from app.modules.organizations.models import Membership, Organization
from app.modules.projects.models import Project
from app.modules.users.models import User

DEV_ADMIN_EMAIL = "admin@stackwatch.local"


def main() -> int:
    settings = get_settings()
    if settings.app_env == "production":
        print("Refusing to run seed script in production.", file=sys.stderr)
        return 1

    seed_password = settings.seed_user_password.get_secret_value().strip()
    if len(seed_password) < 10:
        print("SEED_USER_PASSWORD must be at least 10 characters.", file=sys.stderr)
        return 1

    with session_scope() as db:
        user = db.scalar(select(User).where(User.email == DEV_ADMIN_EMAIL))
        if user is None:
            user = User(
                email=DEV_ADMIN_EMAIL,
                password_hash=hash_password(seed_password),
                full_name="StackWatch Dev",
                email_verified_at=utcnow(),
            )
            db.add(user)
            db.flush()

        org = db.scalar(
            select(Organization).where(
                Organization.slug == "acme-dev",
                Organization.deleted_at.is_(None),
            )
        )
        if org is None:
            org = Organization(
                name="Acme Dev",
                slug="acme-dev",
                is_personal=False,
                created_by_user_id=user.id,
            )
            db.add(org)
            db.flush()

        membership = db.scalar(
            select(Membership).where(
                Membership.organization_id == org.id,
                Membership.user_id == user.id,
            )
        )
        if membership is None:
            db.add(
                Membership(
                    organization_id=org.id,
                    user_id=user.id,
                    role=MembershipRole.OWNER,
                )
            )
            db.flush()

        project = db.scalar(
            select(Project).where(
                Project.organization_id == org.id,
                Project.slug == "web-app",
                Project.deleted_at.is_(None),
            )
        )
        if project is None:
            db.add(
                Project(
                    organization_id=org.id,
                    name="Web App",
                    slug="web-app",
                    production_url="https://example.com",
                    environment="production",
                )
            )
            db.flush()

    print(f"Seeded dev account: {DEV_ADMIN_EMAIL} (org: acme-dev)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
