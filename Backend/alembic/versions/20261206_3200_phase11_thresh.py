"""Phase 11.8 per-project regression thresholds column on projects.

Revision ID: 20261206_3200_phase11_thresh
Revises: 20261206_3100_phase11_maint
Create Date: 20261207 09:20:00.000000+00:00
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "20261206_3200_phase11_thresh"
down_revision = "20261206_3100_phase11_maint"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "projects",
        sa.Column("regression_thresholds", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("projects", "regression_thresholds")
