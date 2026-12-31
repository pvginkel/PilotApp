"""The store is named by the Store Update that made it.

`store_updates.environment_id` is the store an update made, reset or restarted.
Each Environment of use `store` is tied to the latest update of act `create`
made before it was, and the use has the pool's alone from then on: a store is
Pilot's own, with its `server_created_at` and no use. An earlier `reset` or
`restart` names none, since nothing says which store it acted on.

Revision ID: 0080
Revises: 0079
Create Date: 2026-12-31

"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0080"
down_revision: str | None = "0079"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade database schema."""
    op.add_column(
        "store_updates",
        sa.Column(
            "environment_id",
            sa.Text(),
            sa.ForeignKey("environments.id"),
            nullable=True,
        ),
    )
    # A `create` whose store was lost before it came up made another, so two
    # stores may have one update: it names the later.
    op.execute(
        "UPDATE store_updates SET environment_id = made.environment_id"
        " FROM ("
        "  SELECT DISTINCT ON (creating.id)"
        "   creating.id AS update_id, environments.id AS environment_id"
        "  FROM environments"
        "  JOIN LATERAL ("
        "   SELECT id FROM store_updates"
        "   WHERE act_code = 'create'"
        "    AND made_at <= environments.server_created_at"
        "   ORDER BY made_at DESC, id DESC LIMIT 1"
        "  ) AS creating ON true"
        "  WHERE environments.use_code = 'store'"
        "  ORDER BY creating.id, environments.server_created_at DESC"
        " ) AS made"
        " WHERE store_updates.id = made.update_id"
    )
    op.drop_index("ix_environments_store", table_name="environments")
    _drop_what_reads_the_use()
    op.execute("UPDATE environments SET use_code = NULL WHERE use_code = 'store'")
    _use_of("pool")
    op.create_check_constraint(
        "ck_environments_repo",
        "environments",
        "(server_created_at IS NULL OR repo IS NOT NULL)"
        " AND (use_code IS NULL OR server_created_at IS NOT NULL)",
    )
    _make_what_reads_the_pools()


def downgrade() -> None:
    """Downgrade database schema: whatever is Pilot's own and not the pool's
    is a store."""
    _drop_what_reads_the_use()
    _use_of("pool", "store")
    op.execute(
        "UPDATE environments SET use_code = 'store'"
        " WHERE server_created_at IS NOT NULL AND use_code IS NULL"
    )
    op.create_check_constraint(
        "ck_environments_repo",
        "environments",
        "(use_code IS NULL) = (server_created_at IS NULL)"
        " AND (use_code IS NULL OR repo IS NOT NULL)",
    )
    _make_what_reads_the_pools()
    op.create_index(
        "ix_environments_store",
        "environments",
        ["use_code"],
        unique=True,
        postgresql_where=sa.text(
            "use_code = 'store' AND last_state IS DISTINCT FROM 'gone'"
        ),
    )
    op.drop_column("store_updates", "environment_id")


def _use_of(*values: str) -> None:
    """The type of `use_code` made anew with `values` alone: PostgreSQL takes
    no value off an enum. Nothing may read the column meanwhile."""
    op.execute("ALTER TYPE environment_use RENAME TO environment_use_before")
    postgresql.ENUM(*values, name="environment_use").create(op.get_bind())
    op.execute(
        "ALTER TABLE environments ALTER COLUMN use_code"
        " TYPE environment_use USING use_code::text::environment_use"
    )
    op.execute("DROP TYPE environment_use_before")


def _drop_what_reads_the_use() -> None:
    op.drop_index("ix_environments_repo", table_name="environments")
    op.drop_constraint("ck_environments_delete_due_at", "environments", type_="check")
    op.drop_constraint("ck_environments_repo", "environments", type_="check")


def _make_what_reads_the_pools() -> None:
    op.create_check_constraint(
        "ck_environments_delete_due_at",
        "environments",
        "delete_due_at IS NULL OR use_code IS NOT DISTINCT FROM 'pool'",
    )
    op.create_index(
        "ix_environments_repo",
        "environments",
        ["repo"],
        postgresql_where=sa.text("use_code = 'pool'"),
    )
