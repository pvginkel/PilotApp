"""A Store Update's act, and `reset_at` renamed `acted_at`.

Slice 074, P3 (DB decision 89; assertions 646 and 647): Store Update Act, an
enum (`design/database/physical-appendix.md`, Enum or table), and
`store_updates.act_code`. Every update made until now was a reset, the only act
there was. `reset_at` is the act's return, whichever the act.

Revision ID: 0072
Revises: 0071
Create Date: 2026-12-09

"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0072"
down_revision: str | None = "0071"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

STORE_UPDATE_ACT = ("reset", "create", "restart")


def upgrade() -> None:
    """Upgrade database schema."""
    postgresql.ENUM(*STORE_UPDATE_ACT, name="store_update_act").create(op.get_bind())
    op.add_column(
        "store_updates",
        sa.Column(
            "act_code",
            postgresql.ENUM(name="store_update_act", create_type=False),
            nullable=True,
        ),
    )
    op.execute("UPDATE store_updates SET act_code = 'reset'")
    op.alter_column("store_updates", "act_code", nullable=False)
    op.alter_column("store_updates", "reset_at", new_column_name="acted_at")


def downgrade() -> None:
    """Downgrade database schema: an update of another act than a reset reads
    as a reset, its return its `reset_at`."""
    op.alter_column("store_updates", "acted_at", new_column_name="reset_at")
    op.drop_column("store_updates", "act_code")
    postgresql.ENUM(name="store_update_act").drop(op.get_bind())
