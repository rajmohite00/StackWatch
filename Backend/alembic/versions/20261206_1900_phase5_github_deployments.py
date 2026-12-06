"""Phase 5 tables: github_installations, repositories, github_webhook_deliveries, deployments, project repository links.

Revision ID: 20261206_1900_phase5_github_deployments
Revises: 20261206_1800_phase4_ssl_incidents_notifications
Create Date: 2026-12-06 19:00:00+00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "20261206_1900_phase5_github_deployments"
down_revision: str | None = "20261206_1800_phase4_ssl_incidents_notifications"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    github_app_kind = postgresql.ENUM(
        "core",
        "code_access",
        name="github_app_kind",
        create_type=False,
    )
    webhook_delivery_status = postgresql.ENUM(
        "received",
        "processed",
        "ignored",
        "failed",
        name="webhook_delivery_status",
        create_type=False,
    )
    deployment_source_mode = postgresql.ENUM(
        "github_deployments",
        "workflow_runs",
        "push_to_branch",
        "api_only",
        name="deployment_source_mode",
        create_type=False,
    )
    deployment_source = postgresql.ENUM(
        "github_deployment",
        "workflow_run",
        "push",
        "api",
        name="deployment_source",
        create_type=False,
    )
    deployment_status = postgresql.ENUM(
        "pending",
        "in_progress",
        "success",
        "failure",
        "error",
        "inactive",
        name="deployment_status",
        create_type=False,
    )

    github_app_kind.create(op.get_bind(), checkfirst=True)
    webhook_delivery_status.create(op.get_bind(), checkfirst=True)
    deployment_source_mode.create(op.get_bind(), checkfirst=True)
    deployment_source.create(op.get_bind(), checkfirst=True)
    deployment_status.create(op.get_bind(), checkfirst=True)

    op.create_table(
        "github_installations",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("app_kind", github_app_kind, nullable=False),
        sa.Column("github_installation_id", sa.BigInteger(), nullable=False),
        sa.Column("account_login", sa.String(100), nullable=False),
        sa.Column("account_type", sa.String(20), nullable=False),
        sa.Column("account_github_id", sa.BigInteger(), nullable=False),
        sa.Column("repository_selection", sa.String(10), nullable=False),
        sa.Column(
            "permissions",
            postgresql.JSONB(),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("suspended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("installed_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("removed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["installed_by_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "app_kind",
            "github_installation_id",
            name="uq_github_installations_app_install",
        ),
    )
    op.create_index("ix_github_installations_org", "github_installations", ["organization_id"])

    op.create_table(
        "repositories",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("github_repo_id", sa.BigInteger(), nullable=False),
        sa.Column("full_name", sa.String(200), nullable=False),
        sa.Column("default_branch", sa.String(255), nullable=False),
        sa.Column("is_private", sa.Boolean(), nullable=False),
        sa.Column("html_url", sa.String(500), nullable=False),
        sa.Column("is_archived", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("core_installation_id", sa.Uuid(), nullable=True),
        sa.Column("code_installation_id", sa.Uuid(), nullable=True),
        sa.Column("removed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["code_installation_id"], ["github_installations.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["core_installation_id"], ["github_installations.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "organization_id", "github_repo_id", name="uq_repositories_org_github_repo"
        ),
    )

    op.create_table(
        "github_webhook_deliveries",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("delivery_id", sa.String(100), nullable=False),
        sa.Column("app_kind", github_app_kind, nullable=False),
        sa.Column("event", sa.String(50), nullable=False),
        sa.Column("action", sa.String(50), nullable=True),
        sa.Column("github_installation_id", sa.BigInteger(), nullable=True),
        sa.Column("payload", postgresql.JSONB(), nullable=False),
        sa.Column("status", webhook_delivery_status, nullable=False),
        sa.Column("error", sa.String(500), nullable=True),
        sa.Column(
            "received_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("delivery_id", name="uq_github_webhook_delivery_id"),
    )

    op.create_table(
        "deployments",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("repository_id", sa.Uuid(), nullable=True),
        sa.Column("source", deployment_source, nullable=False),
        sa.Column("external_id", sa.String(100), nullable=False),
        sa.Column("environment", sa.String(40), nullable=False),
        sa.Column("status", deployment_status, nullable=False),
        sa.Column("commit_sha", sa.String(40), nullable=True),
        sa.Column("commit_message", sa.String(1000), nullable=True),
        sa.Column("commit_author", sa.String(200), nullable=True),
        sa.Column("ref", sa.String(255), nullable=True),
        sa.Column("html_url", sa.String(500), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("early_comparison_done_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("final_comparison_done_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["repository_id"], ["repositories.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "project_id",
            "source",
            "external_id",
            name="uq_deployments_project_source_external",
        ),
    )
    op.create_index(
        "ix_deployments_project_finished",
        "deployments",
        ["project_id", sa.text("finished_at DESC")],
    )
    op.create_index("ix_deployments_commit_sha", "deployments", ["project_id", "commit_sha"])
    op.create_index(
        "ix_deployments_comparison_due",
        "deployments",
        ["finished_at"],
        postgresql_where=sa.text("status = 'success' AND final_comparison_done_at IS NULL"),
    )

    op.add_column("projects", sa.Column("repository_id", sa.Uuid(), nullable=True))
    op.add_column(
        "projects",
        sa.Column(
            "deployment_source",
            deployment_source_mode,
            server_default=sa.text("'api_only'"),
            nullable=False,
        ),
    )
    op.add_column("projects", sa.Column("deployment_branch", sa.String(255), nullable=True))
    op.add_column("projects", sa.Column("deployment_workflow_name", sa.String(255), nullable=True))
    op.create_foreign_key(
        "fk_projects_repository_id",
        "projects",
        "repositories",
        ["repository_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index("ix_projects_repository_id", "projects", ["repository_id"])

    op.add_column("incidents", sa.Column("deployment_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        "fk_incidents_deployment_id",
        "incidents",
        "deployments",
        ["deployment_id"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint("fk_incidents_deployment_id", "incidents", type_="foreignkey")
    op.drop_column("incidents", "deployment_id")
    op.drop_index("ix_projects_repository_id", table_name="projects")
    op.drop_constraint("fk_projects_repository_id", "projects", type_="foreignkey")
    op.drop_column("projects", "deployment_workflow_name")
    op.drop_column("projects", "deployment_branch")
    op.drop_column("projects", "deployment_source")
    op.drop_column("projects", "repository_id")

    op.drop_index("ix_deployments_comparison_due", table_name="deployments")
    op.drop_index("ix_deployments_commit_sha", table_name="deployments")
    op.drop_index("ix_deployments_project_finished", table_name="deployments")
    op.drop_table("deployments")

    op.drop_table("github_webhook_deliveries")
    op.drop_table("repositories")
    op.drop_index("ix_github_installations_org", table_name="github_installations")
    op.drop_table("github_installations")

    postgresql.ENUM(name="deployment_status").drop(op.get_bind(), checkfirst=True)
    postgresql.ENUM(name="deployment_source").drop(op.get_bind(), checkfirst=True)
    postgresql.ENUM(name="deployment_source_mode").drop(op.get_bind(), checkfirst=True)
    postgresql.ENUM(name="webhook_delivery_status").drop(op.get_bind(), checkfirst=True)
    postgresql.ENUM(name="github_app_kind").drop(op.get_bind(), checkfirst=True)
