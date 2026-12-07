"""Phase 11.7 maintenance windows and check_results.in_maintenance column.

Revision ID: 20261206_3100_phase11_maint
Revises: 20261206_3000_phase11_regions
Create Date: 20261206 31:00:00.000000+00:00
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "20261206_3100_phase11_maint"
down_revision = "20261206_3000_phase11_regions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "maintenance_windows",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("title", sa.String(length=120), nullable=False),
        sa.Column("reason", sa.String(length=500), nullable=True),
        sa.Column(
            "monitor_ids",
            postgresql.ARRAY(postgresql.UUID(as_uuid=True)).with_variant(sa.String(), "sqlite"),
            nullable=True,
        ),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by_user_id", postgresql.UUID(as_uuid=True), nullable=True),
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
        sa.CheckConstraint("ends_at > starts_at", name="ck_maintenance_windows_range"),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_maintenance_windows_project_time",
        "maintenance_windows",
        ["project_id", "starts_at", "ends_at"],
        unique=False,
    )

    op.execute(
        "GRANT SELECT, INSERT, UPDATE, DELETE ON public.maintenance_windows TO stackwatch_app;"
    )
    op.execute("ALTER TABLE public.maintenance_windows ENABLE ROW LEVEL SECURITY;")
    op.execute(
        """
        CREATE POLICY maintenance_windows_tenant_isolation ON public.maintenance_windows
        FOR ALL
        USING (public.app_has_org_access(organization_id))
        WITH CHECK (public.app_has_org_access(organization_id));
        """
    )

    op.add_column(
        "check_results",
        sa.Column(
            "in_maintenance",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
    )


def downgrade() -> None:
    op.drop_column("check_results", "in_maintenance")
    op.execute(
        "DROP POLICY IF EXISTS maintenance_windows_tenant_isolation ON public.maintenance_windows;"
    )
    op.execute("ALTER TABLE public.maintenance_windows DISABLE ROW LEVEL SECURITY;")
    op.execute("REVOKE ALL PRIVILEGES ON public.maintenance_windows FROM stackwatch_app;")
    op.drop_index("ix_maintenance_windows_project_time", table_name="maintenance_windows")
    op.drop_table("maintenance_windows")
