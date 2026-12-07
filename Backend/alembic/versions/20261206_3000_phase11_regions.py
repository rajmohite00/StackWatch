"""Phase 11.6 multi-region check workers and per-region check results.

Revision ID: 20261206_3000_phase11_regions
Revises: 20261206_2900_phase11_err_events
Create Date: 20261206 30:00:00.000000+00:00
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "20261206_3000_phase11_regions"
down_revision = "20261206_2900_phase11_err_events"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "monitors",
        sa.Column(
            "regions",
            postgresql.ARRAY(sa.String(length=32)).with_variant(sa.String(), "sqlite"),
            server_default=sa.text("'{us-east}'"),
            nullable=False,
        ),
    )
    op.add_column(
        "check_results",
        sa.Column(
            "region",
            sa.String(length=32),
            server_default=sa.text("'us-east'"),
            nullable=False,
        ),
    )
    op.create_index(
        "ix_check_results_monitor_region_time",
        "check_results",
        ["monitor_id", "region", sa.literal_column("checked_at DESC")],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_check_results_monitor_region_time", table_name="check_results")
    op.drop_column("check_results", "region")
    op.drop_column("monitors", "regions")
