"""Agents' schema, and its events.

What Agents' side of the app has stands in a schema of its own, `agents`, apart
from the app's other tables, which are in `public`. Its first table is
`app_events`, which pilot-platform has in every app that others follow
(`pilot_platform.events.saved`).

Revision ID: 0081
Revises: 0080
Create Date: 2026-12-31

"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0081"
down_revision: str | None = "0080"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade database schema."""
    op.execute("CREATE SCHEMA agents")
    op.create_table(
        "app_events",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("data", postgresql.JSONB(), nullable=False),
        sa.Column(
            "saved_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("clock_timestamp()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
        schema="agents",
    )


def downgrade() -> None:
    """Downgrade database schema."""
    op.drop_table("app_events", schema="agents")
    op.execute("DROP SCHEMA agents")
