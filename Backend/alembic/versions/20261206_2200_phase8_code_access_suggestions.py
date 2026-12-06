"""Phase 8 tables: code_access_grants and code_suggestions.

Revision ID: 20261206_2200_phase8_code
Revises: 20261206_2100_phase7_ai
Create Date: 2026-12-06 22:00:00+00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "20261206_2200_phase8_code"
down_revision: str | None = "20261206_2100_phase7_ai"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()

    code_access_scope = postgresql.ENUM(
        "read",
        "read_write",
        name="code_access_scope",
        create_type=False,
    )
    suggestion_status = postgresql.ENUM(
        "generating",
        "ready",
        "rejected",
        "pr_created",
        "failed",
        "stale",
        name="suggestion_status",
        create_type=False,
    )
    risk_level = postgresql.ENUM(
        "low",
        "medium",
        "high",
        name="risk_level",
        create_type=False,
    )
    confidence_level = postgresql.ENUM(
        "low",
        "medium",
        "high",
        name="confidence_level",
        create_type=False,
    )

    code_access_scope.create(bind, checkfirst=True)
    suggestion_status.create(bind, checkfirst=True)
    risk_level.create(bind, checkfirst=True)
    confidence_level.create(bind, checkfirst=True)

    op.create_table(
        "code_access_grants",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("repository_id", sa.Uuid(), nullable=False),
        sa.Column("scope", code_access_scope, nullable=False),
        sa.Column("granted_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("granted_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["repository_id"], ["repositories.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["granted_by_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["revoked_by_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ux_code_access_grants_active",
        "code_access_grants",
        ["project_id"],
        unique=True,
        postgresql_where=sa.text("revoked_at IS NULL"),
    )

    op.create_table(
        "code_suggestions",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("analysis_id", sa.Uuid(), nullable=False),
        sa.Column("incident_id", sa.Uuid(), nullable=False),
        sa.Column("repository_id", sa.Uuid(), nullable=False),
        sa.Column("hypothesis_index", sa.SmallInteger(), nullable=False),
        sa.Column("status", suggestion_status, nullable=False),
        sa.Column("base_sha", sa.CHAR(length=40), nullable=False),
        sa.Column("files", postgresql.JSONB(), nullable=True),
        sa.Column("unified_diff", sa.Text(), nullable=True),
        sa.Column("diff_sha256", sa.CHAR(length=64), nullable=True),
        sa.Column("rationale", sa.Text(), nullable=True),
        sa.Column("risk", risk_level, nullable=True),
        sa.Column("confidence", confidence_level, nullable=True),
        sa.Column(
            "test_suggestions",
            postgresql.JSONB(),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column("failure_reason", sa.String(length=60), nullable=True),
        sa.Column("requested_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("rejected_by_user_id", sa.Uuid(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["analysis_id"], ["ai_analyses.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["incident_id"], ["incidents.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["repository_id"], ["repositories.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["requested_by_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["rejected_by_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_code_suggestions_incident", "code_suggestions", ["incident_id"])


def downgrade() -> None:
    op.drop_index("ix_code_suggestions_incident", table_name="code_suggestions")
    op.drop_table("code_suggestions")
    op.drop_index("ux_code_access_grants_active", table_name="code_access_grants")
    op.drop_table("code_access_grants")
    bind = op.get_bind()
    postgresql.ENUM(name="confidence_level").drop(bind, checkfirst=True)
    postgresql.ENUM(name="risk_level").drop(bind, checkfirst=True)
    postgresql.ENUM(name="suggestion_status").drop(bind, checkfirst=True)
    postgresql.ENUM(name="code_access_scope").drop(bind, checkfirst=True)
