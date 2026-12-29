"""What the app follows.

`followed_apps` is the table that pilot-platform has in every app that follows
another one (`pilot_platform.events.following`): an app that is followed, and the
last of its events that was handled. It begins with no row, so that this app
begins to follow Core with all the Users that there are.

Revision ID: 0078
Revises: 0077
Create Date: 2026-12-29

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0078"
down_revision: str | None = "0077"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade database schema."""
    op.create_table(
        "followed_apps",
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("last_event", sa.BigInteger(), nullable=False),
        sa.PrimaryKeyConstraint("name"),
    )


def downgrade() -> None:
    """Downgrade database schema."""
    op.drop_table("followed_apps")
