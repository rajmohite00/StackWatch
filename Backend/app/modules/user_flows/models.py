"""SQLAlchemy models for User Flow Monitoring."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    SmallInteger,
    String,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, SoftDeleteMixin, TimestampMixin, UUIDPrimaryKeyMixin
from app.modules.user_flows.enums import (
    FlowRunStatus,
    FlowStatus,
    FlowStepStatus,
    FlowStepType,
    FlowTriggerType,
)


class UserFlow(UUIDPrimaryKeyMixin, TimestampMixin, SoftDeleteMixin, Base):
    """Configured end-to-end synthetic user journey."""

    __tablename__ = "user_flows"

    organization_id: Mapped[UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    project_id: Mapped[UUID] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[str | None] = mapped_column(String(500), nullable=True)
    base_url: Mapped[str] = mapped_column(String(2048), nullable=False)
    start_path: Mapped[str] = mapped_column(
        String(1024), nullable=False, default="/", server_default=text("'/'")
    )
    # Encrypted JSON dict of dedicated test variables (e.g. {"TEST_EMAIL": "..."}).
    # Values are NEVER exposed via API responses or logs.
    secrets_encrypted: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    secret_keys: Mapped[list[str]] = mapped_column(
        JSONB().with_variant(JSON(), "sqlite"),
        nullable=False,
        default=list,
        server_default=text("'[]'::jsonb"),
    )
    is_test_environment_confirmed: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    status: Mapped[FlowStatus] = mapped_column(
        Enum(FlowStatus, name="flow_status", values_callable=lambda e: [m.value for m in e]),
        nullable=False,
        default=FlowStatus.ACTIVE,
        server_default=text("'active'"),
    )
    schedule_enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    interval_seconds: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1800, server_default=text("1800")
    )
    timeout_ms: Mapped[int] = mapped_column(
        Integer, nullable=False, default=60000, server_default=text("60000")
    )
    block_heavy_assets: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    last_status: Mapped[FlowRunStatus | None] = mapped_column(
        Enum(
            FlowRunStatus,
            name="flow_run_status",
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=True,
    )
    last_duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    last_error_summary: Mapped[str | None] = mapped_column(String(500), nullable=True)
    last_failed_step_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    next_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    consecutive_failures: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    created_by_user_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    __table_args__ = (
        CheckConstraint(
            "interval_seconds IN (300, 900, 1800, 3600, 7200, 21600, 86400)",
            name="ck_user_flows_interval",
        ),
        CheckConstraint("timeout_ms BETWEEN 5000 AND 120000", name="ck_user_flows_timeout"),
        Index("ix_user_flows_org", "organization_id"),
        Index("ix_user_flows_project", "project_id"),
        Index(
            "ix_user_flows_due",
            "next_run_at",
            postgresql_where=text("status = 'active' AND schedule_enabled AND deleted_at IS NULL"),
        ),
    )


class UserFlowStep(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Ordered action or assertion step within a UserFlow."""

    __tablename__ = "user_flow_steps"

    flow_id: Mapped[UUID] = mapped_column(
        ForeignKey("user_flows.id", ondelete="CASCADE"), nullable=False
    )
    step_order: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    step_type: Mapped[FlowStepType] = mapped_column(
        Enum(FlowStepType, name="flow_step_type", values_callable=lambda e: [m.value for m in e]),
        nullable=False,
    )
    selector: Mapped[str | None] = mapped_column(String(512), nullable=True)
    value: Mapped[str | None] = mapped_column(String(2048), nullable=True)
    expected_value: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    timeout_ms: Mapped[int] = mapped_column(
        Integer, nullable=False, default=10000, server_default=text("10000")
    )
    config: Mapped[dict[str, Any]] = mapped_column(
        JSONB().with_variant(JSON(), "sqlite"),
        nullable=False,
        default=dict,
        server_default=text("'{}'::jsonb"),
    )

    __table_args__ = (
        CheckConstraint("step_order >= 1", name="ck_user_flow_steps_order"),
        CheckConstraint("timeout_ms BETWEEN 1000 AND 30000", name="ck_user_flow_steps_timeout"),
        Index("ix_user_flow_steps_flow_order", "flow_id", "step_order", unique=True),
    )


class UserFlowExecution(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Single run record of a UserFlow with live progress metadata."""

    __tablename__ = "user_flow_executions"

    organization_id: Mapped[UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    project_id: Mapped[UUID] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    flow_id: Mapped[UUID] = mapped_column(
        ForeignKey("user_flows.id", ondelete="CASCADE"), nullable=False
    )
    trigger: Mapped[FlowTriggerType] = mapped_column(
        Enum(
            FlowTriggerType,
            name="flow_trigger_type",
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=False,
        default=FlowTriggerType.MANUAL,
        server_default=text("'manual'"),
    )
    status: Mapped[FlowRunStatus] = mapped_column(
        Enum(
            FlowRunStatus,
            name="flow_run_status",
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=False,
        default=FlowRunStatus.QUEUED,
        server_default=text("'queued'"),
    )
    runner_mode: Mapped[str] = mapped_column(
        String(32), nullable=False, default="local", server_default=text("'local'")
    )
    total_steps: Mapped[int] = mapped_column(
        SmallInteger, nullable=False, default=0, server_default=text("0")
    )
    completed_steps: Mapped[int] = mapped_column(
        SmallInteger, nullable=False, default=0, server_default=text("0")
    )
    current_step_order: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    current_step_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    failed_step_order: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    failed_step_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    diagnostics: Mapped[dict[str, Any]] = mapped_column(
        JSONB().with_variant(JSON(), "sqlite"),
        nullable=False,
        default=dict,
        server_default=text("'{}'::jsonb"),
    )
    ai_analysis: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB().with_variant(JSON(), "sqlite"), nullable=True
    )
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    triggered_by_user_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    __table_args__ = (
        Index("ix_user_flow_executions_flow_created", "flow_id", "created_at"),
        Index("ix_user_flow_executions_org_status", "organization_id", "status"),
    )


class UserFlowStepResult(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Per-step outcome and timing recorded during a UserFlowExecution."""

    __tablename__ = "user_flow_step_results"

    execution_id: Mapped[UUID] = mapped_column(
        ForeignKey("user_flow_executions.id", ondelete="CASCADE"), nullable=False
    )
    step_order: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    step_name: Mapped[str] = mapped_column(String(120), nullable=False)
    step_type: Mapped[FlowStepType] = mapped_column(
        Enum(FlowStepType, name="flow_step_type", values_callable=lambda e: [m.value for m in e]),
        nullable=False,
    )
    status: Mapped[FlowStepStatus] = mapped_column(
        Enum(
            FlowStepStatus,
            name="flow_step_status",
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=False,
        default=FlowStepStatus.PENDING,
        server_default=text("'pending'"),
    )
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    page_url: Mapped[str | None] = mapped_column(String(2048), nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        Index("ix_user_flow_step_results_exec_order", "execution_id", "step_order", unique=True),
    )
