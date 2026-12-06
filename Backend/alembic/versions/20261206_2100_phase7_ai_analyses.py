"""Phase 7 tables: ai_analyses and ai_feedback.

Revision ID: 20261206_2100_phase7_ai
Revises: 20261206_2000_phase6_compare
Create Date: 2026-12-06 21:00:00+00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "20261206_2100_phase7_ai"
down_revision: str | None = "20261206_2000_phase6_compare"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    job_status = postgresql.ENUM(
        "queued",
        "running",
        "completed",
        "failed",
        name="job_status",
        create_type=False,
    )
    analysis_trigger = postgresql.ENUM(
        "auto",
        "manual",
        name="analysis_trigger",
        create_type=False,
    )
    feedback_rating = postgresql.ENUM(
        "helpful",
        "not_helpful",
        name="feedback_rating",
        create_type=False,
    )

    bind = op.get_bind()
    job_status.create(bind, checkfirst=True)
    analysis_trigger.create(bind, checkfirst=True)
    feedback_rating.create(bind, checkfirst=True)

    op.create_table(
        "ai_analyses",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("incident_id", sa.Uuid(), nullable=False),
        sa.Column("status", job_status, nullable=False),
        sa.Column("trigger", analysis_trigger, nullable=False),
        sa.Column("requested_by_user_id", sa.Uuid(), nullable=True),
        sa.Column(
            "used_source_code",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column("provider", sa.String(length=40), nullable=True),
        sa.Column("model", sa.String(length=100), nullable=True),
        sa.Column("prompt_version", sa.String(length=20), nullable=False),
        sa.Column("evidence", postgresql.JSONB(), nullable=True),
        sa.Column("result", postgresql.JSONB(), nullable=True),
        sa.Column(
            "validation_warnings",
            postgresql.JSONB(),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column("error_code", sa.String(length=60), nullable=True),
        sa.Column("input_tokens", sa.Integer(), nullable=True),
        sa.Column("output_tokens", sa.Integer(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["incident_id"], ["incidents.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["requested_by_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_ai_analyses_incident",
        "ai_analyses",
        ["incident_id", sa.text("created_at DESC")],
    )
    op.create_index(
        "ix_ai_analyses_org_created",
        "ai_analyses",
        ["organization_id", "created_at"],
    )

    op.create_table(
        "ai_feedback",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("analysis_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("rating", feedback_rating, nullable=False),
        sa.Column("comment", sa.String(length=1000), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["analysis_id"], ["ai_analyses.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("analysis_id", "user_id", name="uq_ai_feedback_analysis_user"),
    )


def downgrade() -> None:
    op.drop_table("ai_feedback")
    op.drop_index("ix_ai_analyses_org_created", table_name="ai_analyses")
    op.drop_index("ix_ai_analyses_incident", table_name="ai_analyses")
    op.drop_table("ai_analyses")
    bind = op.get_bind()
    postgresql.ENUM(name="feedback_rating").drop(bind, checkfirst=True)
    postgresql.ENUM(name="analysis_trigger").drop(bind, checkfirst=True)
    postgresql.ENUM(name="job_status").drop(bind, checkfirst=True)
