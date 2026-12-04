"""Create's refusal sent to an unattended draft's definition chat.

Turn Cause's `create_refusal`: the server's Turn carrying Create project's
refusal back to the chat whose turn's end it ran at (DB 342; F151.2).

Revision ID: 0062
Revises: 0061
Create Date: 2026-12-04

"""

from collections.abc import Sequence

from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0062"
down_revision: str | None = "0061"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TURN_CAUSE = (
    "brief",
    "person",
    "continuation",
    "clarification",
    "resume",
    "nudge",
    "follow_up",
    "carry_on",
    "wait_run",
)

CAUSE_CHECK = "(cause_code = 'person') = (author_user_id IS NOT NULL)"


def upgrade() -> None:
    """Upgrade database schema."""
    # PostgreSQL refuses a new enum value in the transaction that added it.
    with op.get_context().autocommit_block():
        op.execute("ALTER TYPE turn_cause ADD VALUE 'create_refusal'")


def downgrade() -> None:
    """Downgrade database schema: Turn Cause rebuilt without the value, which
    PostgreSQL drops no value of in place; a row of it fails the cast. The
    check comparing the cause to `person` names the type, and is made again
    on the new one."""
    op.drop_constraint("ck_turns_cause", "turns", type_="check")
    op.execute("ALTER TYPE turn_cause RENAME TO turn_cause_0061")
    postgresql.ENUM(*TURN_CAUSE, name="turn_cause").create(op.get_bind())
    op.execute(
        "ALTER TABLE turns ALTER COLUMN cause_code"
        " TYPE turn_cause USING cause_code::text::turn_cause"
    )
    op.execute("DROP TYPE turn_cause_0061")
    op.create_check_constraint("ck_turns_cause", "turns", CAUSE_CHECK)
