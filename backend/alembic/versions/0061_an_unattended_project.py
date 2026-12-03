"""An unattended Project.

Transition Kind's `unattended_on`, a call's at its draft's birth, and
`unattended_off`, a person's; `projects.unattended`, their cache as
`autopilot` is the switch's (DB decision 77; assertions 170, 340).

Revision ID: 0061
Revises: 0060
Create Date: 2026-12-03

"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0061"
down_revision: str | None = "0060"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TRANSITION_KIND = (
    "opened",
    "finished",
    "reopened",
    "archived",
    "brought_back",
    "autopilot_on",
    "autopilot_off",
    "paused",
    "resumed",
    "adopted",
)


def upgrade() -> None:
    """Upgrade database schema."""
    # PostgreSQL refuses a new enum value in the transaction that added it.
    with op.get_context().autocommit_block():
        op.execute("ALTER TYPE transition_kind ADD VALUE 'unattended_on'")
        op.execute("ALTER TYPE transition_kind ADD VALUE 'unattended_off'")

    op.add_column(
        "projects",
        sa.Column(
            "unattended", sa.Boolean(), server_default=sa.false(), nullable=False
        ),
    )


def downgrade() -> None:
    """Downgrade database schema: Transition Kind rebuilt without the two
    values, which PostgreSQL drops no value of in place; a row of either
    fails the cast."""
    op.drop_column("projects", "unattended")
    op.execute("ALTER TYPE transition_kind RENAME TO transition_kind_0060")
    postgresql.ENUM(*TRANSITION_KIND, name="transition_kind").create(op.get_bind())
    op.execute(
        "ALTER TABLE project_transitions ALTER COLUMN kind_code"
        " TYPE transition_kind USING kind_code::text::transition_kind"
    )
    op.execute("DROP TYPE transition_kind_0060")
