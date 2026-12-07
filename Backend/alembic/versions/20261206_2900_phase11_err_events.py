"""Phase 11.5 error_events table, indexes, and PostgreSQL RLS policy.

Revision ID: 20261206_2900_phase11_err_events
Revises: 20261206_2800_phase11_channels
Create Date: 20261206 29:00:00.000000+00:00
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "20261206_2900_phase11_err_events"
down_revision = "20261206_2800_phase11_channels"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "error_events",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "environment",
            sa.String(length=40),
            server_default=sa.text("'production'"),
            nullable=False,
        ),
        sa.Column("release_sha", sa.String(length=64), nullable=True),
        sa.Column("exception_type", sa.String(length=120), nullable=False),
        sa.Column("message", sa.String(length=1000), nullable=False),
        sa.Column("stacktrace", sa.Text(), nullable=True),
        sa.Column(
            "frames",
            postgresql.JSONB(astext_type=sa.Text()).with_variant(sa.String(), "sqlite"),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "tags",
            postgresql.JSONB(astext_type=sa.Text()).with_variant(sa.String(), "sqlite"),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("request_path", sa.String(length=500), nullable=True),
        sa.Column("fingerprint", sa.String(length=64), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_error_events_project_occurred",
        "error_events",
        ["project_id", sa.literal_column("occurred_at DESC")],
        unique=False,
    )
    op.create_index(
        "ix_error_events_org_created",
        "error_events",
        ["organization_id", sa.literal_column("created_at DESC")],
        unique=False,
    )

    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON public.error_events TO stackwatch_app;")
    op.execute("ALTER TABLE public.error_events ENABLE ROW LEVEL SECURITY;")
    op.execute(
        """
        CREATE POLICY error_events_tenant_isolation ON public.error_events
        FOR ALL
        USING (public.app_has_org_access(organization_id))
        WITH CHECK (public.app_has_org_access(organization_id));
        """
    )


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS error_events_tenant_isolation ON public.error_events;")
    op.execute("ALTER TABLE public.error_events DISABLE ROW LEVEL SECURITY;")
    op.execute("REVOKE ALL PRIVILEGES ON public.error_events FROM stackwatch_app;")
    op.drop_index("ix_error_events_org_created", table_name="error_events")
    op.drop_index("ix_error_events_project_occurred", table_name="error_events")
    op.drop_table("error_events")
