"""Monitor SQLAlchemy model."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import (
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
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, SoftDeleteMixin, TimestampMixin, UUIDPrimaryKeyMixin
from app.modules.monitors.enums import HttpMethod, MonitorState, MonitorStatus, MonitorType


class Monitor(UUIDPrimaryKeyMixin, TimestampMixin, SoftDeleteMixin, Base):
    """Scheduled HTTP or API endpoint monitor."""

    __tablename__ = "monitors"

    organization_id: Mapped[UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    project_id: Mapped[UUID] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    type: Mapped[MonitorType] = mapped_column(
        Enum(MonitorType, name="monitor_type", values_callable=lambda e: [m.value for m in e]),
        nullable=False,
    )
    url: Mapped[str] = mapped_column(String(2048), nullable=False)
    method: Mapped[HttpMethod] = mapped_column(
        Enum(HttpMethod, name="http_method", values_callable=lambda e: [m.value for m in e]),
        nullable=False,
        default=HttpMethod.GET,
        server_default=text("'GET'"),
    )
    request_headers_encrypted: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    request_body_encrypted: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    expected_status_codes: Mapped[str] = mapped_column(
        String(100), nullable=False, default="200-399"
    )
    assertions: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB().with_variant(String, "sqlite"),
        nullable=False,
        default=list,
        server_default=text("'[]'::jsonb"),
    )
    interval_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=60)
    timeout_ms: Mapped[int] = mapped_column(
        Integer, nullable=False, default=10000, server_default=text("10000")
    )
    failure_threshold: Mapped[int] = mapped_column(
        SmallInteger, nullable=False, default=2, server_default=text("2")
    )
    recovery_threshold: Mapped[int] = mapped_column(
        SmallInteger, nullable=False, default=2, server_default=text("2")
    )
    latency_threshold_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    follow_redirects: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    ssl_check_enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    regions: Mapped[list[str]] = mapped_column(
        ARRAY(String(32)).with_variant(String, "sqlite"),
        nullable=False,
        default=lambda: ["us-east"],
        server_default=text("'{us-east}'"),
    )
    status: Mapped[MonitorStatus] = mapped_column(
        Enum(MonitorStatus, name="monitor_status", values_callable=lambda e: [m.value for m in e]),
        nullable=False,
        default=MonitorStatus.ACTIVE,
        server_default=text("'active'"),
    )
    current_state: Mapped[MonitorState] = mapped_column(
        Enum(MonitorState, name="monitor_state", values_callable=lambda e: [m.value for m in e]),
        nullable=False,
        default=MonitorState.UNKNOWN,
        server_default=text("'unknown'"),
    )
    consecutive_failures: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    consecutive_successes: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    last_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    next_check_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    next_ssl_check_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    __table_args__ = (
        CheckConstraint(
            "interval_seconds IN (60, 300, 900, 1800, 3600)", name="ck_monitors_interval"
        ),
        CheckConstraint("timeout_ms BETWEEN 1000 AND 30000", name="ck_monitors_timeout"),
        CheckConstraint("failure_threshold BETWEEN 1 AND 5", name="ck_monitors_failure_threshold"),
        CheckConstraint(
            "recovery_threshold BETWEEN 1 AND 5", name="ck_monitors_recovery_threshold"
        ),
        Index(
            "ix_monitors_due",
            "next_check_at",
            postgresql_where=text("status = 'active' AND deleted_at IS NULL"),
        ),
        Index("ix_monitors_project", "project_id"),
        Index("ix_monitors_org", "organization_id"),
        Index(
            "ix_monitors_ssl_due",
            "next_ssl_check_at",
            postgresql_where=text("ssl_check_enabled AND deleted_at IS NULL"),
        ),
    )
