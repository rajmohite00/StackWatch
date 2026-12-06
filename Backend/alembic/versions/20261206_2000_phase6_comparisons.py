"""Phase 6 table: deployment_comparisons.

Revision ID: 20261206_2000_phase6_compare
Revises: 20261206_1900_phase5_github
Create Date: 2026-12-06 20:00:00+00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "20261206_2000_phase6_compare"
down_revision: str | None = "20261206_1900_phase5_github"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    comparison_phase = postgresql.ENUM(
        "early",
        "final",
        name="comparison_phase",
        create_type=False,
    )
    comparison_verdict = postgresql.ENUM(
        "improved",
        "unchanged",
        "regressed",
        "insufficient_data",
        name="comparison_verdict",
        create_type=False,
    )
    comparison_phase.create(op.get_bind(), checkfirst=True)
    comparison_verdict.create(op.get_bind(), checkfirst=True)

    op.create_table(
        "deployment_comparisons",
        sa.Column(
            "id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False
        ),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("deployment_id", sa.Uuid(), nullable=False),
        sa.Column("monitor_id", sa.Uuid(), nullable=False),
        sa.Column("phase", comparison_phase, nullable=False),
        sa.Column("before_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("before_end", sa.DateTime(timezone=True), nullable=False),
        sa.Column("after_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("after_end", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "before_stats",
            postgresql.JSONB(),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "after_stats",
            postgresql.JSONB(),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("verdict", comparison_verdict, nullable=False),
        sa.Column(
            "reasons",
            postgresql.JSONB(),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column("evaluated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["deployment_id"], ["deployments.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["monitor_id"], ["monitors.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "deployment_id",
            "monitor_id",
            "phase",
            name="uq_comparisons_deploy_monitor_phase",
        ),
    )


def downgrade() -> None:
    op.drop_table("deployment_comparisons")
    postgresql.ENUM(name="comparison_verdict").drop(op.get_bind(), checkfirst=True)
    postgresql.ENUM(name="comparison_phase").drop(op.get_bind(), checkfirst=True)
