"""Phase 9 table: pull_request_proposals.

Revision ID: 20261206_2300_phase9_prs
Revises: 20261206_2200_phase8_code
Create Date: 2026-12-06 23:00:00+00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "20261206_2300_phase9_prs"
down_revision: str | None = "20261206_2200_phase8_code"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()

    pr_status = postgresql.ENUM(
        "creating",
        "open",
        "merged",
        "closed",
        "failed",
        name="pr_status",
        create_type=False,
    )
    pr_checks_status = postgresql.ENUM(
        "none",
        "pending",
        "success",
        "failure",
        name="pr_checks_status",
        create_type=False,
    )
    verification_status = postgresql.ENUM(
        "not_started",
        "pending",
        "verified",
        "not_verified",
        "inconclusive",
        name="verification_status",
        create_type=False,
    )

    pr_status.create(bind, checkfirst=True)
    pr_checks_status.create(bind, checkfirst=True)
    verification_status.create(bind, checkfirst=True)

    op.create_table(
        "pull_request_proposals",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("code_suggestion_id", sa.Uuid(), nullable=False),
        sa.Column("approved_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("approved_diff_sha256", sa.CHAR(length=64), nullable=False),
        sa.Column("branch_name", sa.String(length=255), nullable=False),
        sa.Column("status", pr_status, nullable=False),
        sa.Column("github_pr_number", sa.Integer(), nullable=True),
        sa.Column("github_pr_url", sa.String(length=500), nullable=True),
        sa.Column("head_sha", sa.CHAR(length=40), nullable=True),
        sa.Column(
            "checks_status",
            pr_checks_status,
            server_default=sa.text("'none'"),
            nullable=False,
        ),
        sa.Column("merge_commit_sha", sa.CHAR(length=40), nullable=True),
        sa.Column(
            "verification_status",
            verification_status,
            server_default=sa.text("'not_started'"),
            nullable=False,
        ),
        sa.Column("verification_deployment_id", sa.Uuid(), nullable=True),
        sa.Column("verification_window_ends_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "verification_details",
            postgresql.JSONB(),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("error_code", sa.String(length=60), nullable=True),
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
        sa.ForeignKeyConstraint(
            ["code_suggestion_id"], ["code_suggestions.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["approved_by_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(
            ["verification_deployment_id"], ["deployments.id"], ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code_suggestion_id", name="uq_pr_proposals_suggestion"),
    )
    op.create_index("ix_pr_proposals_repo_number", "pull_request_proposals", ["github_pr_number"])
    op.create_index("ix_pr_proposals_head_sha", "pull_request_proposals", ["head_sha"])


def downgrade() -> None:
    op.drop_index("ix_pr_proposals_head_sha", table_name="pull_request_proposals")
    op.drop_index("ix_pr_proposals_repo_number", table_name="pull_request_proposals")
    op.drop_table("pull_request_proposals")
    bind = op.get_bind()
    postgresql.ENUM(name="verification_status").drop(bind, checkfirst=True)
    postgresql.ENUM(name="pr_checks_status").drop(bind, checkfirst=True)
    postgresql.ENUM(name="pr_status").drop(bind, checkfirst=True)
