"""Session Kind `conversation` on the timeline.

A Conversation is drawn on its Project's timeline from the record, as no Item,
its place and its title derived at each read (DB decision 87, assertion 641).

Revision ID: 0063
Revises: 0062
Create Date: 2026-12-04

"""

from collections.abc import Sequence

from alembic import op

revision: str = "0063"
down_revision: str | None = "0062"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade database schema."""
    op.execute(
        "UPDATE session_kinds SET on_timeline = true WHERE code = 'conversation'"
    )


def downgrade() -> None:
    """Downgrade database schema."""
    op.execute(
        "UPDATE session_kinds SET on_timeline = false WHERE code = 'conversation'"
    )
