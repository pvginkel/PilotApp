"""An Environment's use, the pool or the store.

Slice 074, P1 (DB decision 89; assertions 643 and 644): Environment Use, an
enum (`design/database/physical-appendix.md`, Enum or table), and
`environments.use_code`. Every Environment the server created is the pool's,
the only use it has created until now; any other has none, the hand-made
store's included. The use is set with the server's create and the repository,
all three or none (DB 644); only the pool's is ever deleted (DB 242); the
take's index covers the pool's; and at most one store is not gone (DB 645).

Revision ID: 0071
Revises: 0070
Create Date: 2026-12-09

"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0071"
down_revision: str | None = "0070"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ENVIRONMENT_USE = ("pool", "store")


def upgrade() -> None:
    """Upgrade database schema."""
    postgresql.ENUM(*ENVIRONMENT_USE, name="environment_use").create(op.get_bind())
    op.add_column(
        "environments",
        sa.Column(
            "use_code",
            postgresql.ENUM(name="environment_use", create_type=False),
            nullable=True,
        ),
    )
    op.execute(
        "UPDATE environments SET use_code = 'pool' WHERE server_created_at IS NOT NULL"
    )
    op.drop_constraint("ck_environments_repo", "environments", type_="check")
    op.create_check_constraint(
        "ck_environments_repo",
        "environments",
        "(use_code IS NULL) = (server_created_at IS NULL)"
        " AND (use_code IS NULL) = (repo IS NULL)",
    )
    op.drop_constraint("ck_environments_delete_due_at", "environments", type_="check")
    op.create_check_constraint(
        "ck_environments_delete_due_at",
        "environments",
        "delete_due_at IS NULL OR use_code IS NOT DISTINCT FROM 'pool'",
    )
    op.drop_index("ix_environments_repo", table_name="environments")
    op.create_index(
        "ix_environments_repo",
        "environments",
        ["repo"],
        postgresql_where=sa.text("use_code = 'pool'"),
    )
    op.create_index(
        "ix_environments_store",
        "environments",
        ["use_code"],
        unique=True,
        postgresql_where=sa.text(
            "use_code = 'store' AND last_state IS DISTINCT FROM 'gone'"
        ),
    )


def downgrade() -> None:
    """Downgrade database schema: a store of Pilot's own reads as an
    Environment the server created, with no use to tell it from the pool's."""
    op.drop_index("ix_environments_store", table_name="environments")
    op.drop_index("ix_environments_repo", table_name="environments")
    op.create_index(
        "ix_environments_repo",
        "environments",
        ["repo"],
        postgresql_where=sa.text("server_created_at IS NOT NULL"),
    )
    op.drop_constraint("ck_environments_delete_due_at", "environments", type_="check")
    op.create_check_constraint(
        "ck_environments_delete_due_at",
        "environments",
        "delete_due_at IS NULL OR server_created_at IS NOT NULL",
    )
    op.drop_constraint("ck_environments_repo", "environments", type_="check")
    op.create_check_constraint(
        "ck_environments_repo",
        "environments",
        "(server_created_at IS NULL) = (repo IS NULL)",
    )
    op.drop_column("environments", "use_code")
    postgresql.ENUM(name="environment_use").drop(op.get_bind())
