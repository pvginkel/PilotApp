"""A worker's run's brief.

Slice 071, P6 (DB decision 90; Work's `brief`, assertion 652): `work.brief`,
the brain's text `add_item` gave for a worker's run, without the server's
trailer. Every Work of Session Kind `work` whose first Turn is its brief,
cause `brief`, takes that Turn's `message` up to the last place the trailer
opens, `TRAILER`; a message with no trailer is the brief whole. A later run
on a conversation and a job keep none.

Revision ID: 0063
Revises: 0062
Create Date: 2026-12-04

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0063"
down_revision: str | None = "0062"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TRAILER = "\n\nFrom Pilot:\n"
"""Where the server's trailer opens after the brain's brief, as
`BriefService.work_item` has written it since slice 022."""


def brief(message: str) -> str:
    """The brief a work item's first Turn `message` carries: the text before
    the trailer's heading, or the whole message where it has none."""
    head, heading, _ = message.rpartition(TRAILER)
    return head if heading else message


def upgrade() -> None:
    """Upgrade database schema."""
    op.add_column("work", sa.Column("brief", sa.Text(), nullable=True))
    op.create_check_constraint(
        "ck_work_brief", "work", "session_kind_code = 'work' OR brief IS NULL"
    )
    bind = op.get_bind()
    briefed = bind.execute(
        sa.text(
            "SELECT work.id, turns.message FROM work"
            " JOIN turns ON turns.session_id = work.id"
            " WHERE work.session_kind_code = 'work'"
            " AND turns.seq = 1 AND turns.cause_code = 'brief'"
        )
    ).all()
    if briefed:
        bind.execute(
            sa.text("UPDATE work SET brief = :brief WHERE id = :id"),
            # Indexed, not unpacked: mypy reads a textual row's unpacking as
            # `object`.
            [{"id": row[0], "brief": brief(row[1])} for row in briefed],
        )


def downgrade() -> None:
    """Downgrade database schema: every brief is lost but inside its first
    Turn's `message`, as before this revision."""
    op.drop_constraint("ck_work_brief", "work", type_="check")
    op.drop_column("work", "brief")
