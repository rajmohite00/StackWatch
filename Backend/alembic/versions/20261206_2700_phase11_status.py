"""Phase 11.3 public status pages per project.

Revision ID: 20261206_2700_phase11_status
Revises: 20261206_2600_phase11_rls
Create Date: 20261206 27:00:00.000000+00:00
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "20261206_2700_phase11_status"
down_revision = "20261206_2600_phase11_rls"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "projects",
        sa.Column(
            "public_status_enabled",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
    )
    op.add_column(
        "projects",
        sa.Column("public_status_slug", sa.String(length=64), nullable=True),
    )
    op.add_column(
        "projects",
        sa.Column("public_status_title", sa.String(length=120), nullable=True),
    )
    op.add_column(
        "projects",
        sa.Column("public_status_description", sa.String(length=500), nullable=True),
    )
    op.create_index(
        "ux_projects_public_status_slug_active",
        "projects",
        ["public_status_slug"],
        unique=True,
        postgresql_where=sa.text("deleted_at IS NULL AND public_status_slug IS NOT NULL"),
    )
    op.execute(
        """
        CREATE OR REPLACE FUNCTION public.app_resolve_public_status_org(target_slug text)
        RETURNS TABLE(project_id uuid, organization_id uuid)
        LANGUAGE sql
        STABLE
        SECURITY DEFINER
        SET search_path = public
        AS $$
            SELECT p.id, p.organization_id
            FROM public.projects p
            WHERE p.deleted_at IS NULL
              AND p.public_status_enabled IS TRUE
              AND p.public_status_slug = target_slug
            LIMIT 1;
        $$;
        """
    )
    op.execute("GRANT EXECUTE ON FUNCTION public.app_resolve_public_status_org(text) TO PUBLIC;")


def downgrade() -> None:
    op.execute("DROP FUNCTION IF EXISTS public.app_resolve_public_status_org(text);")
    op.drop_index("ux_projects_public_status_slug_active", table_name="projects")
    op.drop_column("projects", "public_status_description")
    op.drop_column("projects", "public_status_title")
    op.drop_column("projects", "public_status_slug")
    op.drop_column("projects", "public_status_enabled")
