"""An environment is closed for starts while the app that runs it works on it.

`agents.environments` has since when that is, and what the app has to say for it. None is
closed as the revision runs: an update of the store that is under way then closes it at its
act's next attempt, and until its lift the gate holds every start there as before.

Revision ID: 0085
Revises: 0084
Create Date: 2027-01-01

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0085"
down_revision: str | None = "0084"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade database schema."""
    op.add_column(
        "environments",
        sa.Column("closed_for_starts_at", sa.DateTime(timezone=True), nullable=True),
        schema="agents",
    )
    op.add_column(
        "environments",
        sa.Column("closed_for_starts_words", sa.Text(), nullable=True),
        schema="agents",
    )
    op.create_check_constraint(
        "ck_environments_closed_for_starts",
        "environments",
        "(closed_for_starts_at IS NULL) = (closed_for_starts_words IS NULL)",
        schema="agents",
    )


def downgrade() -> None:
    """Downgrade database schema."""
    op.drop_column("environments", "closed_for_starts_words", schema="agents")
    op.drop_column("environments", "closed_for_starts_at", schema="agents")
