"""A Plan Task's number.

Slice 081, P2 (DB decision 98; assertions 692 and 693): `plan_tasks.task_number`,
the number a `t<k>` `task_id` carries, its digits read in decimal, none for an
id of any other form. Every row takes it, a removed task's too, since the
plan's highest task number counts them. An id whose number no `bigint` holds,
which a save before this revision could write, is left without one.

Revision ID: 0075
Revises: 0074
Create Date: 2026-12-12

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0075"
down_revision: str | None = "0074"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade database schema."""
    op.add_column(
        "plan_tasks", sa.Column("task_number", sa.BigInteger(), nullable=True)
    )
    # PostgreSQL sets no order on an AND's terms: the CASE reads the digits of
    # a `t<k>` id alone.
    op.execute(
        "UPDATE plan_tasks SET task_number = substring(task_id FROM 2)::bigint"
        " WHERE CASE WHEN task_id ~ '^t[0-9]+$'"
        " THEN substring(task_id FROM 2)::numeric <= 9223372036854775807 END"
    )


def downgrade() -> None:
    """Downgrade database schema: every number is lost but inside its task's
    `task_id`, as before this revision."""
    op.drop_column("plan_tasks", "task_number")
