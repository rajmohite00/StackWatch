"""Phase 3: User Flow Monitoring tables.

Revision ID: 20261220_1500_phase3_user_flows
Revises: 20261206_3400_phase11_billing
Create Date: 2026-12-20 15:00:00.000000+00:00
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "20261220_1500_phase3_user_flows"
down_revision = "20261206_3400_phase11_billing"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for enum_sql in (
        """
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'flow_status') THEN
                CREATE TYPE flow_status AS ENUM ('active', 'paused');
            END IF;
            IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'flow_run_status') THEN
                CREATE TYPE flow_run_status AS ENUM ('queued', 'running', 'passed', 'failed', 'error');
            END IF;
            IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'flow_step_type') THEN
                CREATE TYPE flow_step_type AS ENUM (
                    'navigate', 'click', 'enter_text', 'select_option',
                    'wait_for_element', 'verify_element_exists', 'verify_text',
                    'verify_url', 'verify_page_loaded'
                );
            END IF;
            IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'flow_step_status') THEN
                CREATE TYPE flow_step_status AS ENUM ('pending', 'running', 'passed', 'failed', 'skipped');
            END IF;
            IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'flow_trigger_type') THEN
                CREATE TYPE flow_trigger_type AS ENUM ('manual', 'scheduled');
            END IF;
        END $$;
        """,
    ):
        op.execute(enum_sql)

    flow_status = postgresql.ENUM("active", "paused", name="flow_status", create_type=False)
    flow_run_status = postgresql.ENUM(
        "queued", "running", "passed", "failed", "error", name="flow_run_status", create_type=False
    )
    flow_step_type = postgresql.ENUM(
        "navigate",
        "click",
        "enter_text",
        "select_option",
        "wait_for_element",
        "verify_element_exists",
        "verify_text",
        "verify_url",
        "verify_page_loaded",
        name="flow_step_type",
        create_type=False,
    )
    flow_step_status = postgresql.ENUM(
        "pending",
        "running",
        "passed",
        "failed",
        "skipped",
        name="flow_step_status",
        create_type=False,
    )
    flow_trigger_type = postgresql.ENUM(
        "manual", "scheduled", name="flow_trigger_type", create_type=False
    )

    op.create_table(
        "user_flows",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column(
            "organization_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "project_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("description", sa.String(length=500), nullable=True),
        sa.Column("base_url", sa.String(length=2048), nullable=False),
        sa.Column("start_path", sa.String(length=1024), server_default=sa.text("'/'"), nullable=False),
        sa.Column("secrets_encrypted", sa.LargeBinary(), nullable=True),
        sa.Column("secret_keys", postgresql.JSONB(), server_default=sa.text("'[]'::jsonb"), nullable=False),
        sa.Column("is_test_environment_confirmed", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("status", flow_status, server_default=sa.text("'active'"), nullable=False),
        sa.Column("schedule_enabled", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("interval_seconds", sa.Integer(), server_default=sa.text("1800"), nullable=False),
        sa.Column("timeout_ms", sa.Integer(), server_default=sa.text("60000"), nullable=False),
        sa.Column("block_heavy_assets", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("last_status", flow_run_status, nullable=True),
        sa.Column("last_duration_ms", sa.Integer(), nullable=True),
        sa.Column("last_error_summary", sa.String(length=500), nullable=True),
        sa.Column("last_failed_step_name", sa.String(length=120), nullable=True),
        sa.Column("last_run_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("next_run_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("consecutive_failures", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column(
            "created_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "interval_seconds IN (300, 900, 1800, 3600, 7200, 21600, 86400)",
            name="ck_user_flows_interval",
        ),
        sa.CheckConstraint("timeout_ms BETWEEN 5000 AND 120000", name="ck_user_flows_timeout"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_user_flows_org", "user_flows", ["organization_id"])
    op.create_index("ix_user_flows_project", "user_flows", ["project_id"])
    op.create_index(
        "ix_user_flows_due",
        "user_flows",
        ["next_run_at"],
        postgresql_where=sa.text("status = 'active' AND schedule_enabled AND deleted_at IS NULL"),
    )

    op.create_table(
        "user_flow_steps",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column(
            "flow_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("user_flows.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("step_order", sa.SmallInteger(), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("step_type", flow_step_type, nullable=False),
        sa.Column("selector", sa.String(length=512), nullable=True),
        sa.Column("value", sa.String(length=2048), nullable=True),
        sa.Column("expected_value", sa.String(length=1024), nullable=True),
        sa.Column("timeout_ms", sa.Integer(), server_default=sa.text("10000"), nullable=False),
        sa.Column("config", postgresql.JSONB(), server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("step_order >= 1", name="ck_user_flow_steps_order"),
        sa.CheckConstraint("timeout_ms BETWEEN 1000 AND 30000", name="ck_user_flow_steps_timeout"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_user_flow_steps_flow_order", "user_flow_steps", ["flow_id", "step_order"], unique=True)

    op.create_table(
        "user_flow_executions",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column(
            "organization_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "project_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "flow_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("user_flows.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("trigger", flow_trigger_type, server_default=sa.text("'manual'"), nullable=False),
        sa.Column("status", flow_run_status, server_default=sa.text("'queued'"), nullable=False),
        sa.Column("runner_mode", sa.String(length=32), server_default=sa.text("'local'"), nullable=False),
        sa.Column("total_steps", sa.SmallInteger(), server_default=sa.text("0"), nullable=False),
        sa.Column("completed_steps", sa.SmallInteger(), server_default=sa.text("0"), nullable=False),
        sa.Column("current_step_order", sa.SmallInteger(), nullable=True),
        sa.Column("current_step_name", sa.String(length=120), nullable=True),
        sa.Column("failed_step_order", sa.SmallInteger(), nullable=True),
        sa.Column("failed_step_name", sa.String(length=120), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("diagnostics", postgresql.JSONB(), server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.Column("ai_analysis", postgresql.JSONB(), nullable=True),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "triggered_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_user_flow_executions_flow_created", "user_flow_executions", ["flow_id", "created_at"])
    op.create_index("ix_user_flow_executions_org_status", "user_flow_executions", ["organization_id", "status"])

    op.create_table(
        "user_flow_step_results",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column(
            "execution_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("user_flow_executions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("step_order", sa.SmallInteger(), nullable=False),
        sa.Column("step_name", sa.String(length=120), nullable=False),
        sa.Column("step_type", flow_step_type, nullable=False),
        sa.Column("status", flow_step_status, server_default=sa.text("'pending'"), nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("page_url", sa.String(length=2048), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_user_flow_step_results_exec_order", "user_flow_step_results", ["execution_id", "step_order"], unique=True)


def downgrade() -> None:
    op.drop_table("user_flow_step_results")
    op.drop_table("user_flow_executions")
    op.drop_table("user_flow_steps")
    op.drop_table("user_flows")
    for enum_name in (
        "flow_trigger_type",
        "flow_step_status",
        "flow_step_type",
        "flow_run_status",
        "flow_status",
    ):
        op.execute(f"DROP TYPE IF EXISTS {enum_name}")
