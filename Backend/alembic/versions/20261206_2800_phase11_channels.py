"""Phase 11.4 Slack and generic webhook notification channel types.

Revision ID: 20261206_2800_phase11_channels
Revises: 20261206_2700_phase11_status
Create Date: 20261206 28:00:00.000000+00:00
"""

from __future__ import annotations

from alembic import op

revision = "20261206_2800_phase11_channels"
down_revision = "20261206_2700_phase11_status"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TYPE channel_type ADD VALUE IF NOT EXISTS 'slack';")
    op.execute("ALTER TYPE channel_type ADD VALUE IF NOT EXISTS 'webhook';")


def downgrade() -> None:
    op.execute("DELETE FROM notification_channels WHERE type::text IN ('slack', 'webhook');")
    op.execute("CREATE TYPE channel_type_old AS ENUM ('email', 'discord');")
    op.execute(
        "ALTER TABLE notification_channels "
        "ALTER COLUMN type TYPE channel_type_old USING type::text::channel_type_old;"
    )
    op.execute("DROP TYPE channel_type;")
    op.execute("ALTER TYPE channel_type_old RENAME TO channel_type;")
