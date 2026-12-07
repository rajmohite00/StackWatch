"""Phase 11.11 organization billing plan tier and subscription metadata columns.

Revision ID: 20261206_3400_phase11_billing
Revises: 20261206_3300_phase11_pdf
Create Date: 20261207 09:40:00.000000+00:00
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "20261206_3400_phase11_billing"
down_revision = "20261206_3300_phase11_pdf"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'plan_tier') THEN
                CREATE TYPE plan_tier AS ENUM ('free', 'pro', 'team');
            END IF;
        END $$;
        """
    )
    plan_tier = postgresql.ENUM("free", "pro", "team", name="plan_tier", create_type=False)
    op.add_column(
        "organizations",
        sa.Column("plan_tier", plan_tier, server_default=sa.text("'free'"), nullable=False),
    )
    op.add_column(
        "organizations",
        sa.Column(
            "billing_status",
            sa.String(length=24),
            server_default=sa.text("'active'"),
            nullable=False,
        ),
    )
    op.add_column("organizations", sa.Column("billing_email", sa.String(length=254), nullable=True))
    op.add_column(
        "organizations", sa.Column("stripe_customer_id", sa.String(length=120), nullable=True)
    )
    op.add_column(
        "organizations", sa.Column("stripe_subscription_id", sa.String(length=120), nullable=True)
    )
    op.add_column(
        "organizations",
        sa.Column("current_period_end", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index(
        "ix_organizations_stripe_customer_id",
        "organizations",
        ["stripe_customer_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_organizations_stripe_customer_id", table_name="organizations")
    op.drop_column("organizations", "current_period_end")
    op.drop_column("organizations", "stripe_subscription_id")
    op.drop_column("organizations", "stripe_customer_id")
    op.drop_column("organizations", "billing_email")
    op.drop_column("organizations", "billing_status")
    op.drop_column("organizations", "plan_tier")
    op.execute("DROP TYPE IF EXISTS plan_tier;")
