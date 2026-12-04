"""Where each value of a series' order starts, indexed.

`ix_sessions_created_at`, `ix_turns_started_at`, `ix_work_units_started_at`
and `ix_transcripts_first_call_at`, plain B-trees: a series finds the
Sessions, the Turns, the Work Units and the conversations before its range
by where each starts, the latest first.

Revision ID: 0065
Revises: 0064
Create Date: 2026-12-04

"""

from collections.abc import Sequence

from alembic import op

revision: str = "0065"
down_revision: str | None = "0064"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

STARTS = (
    ("ix_sessions_created_at", "sessions", "created_at"),
    ("ix_turns_started_at", "turns", "started_at"),
    ("ix_work_units_started_at", "work_units", "started_at"),
    ("ix_transcripts_first_call_at", "transcripts", "first_call_at"),
)


def upgrade() -> None:
    """Upgrade database schema."""
    for name, table, column in STARTS:
        op.create_index(name, table, [column])


def downgrade() -> None:
    """Downgrade database schema."""
    for name, table, _ in STARTS:
        op.drop_index(name, table_name=table)
