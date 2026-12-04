"""A Research Assignment's `named_at`.

Slice 071, P10 (DB decision 90; assertion 292): `research_assignments.named_at`,
when the call that wrote the row named its Block. Every row written before it
is `add_item`'s, so each takes its Work's Item's `created_at`, which keeps
every Block's standing naming as it stood.

Revision ID: 0069
Revises: 0068
Create Date: 2026-12-04

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0069"
down_revision: str | None = "0068"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade database schema."""
    op.add_column(
        "research_assignments",
        sa.Column("named_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.execute(
        "UPDATE research_assignments SET named_at = items.created_at"
        " FROM items WHERE items.id = research_assignments.work_id"
    )
    op.alter_column("research_assignments", "named_at", nullable=False)


def downgrade() -> None:
    """Downgrade database schema: the standing naming is read by its Work's
    `seq` again, as before this revision."""
    op.drop_column("research_assignments", "named_at")
