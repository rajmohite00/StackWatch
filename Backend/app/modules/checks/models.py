"""CheckResult (partitioned) and CheckRollupHourly SQLAlchemy models."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    Enum,
    ForeignKey,
    Identity,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import INET, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.modules.checks.enums import CheckErrorKind


class CheckResult(Base):
    """Single monitor check execution row (range-partitioned daily by checked_at)."""

    __tablename__ = "check_results"

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), primary_key=True)
    monitor_id: Mapped[UUID] = mapped_column(
        ForeignKey("monitors.id", ondelete="CASCADE"), nullable=False
    )
    organization_id: Mapped[UUID] = mapped_column(nullable=False)
    scheduled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    region: Mapped[str] = mapped_column(
        String(32), nullable=False, default="us-east", server_default=text("'us-east'")
    )
    in_maintenance: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    attempt: Mapped[int] = mapped_column(
        SmallInteger, nullable=False, default=1, server_default=text("1")
    )
    success: Mapped[bool] = mapped_column(Boolean, nullable=False)
    status_code: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    response_time_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    dns_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    connect_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    tls_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    ttfb_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    response_size_bytes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    resolved_ip: Mapped[str | None] = mapped_column(
        INET().with_variant(String(45), "sqlite"), nullable=True
    )
    error_kind: Mapped[CheckErrorKind | None] = mapped_column(
        Enum(
            CheckErrorKind, name="check_error_kind", values_callable=lambda e: [m.value for m in e]
        ),
        nullable=True,
    )
    error_message: Mapped[str | None] = mapped_column(String(500), nullable=True)
    assertion_failures: Mapped[list[dict[str, Any]] | None] = mapped_column(
        JSONB().with_variant(String, "sqlite"), nullable=True
    )
    response_snippet: Mapped[str | None] = mapped_column(Text, nullable=True)

    __table_args__ = (
        Index("ix_check_results_monitor_time", "monitor_id", text("checked_at DESC")),
        Index(
            "ix_check_results_monitor_region_time",
            "monitor_id",
            "region",
            text("checked_at DESC"),
        ),
        {"postgresql_partition_by": "RANGE (checked_at)"},
    )


class CheckRollupHourly(Base):
    """Hourly pre-aggregated monitor check metrics."""

    __tablename__ = "check_rollups_hourly"

    monitor_id: Mapped[UUID] = mapped_column(
        ForeignKey("monitors.id", ondelete="CASCADE"), primary_key=True
    )
    bucket_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), primary_key=True)
    organization_id: Mapped[UUID] = mapped_column(nullable=False)
    total_count: Mapped[int] = mapped_column(Integer, nullable=False)
    success_count: Mapped[int] = mapped_column(Integer, nullable=False)
    avg_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    p50_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    p95_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    p99_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    min_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    max_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    status_code_counts: Mapped[dict[str, int]] = mapped_column(
        JSONB().with_variant(String, "sqlite"), nullable=False, default=dict
    )
    error_kind_counts: Mapped[dict[str, int]] = mapped_column(
        JSONB().with_variant(String, "sqlite"), nullable=False, default=dict
    )


class SslCheck(Base):
    """TLS certificate inspection result for an HTTPS monitor."""

    __tablename__ = "ssl_checks"

    id: Mapped[UUID] = mapped_column(primary_key=True, server_default=text("gen_random_uuid()"))
    monitor_id: Mapped[UUID] = mapped_column(
        ForeignKey("monitors.id", ondelete="CASCADE"), nullable=False
    )
    organization_id: Mapped[UUID] = mapped_column(nullable=False)
    hostname: Mapped[str] = mapped_column(String(253), nullable=False)
    checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    is_valid: Mapped[bool] = mapped_column(Boolean, nullable=False)
    validation_error: Mapped[str | None] = mapped_column(String(300), nullable=True)
    issuer: Mapped[str | None] = mapped_column(String(300), nullable=True)
    subject: Mapped[str | None] = mapped_column(String(300), nullable=True)
    san: Mapped[list[str] | None] = mapped_column(
        JSONB().with_variant(String, "sqlite"), nullable=True
    )
    serial_number: Mapped[str | None] = mapped_column(String(100), nullable=True)
    not_before: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    not_after: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    days_remaining: Mapped[int | None] = mapped_column(Integer, nullable=True)
    last_notified_threshold: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )

    __table_args__ = (Index("ix_ssl_checks_monitor_time", "monitor_id", text("checked_at DESC")),)
