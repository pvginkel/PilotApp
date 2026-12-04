"""A job closed at its retry.

Slice 071, P8 (DB decisions 83 and 90; assertions 278 and 318): a Retry
closes the job it replaces, done `cancelled` at the retry. Every retried job
whose Item is open is closed so, at its retry's Item's `created_at`, by no
one, the record holding no placer of a past Retry, and unfolded.

Revision ID: 0064
Revises: 0063
Create Date: 2026-12-04

"""

from collections.abc import Sequence

from alembic import op

revision: str = "0064"
down_revision: str | None = "0063"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade database schema."""
    op.execute(
        "UPDATE items SET done_at = retry.created_at,"
        " done_cause_code = 'cancelled', done_by_user_id = NULL, folded = false"
        " FROM work, items AS retry"
        " WHERE work.id = items.id AND retry.id = work.retried_by_id"
        " AND items.done_at IS NULL"
    )


def downgrade() -> None:
    """Downgrade database schema: nothing; the jobs closed at their retry
    stay done `cancelled`, which the revision before reads as a job done."""
