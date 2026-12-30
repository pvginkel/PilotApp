"""What stands now by the apps' lists: their sources, the badges and the conditions.

A badge goes with its User, so that whoever puts the Users of another database in the
place of these can delete them.

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-30

"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CONDITION_ICON = postgresql.ENUM(
    "server-off",
    "refresh-cw",
    "octagon-pause",
    "hourglass",
    name="condition_icon",
    create_type=False,
)


def upgrade() -> None:
    """Upgrade database schema."""
    op.create_table(
        "sources",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.CheckConstraint("name ~ '^[^/]+/.'", name="ck_sources_name"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("name"),
    )
    op.create_table(
        "badges",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("source_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("entry", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(["source_id"], ["sources.id"]),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "source_id", "user_id", "entry", name="uq_badges_source_user_entry"
        ),
    )
    CONDITION_ICON.create(op.get_bind())
    op.create_table(
        "conditions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("source_id", sa.Integer(), nullable=False),
        sa.Column("key", sa.Text(), nullable=False),
        sa.Column("weight", sa.Integer(), nullable=False),
        sa.Column("icon_code", CONDITION_ICON, nullable=False),
        sa.Column("words", sa.Text(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("detail", postgresql.JSONB(), nullable=False),
        sa.Column("since", sa.DateTime(timezone=True), nullable=False),
        sa.Column("button_words", sa.Text(), nullable=True),
        sa.Column("button_does", sa.Text(), nullable=True),
        sa.Column("button_address", sa.Text(), nullable=True),
        sa.CheckConstraint(
            "num_nulls(button_words, button_does, button_address) IN (0, 3)",
            name="ck_conditions_button",
        ),
        sa.ForeignKeyConstraint(["source_id"], ["sources.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("source_id", "key", name="uq_conditions_source_key"),
    )


def downgrade() -> None:
    """Downgrade database schema."""
    op.drop_table("conditions")
    CONDITION_ICON.drop(op.get_bind())
    op.drop_table("badges")
    op.drop_table("sources")
