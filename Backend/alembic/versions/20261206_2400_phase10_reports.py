"""Phase 10 reports table.

Revision ID: 20261206_2400_phase10_rep
Revises: 20261206_2300_phase9_prs
Create Date: 2026-12-06 24:00:00.000000+00:00
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "20261206_2400_phase10_rep"
down_revision = "20261206_2300_phase9_prs"
branch_labels = None
depends_on = None


def upgrade() -> None:
    report_type = postgresql.ENUM(
        "uptime",
        "incidents",
        "deployments",
        name="report_type",
        create_type=False,
    )
    report_format = postgresql.ENUM(
        "csv",
        "json",
        name="report_format",
        create_type=False,
    )
    job_status = postgresql.ENUM(
        "queued",
        "running",
        "completed",
        "failed",
        name="job_status",
        create_type=False,
    )

    op.execute(
        """
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'report_type') THEN
                CREATE TYPE report_type AS ENUM ('uptime', 'incidents', 'deployments');
            END IF;
            IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'report_format') THEN
                CREATE TYPE report_format AS ENUM ('csv', 'json');
            END IF;
        END$$;
        """
    )

    op.create_table(
        "reports",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("type", report_type, nullable=False),
        sa.Column("format", report_format, nullable=False),
        sa.Column("range_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("range_end", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", job_status, nullable=False, server_default=sa.text("'queued'")),
        sa.Column("content", sa.LargeBinary(), nullable=True),
        sa.Column("content_type", sa.String(length=50), nullable=True),
        sa.Column("size_bytes", sa.Integer(), nullable=True),
        sa.Column("requested_by_user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["requested_by_user_id"], ["users.id"], ondelete="SET NULL"),
    )
    op.create_index(
        "ix_reports_project_created",
        "reports",
        ["project_id", sa.text("created_at DESC")],
    )
    op.create_index("ix_reports_expires_at", "reports", ["expires_at"])


def downgrade() -> None:
    op.drop_index("ix_reports_expires_at", table_name="reports")
    op.drop_index("ix_reports_project_created", table_name="reports")
    op.drop_table("reports")
    op.execute("DROP TYPE IF EXISTS report_format;")
    op.execute("DROP TYPE IF EXISTS report_type;")
