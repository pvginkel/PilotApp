"""An environment has a row on each side.

`agents.environments` is the truth of an environment: what KubeCoder reported of it,
and what Pilot does with it by itself. `public.environments` is the copy that the
rest of the app keeps of it, its name, its repository and its state, with the number
of the newest of Agents' events that it reflects, `as_of`; and `halt_requested_at`,
which is no copy.

Each row that a report of the controller's has reached is split over the two. The
copy is as Agents' row is, whatever events there are, so its number is 0, below that
of any. One that no report has reached is named by a transcript or a conversation
alone: Agents has none of it, and its copy has no number.

`pooled` is what was left of the use, whose type goes.

Revision ID: 0082
Revises: 0081
Create Date: 2026-12-31

"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0082"
down_revision: str | None = "0081"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_MOMENTS = (
    "server_created_at",
    "server_started_at",
    "started_pod_at",
    "stop_due_at",
    "delete_due_at",
    "started_for_person_at",
)
"""What Pilot does with an environment by itself, all of it Agents'."""

_SPLIT = ", ".join(
    ("id", "name", "repo", "last_state", "last_seen_at", "exempt", *_MOMENTS)
)

_KNOWN = "last_seen_at IS NOT NULL OR server_created_at IS NOT NULL"
"""One that a report has reached, the answer of Pilot's own create among them."""


def upgrade() -> None:
    """Upgrade database schema."""
    op.create_table(
        "environments",
        sa.Column("id", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("repo", sa.Text(), nullable=True),
        sa.Column("last_state", sa.Text(), nullable=True),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("exempt", sa.Boolean(), nullable=False),
        sa.Column("pooled", sa.Boolean(), nullable=False),
        *(sa.Column(at, sa.DateTime(timezone=True), nullable=True) for at in _MOMENTS),
        sa.PrimaryKeyConstraint("id"),
        sa.CheckConstraint(
            "(server_created_at IS NULL OR repo IS NOT NULL)"
            " AND (NOT pooled OR server_created_at IS NOT NULL)",
            name="ck_environments_repo",
        ),
        sa.CheckConstraint(
            "delete_due_at IS NULL OR pooled", name="ck_environments_delete_due_at"
        ),
        schema="agents",
    )
    op.execute(
        f"INSERT INTO agents.environments ({_SPLIT}, pooled)"
        f" SELECT {_SPLIT}, use_code IS NOT NULL FROM environments"
        f" WHERE {_KNOWN}"
    )
    _index_the_deadlines(schema="agents")
    op.create_index(
        "ix_environments_repo",
        "environments",
        ["repo"],
        schema="agents",
        postgresql_where=sa.text("pooled"),
    )

    op.add_column("environments", sa.Column("as_of", sa.BigInteger(), nullable=True))
    op.execute(f"UPDATE environments SET as_of = 0 WHERE {_KNOWN}")
    op.drop_index("ix_environments_repo", table_name="environments")
    op.drop_index("ix_environments_stop_due_at", table_name="environments")
    op.drop_index("ix_environments_delete_due_at", table_name="environments")
    op.drop_constraint("ck_environments_delete_due_at", "environments", type_="check")
    op.drop_constraint("ck_environments_repo", "environments", type_="check")
    for column in ("use_code", "last_seen_at", "exempt", *_MOMENTS):
        op.drop_column("environments", column)
    op.execute("DROP TYPE environment_use")


def downgrade() -> None:
    """Downgrade database schema: an environment that Pilot never touched has no row."""
    use = postgresql.ENUM("pool", name="environment_use")
    use.create(op.get_bind())
    op.add_column(
        "environments",
        sa.Column(
            "use_code",
            postgresql.ENUM(name="environment_use", create_type=False),
            nullable=True,
        ),
    )
    op.add_column(
        "environments",
        sa.Column(
            "exempt", sa.Boolean(), nullable=False, server_default=sa.text("false")
        ),
    )
    op.alter_column("environments", "exempt", server_default=None)
    for at in ("last_seen_at", *_MOMENTS):
        op.add_column(
            "environments", sa.Column(at, sa.DateTime(timezone=True), nullable=True)
        )
    taken_back = ", ".join(
        f"{column} = agents_row.{column}"
        for column in _SPLIT.split(", ")
        if column != "id"
    )
    op.execute(
        f"UPDATE environments SET {taken_back},"
        " use_code = CASE WHEN agents_row.pooled THEN 'pool'::environment_use END"
        " FROM agents.environments AS agents_row"
        " WHERE agents_row.id = environments.id"
    )
    op.create_check_constraint(
        "ck_environments_repo",
        "environments",
        "(server_created_at IS NULL OR repo IS NOT NULL)"
        " AND (use_code IS NULL OR server_created_at IS NOT NULL)",
    )
    op.create_check_constraint(
        "ck_environments_delete_due_at",
        "environments",
        "delete_due_at IS NULL OR use_code IS NOT DISTINCT FROM 'pool'",
    )
    _index_the_deadlines()
    op.create_index(
        "ix_environments_repo",
        "environments",
        ["repo"],
        postgresql_where=sa.text("use_code = 'pool'"),
    )
    op.drop_column("environments", "as_of")
    op.drop_table("environments", schema="agents")


def _index_the_deadlines(schema: str | None = None) -> None:
    for due in ("stop_due_at", "delete_due_at"):
        op.create_index(
            f"ix_environments_{due}",
            "environments",
            [due],
            schema=schema,
            postgresql_where=sa.text(f"{due} IS NOT NULL"),
        )
