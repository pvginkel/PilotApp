"""When a User was last seen is Core's.

`users.last_seen_at` goes: Core has the Users, and with them when each last opened a
page. The rest of a row stays as it is, and its checks with it.

Revision ID: 0079
Revises: 0078
Create Date: 2026-12-29

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0079"
down_revision: str | None = "0078"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade database schema."""
    op.drop_column("users", "last_seen_at")


def downgrade() -> None:
    """Downgrade database schema, with nobody seen yet: Core has the moments."""
    op.add_column("users", sa.Column("last_seen_at", sa.DateTime(timezone=True)))
