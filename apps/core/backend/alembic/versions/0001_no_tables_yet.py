"""The first revision, which makes nothing: Core has no tables yet.

Revision ID: 0001
Revises:
Create Date: 2026-12-27

"""

from collections.abc import Sequence

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade database schema."""


def downgrade() -> None:
    """Downgrade database schema."""
