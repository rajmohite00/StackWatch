"""DeploymentComparison SQLAlchemy model."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import DateTime, Enum, ForeignKey, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, UUIDPrimaryKeyMixin
from app.modules.comparisons.enums import ComparisonPhase, ComparisonVerdict


class DeploymentComparison(UUIDPrimaryKeyMixin, Base):
    """Before/after check statistics and regression verdict for a deployment and monitor."""

    __tablename__ = "deployment_comparisons"

    organization_id: Mapped[UUID] = mapped_column(nullable=False)
    deployment_id: Mapped[UUID] = mapped_column(
        ForeignKey("deployments.id", ondelete="CASCADE"), nullable=False
    )
    monitor_id: Mapped[UUID] = mapped_column(
        ForeignKey("monitors.id", ondelete="CASCADE"), nullable=False
    )
    phase: Mapped[ComparisonPhase] = mapped_column(
        Enum(
            ComparisonPhase,
            name="comparison_phase",
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=False,
    )
    before_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    before_end: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    after_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    after_end: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    before_stats: Mapped[dict[str, Any]] = mapped_column(
        JSONB().with_variant(String, "sqlite"),
        nullable=False,
        default=dict,
    )
    after_stats: Mapped[dict[str, Any]] = mapped_column(
        JSONB().with_variant(String, "sqlite"),
        nullable=False,
        default=dict,
    )
    verdict: Mapped[ComparisonVerdict] = mapped_column(
        Enum(
            ComparisonVerdict,
            name="comparison_verdict",
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=False,
    )
    reasons: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB().with_variant(String, "sqlite"),
        nullable=False,
        default=list,
    )
    evaluated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    __table_args__ = (
        UniqueConstraint(
            "deployment_id",
            "monitor_id",
            "phase",
            name="uq_comparisons_deploy_monitor_phase",
        ),
    )
