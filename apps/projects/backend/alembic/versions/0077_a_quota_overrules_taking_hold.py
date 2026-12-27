"""A Quota Overrule's taking hold.

Slice 103, P3 (DB decision 101; assertions 179, 267, 711 and 712):
`quota_overrules.took_hold_at`, when the overrule began to lift the week's halt.
Each one there already was made while the halt held, so it held from its
`made_at`. One made ahead of its halt has none while it waits, nor ever where it
ended unused, so two may be open: the one that holds and the one that waits, at
most one of each.

Revision ID: 0077
Revises: 0076
Create Date: 2026-12-23

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0077"
down_revision: str | None = "0076"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade database schema."""
    op.add_column(
        "quota_overrules", sa.Column("took_hold_at", sa.DateTime(timezone=True))
    )
    op.execute("UPDATE quota_overrules SET took_hold_at = made_at")
    op.drop_index("uq_quota_overrules_holding", table_name="quota_overrules")
    op.create_index(
        "uq_quota_overrules_holding",
        "quota_overrules",
        [sa.text("(ended_at IS NULL)")],
        unique=True,
        postgresql_where=sa.text("ended_at IS NULL AND took_hold_at IS NOT NULL"),
    )
    op.create_index(
        "uq_quota_overrules_waiting",
        "quota_overrules",
        [sa.text("(ended_at IS NULL)")],
        unique=True,
        postgresql_where=sa.text("ended_at IS NULL AND took_hold_at IS NULL"),
    )


def downgrade() -> None:
    """Downgrade database schema: the overrules that never took hold are lost,
    the one that waits among them, which would otherwise be read as one that
    lifts the week's halt."""
    op.execute("DELETE FROM quota_overrules WHERE took_hold_at IS NULL")
    op.drop_index("uq_quota_overrules_waiting", table_name="quota_overrules")
    op.drop_index("uq_quota_overrules_holding", table_name="quota_overrules")
    op.create_index(
        "uq_quota_overrules_holding",
        "quota_overrules",
        [sa.text("(ended_at IS NULL)")],
        unique=True,
        postgresql_where=sa.text("ended_at IS NULL"),
    )
    op.drop_column("quota_overrules", "took_hold_at")
