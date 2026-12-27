"""A Plan Note's number.

Slice 071, P9 (DB decision 83; assertions 614 and 615): `plan_notes.note_number`,
the number an `n<k>` `note_id` carries, its digits read in decimal, none for
an id of any other form. Every row takes it, a struck note's too, since the
plan's highest note number counts them.

Revision ID: 0068
Revises: 0067
Create Date: 2026-12-04

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0068"
down_revision: str | None = "0067"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade database schema."""
    op.add_column(
        "plan_notes", sa.Column("note_number", sa.BigInteger(), nullable=True)
    )
    op.execute(
        "UPDATE plan_notes SET note_number = substring(note_id FROM 2)::bigint"
        " WHERE note_id ~ '^n[0-9]+$'"
    )


def downgrade() -> None:
    """Downgrade database schema: every number is lost but inside its note's
    `note_id`, as before this revision."""
    op.drop_column("plan_notes", "note_number")
