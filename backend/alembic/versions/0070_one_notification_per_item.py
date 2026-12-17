"""One notification per item: every Item Sighting deleted and every
`alarm_seen_at` set to none.

Slice 073, P1 (decision 88, point 7, of `design/database.md` at `2684507a`): a
sighting was "shown", and is now "alerted", a push naming the item under its
own `tag`. So every item waiting at the release alerts once under its own
`tag`, and every condition holding then once under its own. No column is added
or dropped.

Revision ID: 0070
Revises: 0069
Create Date: 2026-12-05

"""

from collections.abc import Sequence

from alembic import op

revision: str = "0070"
down_revision: str | None = "0069"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade database schema."""
    op.execute("DELETE FROM item_sightings")
    op.execute("UPDATE users SET alarm_seen_at = NULL")


def downgrade() -> None:
    """Downgrade database schema: nothing, the schema being unchanged; the
    sightings and the times the upgrade cleared are not restored."""
