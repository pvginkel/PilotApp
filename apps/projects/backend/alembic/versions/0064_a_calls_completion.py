"""A Call's completion time, indexed.

`design/database/physical-appendix.md`, Indexes worth naming:
`ix_calls_completed_at`, a plain B-tree on `calls (completed_at)`, for the
dashboard's reads of the Call fact bounded in time, a quota week's among them,
which otherwise read every Call.

Revision ID: 0064
Revises: 0063
Create Date: 2026-12-04

"""

from collections.abc import Sequence

from alembic import op

revision: str = "0064"
down_revision: str | None = "0063"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade database schema."""
    op.create_index("ix_calls_completed_at", "calls", ["completed_at"])


def downgrade() -> None:
    """Downgrade database schema."""
    op.drop_index("ix_calls_completed_at", table_name="calls")
