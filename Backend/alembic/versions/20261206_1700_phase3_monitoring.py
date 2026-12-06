"""Phase 3 tables: monitors, check_results (partitioned), check_rollups_hourly.

Revision ID: 20261206_1700_phase3_monitoring
Revises: 20261206_1600_phase2_projects
Create Date: 2026-12-06 17:00:00+00:00
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime, timedelta

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "20261206_1700_phase3_monitoring"
down_revision: str | None = "20261206_1600_phase2_projects"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    monitor_type = postgresql.ENUM("http", "api", name="monitor_type", create_type=False)
    http_method = postgresql.ENUM(
        "GET", "HEAD", "POST", "PUT", "PATCH", "OPTIONS", name="http_method", create_type=False
    )
    monitor_status = postgresql.ENUM("active", "paused", name="monitor_status", create_type=False)
    monitor_state = postgresql.ENUM(
        "up", "down", "degraded", "unknown", name="monitor_state", create_type=False
    )
    check_error_kind = postgresql.ENUM(
        "timeout",
        "dns_failure",
        "connection_refused",
        "connection_error",
        "tls_error",
        "http_status",
        "assertion_failed",
        "blocked_target",
        "too_many_redirects",
        "response_too_large",
        "internal_error",
        name="check_error_kind",
        create_type=False,
    )

    for enum_type in (
        monitor_type,
        http_method,
        monitor_status,
        monitor_state,
        check_error_kind,
    ):
        enum_type.create(op.get_bind(), checkfirst=True)

    op.create_table(
        "monitors",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("type", monitor_type, nullable=False),
        sa.Column("url", sa.String(length=2048), nullable=False),
        sa.Column("method", http_method, server_default=sa.text("'GET'"), nullable=False),
        sa.Column("request_headers_encrypted", sa.LargeBinary(), nullable=True),
        sa.Column("request_body_encrypted", sa.LargeBinary(), nullable=True),
        sa.Column("expected_status_codes", sa.String(length=100), nullable=False),
        sa.Column(
            "assertions", postgresql.JSONB(), server_default=sa.text("'[]'::jsonb"), nullable=False
        ),
        sa.Column("interval_seconds", sa.Integer(), nullable=False),
        sa.Column("timeout_ms", sa.Integer(), server_default=sa.text("10000"), nullable=False),
        sa.Column(
            "failure_threshold", sa.SmallInteger(), server_default=sa.text("2"), nullable=False
        ),
        sa.Column(
            "recovery_threshold", sa.SmallInteger(), server_default=sa.text("2"), nullable=False
        ),
        sa.Column("latency_threshold_ms", sa.Integer(), nullable=True),
        sa.Column("follow_redirects", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column(
            "ssl_check_enabled", sa.Boolean(), server_default=sa.text("true"), nullable=False
        ),
        sa.Column("status", monitor_status, server_default=sa.text("'active'"), nullable=False),
        sa.Column(
            "current_state", monitor_state, server_default=sa.text("'unknown'"), nullable=False
        ),
        sa.Column(
            "consecutive_failures", sa.Integer(), server_default=sa.text("0"), nullable=False
        ),
        sa.Column(
            "consecutive_successes", sa.Integer(), server_default=sa.text("0"), nullable=False
        ),
        sa.Column("last_checked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("next_check_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("next_ssl_check_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "interval_seconds IN (60, 300, 900, 1800, 3600)", name="ck_monitors_interval"
        ),
        sa.CheckConstraint("timeout_ms BETWEEN 1000 AND 30000", name="ck_monitors_timeout"),
        sa.CheckConstraint(
            "failure_threshold BETWEEN 1 AND 5", name="ck_monitors_failure_threshold"
        ),
        sa.CheckConstraint(
            "recovery_threshold BETWEEN 1 AND 5", name="ck_monitors_recovery_threshold"
        ),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_monitors_due",
        "monitors",
        ["next_check_at"],
        postgresql_where=sa.text("status = 'active' AND deleted_at IS NULL"),
    )
    op.create_index("ix_monitors_project", "monitors", ["project_id"])
    op.create_index("ix_monitors_org", "monitors", ["organization_id"])
    op.create_index(
        "ix_monitors_ssl_due",
        "monitors",
        ["next_ssl_check_at"],
        postgresql_where=sa.text("ssl_check_enabled AND deleted_at IS NULL"),
    )

    op.create_table(
        "check_results",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("checked_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("monitor_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("scheduled_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("attempt", sa.SmallInteger(), server_default=sa.text("1"), nullable=False),
        sa.Column("success", sa.Boolean(), nullable=False),
        sa.Column("status_code", sa.SmallInteger(), nullable=True),
        sa.Column("response_time_ms", sa.Integer(), nullable=True),
        sa.Column("dns_ms", sa.Integer(), nullable=True),
        sa.Column("connect_ms", sa.Integer(), nullable=True),
        sa.Column("tls_ms", sa.Integer(), nullable=True),
        sa.Column("ttfb_ms", sa.Integer(), nullable=True),
        sa.Column("response_size_bytes", sa.Integer(), nullable=True),
        sa.Column("resolved_ip", postgresql.INET(), nullable=True),
        sa.Column("error_kind", check_error_kind, nullable=True),
        sa.Column("error_message", sa.String(length=500), nullable=True),
        sa.Column("assertion_failures", postgresql.JSONB(), nullable=True),
        sa.Column("response_snippet", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(["monitor_id"], ["monitors.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", "checked_at"),
        postgresql_partition_by="RANGE (checked_at)",
    )
    op.create_index(
        "ix_check_results_monitor_time",
        "check_results",
        ["monitor_id", sa.text("checked_at DESC")],
    )

    # Create initial 8 daily partitions (today-1 through today+6) per Backend Guide §12.11
    base_day = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    for offset in range(-1, 7):
        day = base_day + timedelta(days=offset)
        next_day = day + timedelta(days=1)
        part_name = f"check_results_p{day.strftime('%Y%m%d')}"
        op.execute(
            f"CREATE TABLE IF NOT EXISTS {part_name} PARTITION OF check_results "
            f"FOR VALUES FROM ('{day.isoformat()}') TO ('{next_day.isoformat()}')"
        )

    op.create_table(
        "check_rollups_hourly",
        sa.Column("monitor_id", sa.Uuid(), nullable=False),
        sa.Column("bucket_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("total_count", sa.Integer(), nullable=False),
        sa.Column("success_count", sa.Integer(), nullable=False),
        sa.Column("avg_ms", sa.Integer(), nullable=True),
        sa.Column("p50_ms", sa.Integer(), nullable=True),
        sa.Column("p95_ms", sa.Integer(), nullable=True),
        sa.Column("p99_ms", sa.Integer(), nullable=True),
        sa.Column("min_ms", sa.Integer(), nullable=True),
        sa.Column("max_ms", sa.Integer(), nullable=True),
        sa.Column("status_code_counts", postgresql.JSONB(), nullable=False),
        sa.Column("error_kind_counts", postgresql.JSONB(), nullable=False),
        sa.ForeignKeyConstraint(["monitor_id"], ["monitors.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("monitor_id", "bucket_start"),
    )


def downgrade() -> None:
    op.drop_table("check_rollups_hourly")
    op.drop_table("check_results")
    op.drop_index("ix_monitors_ssl_due", table_name="monitors")
    op.drop_index("ix_monitors_org", table_name="monitors")
    op.drop_index("ix_monitors_project", table_name="monitors")
    op.drop_index("ix_monitors_due", table_name="monitors")
    op.drop_table("monitors")
    for name in (
        "check_error_kind",
        "monitor_state",
        "monitor_status",
        "http_method",
        "monitor_type",
    ):
        sa.Enum(name=name).drop(op.get_bind(), checkfirst=True)
