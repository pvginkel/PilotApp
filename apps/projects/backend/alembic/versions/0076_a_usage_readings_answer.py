"""A Usage Reading's answer.

Slice 103, P2 (DB decision 67; assertions 274 and 709): `usage_readings.answer`,
the usage endpoint's whole answer as KubeCoder passed it on, null on every row
here already. A reading may be recorded for its answer alone, with no Window
Share, so `taken_at`, when its figures were taken, may be null too: KubeCoder
had read none yet.

Revision ID: 0076
Revises: 0075
Create Date: 2026-12-23

"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0076"
down_revision: str | None = "0075"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade database schema."""
    op.add_column("usage_readings", sa.Column("answer", postgresql.JSONB()))
    op.alter_column("usage_readings", "taken_at", nullable=True)
    op.create_check_constraint(
        "ck_usage_readings_taken_at_or_answer",
        "usage_readings",
        "taken_at IS NOT NULL OR answer IS NOT NULL",
    )


def downgrade() -> None:
    """Downgrade database schema: the answers are lost, and with them the
    readings recorded for their answer alone, the latest of which would
    otherwise be read as one whose windows hold no halt."""
    op.execute(
        "DELETE FROM usage_readings r WHERE NOT EXISTS"
        " (SELECT FROM window_shares s WHERE s.reading_id = r.id)"
    )
    op.drop_constraint("ck_usage_readings_taken_at_or_answer", "usage_readings")
    op.alter_column("usage_readings", "taken_at", nullable=False)
    op.drop_column("usage_readings", "answer")
