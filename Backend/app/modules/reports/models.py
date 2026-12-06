"""Report SQLAlchemy model."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import DateTime, Enum, ForeignKey, Index, Integer, LargeBinary, String, func, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, UUIDPrimaryKeyMixin
from app.modules.reports.enums import ReportFormat, ReportJobStatus, ReportType


class Report(UUIDPrimaryKeyMixin, Base):
    """Asynchronous CSV/JSON report persisted with a 7-day expiry."""

    __tablename__ = "reports"

    organization_id: Mapped[UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    project_id: Mapped[UUID] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    type: Mapped[ReportType] = mapped_column(
        Enum(ReportType, name="report_type", values_callable=lambda e: [m.value for m in e]),
        nullable=False,
    )
    format: Mapped[ReportFormat] = mapped_column(
        Enum(ReportFormat, name="report_format", values_callable=lambda e: [m.value for m in e]),
        nullable=False,
    )
    range_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    range_end: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[ReportJobStatus] = mapped_column(
        Enum(ReportJobStatus, name="job_status", values_callable=lambda e: [m.value for m in e]),
        nullable=False,
        default=ReportJobStatus.QUEUED,
        server_default=text("'queued'"),
    )
    content: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    content_type: Mapped[str | None] = mapped_column(String(50), nullable=True)
    size_bytes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    requested_by_user_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        Index("ix_reports_project_created", "project_id", text("created_at DESC")),
        Index("ix_reports_expires_at", "expires_at"),
    )
