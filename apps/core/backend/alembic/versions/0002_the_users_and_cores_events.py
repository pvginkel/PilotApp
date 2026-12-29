"""The Users, with Pilot's own among them, and Core's events.

`app_events` is the table that pilot-platform has in every app that others follow
(`pilot_platform.events.saved`).

Pilot's own User has the same id in every new database, so that one of Core's fits one of
an app that follows it, whichever of the two was made first. No code goes by the id. No
event tells of this User: who follows Core begins with all of them.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-29

"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

PILOT = "957ba600-3076-4a6a-8db9-cf551c6476c0"

USER_KIND = postgresql.ENUM(
    "person", "agent", "service", name="user_kind", create_type=False
)


def upgrade() -> None:
    """Upgrade database schema."""
    USER_KIND.create(op.get_bind())
    op.create_table(
        "users",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("kind_code", USER_KIND, nullable=False),
        sa.Column("subject", sa.Text(), nullable=True),
        sa.Column("handle", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("email", sa.Text(), nullable=True),
        sa.Column("alarms", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column("avatar_slot", sa.Integer(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("handle ~ '^[a-z0-9-]+$'", name="ck_users_handle"),
        sa.CheckConstraint(
            "(kind_code = 'agent') = (handle = 'agent')", name="ck_users_agent_handle"
        ),
        sa.CheckConstraint(
            "kind_code <> 'agent' OR (subject IS NULL AND email IS NULL"
            " AND avatar_slot IS NULL AND last_seen_at IS NULL)",
            name="ck_users_agent",
        ),
        sa.CheckConstraint(
            "kind_code <> 'person' OR (subject IS NOT NULL AND avatar_slot IS NOT NULL)",
            name="ck_users_person",
        ),
        sa.CheckConstraint(
            "kind_code <> 'service' OR (subject IS NOT NULL AND email IS NULL"
            " AND avatar_slot IS NULL AND last_seen_at IS NULL)",
            name="ck_users_service",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("avatar_slot"),
        sa.UniqueConstraint("handle"),
        sa.UniqueConstraint("subject"),
    )
    op.execute(
        "INSERT INTO users (id, kind_code, handle, name)"
        f" VALUES ('{PILOT}', 'agent', 'agent', 'Pilot')"
    )
    op.create_table(
        "app_events",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("data", postgresql.JSONB(), nullable=False),
        sa.Column(
            "saved_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("clock_timestamp()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
    )


def downgrade() -> None:
    """Downgrade database schema."""
    op.drop_table("app_events")
    op.drop_table("users")
    USER_KIND.drop(op.get_bind())
