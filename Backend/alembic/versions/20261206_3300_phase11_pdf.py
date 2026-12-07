"""Phase 11.9 server-side PDF report format enum value.

Revision ID: 20261206_3300_phase11_pdf
Revises: 20261206_3200_phase11_thresh
Create Date: 20261207 09:30:00.000000+00:00
"""

from __future__ import annotations

from alembic import op

revision = "20261206_3300_phase11_pdf"
down_revision = "20261206_3200_phase11_thresh"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TYPE report_format ADD VALUE IF NOT EXISTS 'pdf';")


def downgrade() -> None:
    op.execute("DELETE FROM reports WHERE format::text = 'pdf';")
    op.execute("CREATE TYPE report_format_old AS ENUM ('csv', 'json');")
    op.execute(
        "ALTER TABLE reports ALTER COLUMN format TYPE report_format_old "
        "USING format::text::report_format_old;"
    )
    op.execute("DROP TYPE report_format;")
    op.execute("ALTER TYPE report_format_old RENAME TO report_format;")
