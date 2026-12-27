"""An Environment's latest start for a person.

Slice 078, P3 (DB decision 95; assertions 649 and 683):
`environments.started_for_person_at`, when the server last started the
environment for a person, which the idle stop and the room made read beside
KubeCoder's last use. No start for a person was made before it: every row has
none.

Revision ID: 0073
Revises: 0072
Create Date: 2026-12-11

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0073"
down_revision: str | None = "0072"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade database schema."""
    op.add_column(
        "environments",
        sa.Column("started_for_person_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    """Downgrade database schema: the idle stop and the room made read
    KubeCoder's last use alone again."""
    op.drop_column("environments", "started_for_person_at")
