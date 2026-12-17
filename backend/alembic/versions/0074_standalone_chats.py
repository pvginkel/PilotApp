"""Chat's chats on no project, and every Environment's repository.

Slice 079, P1 (DB decisions 93 to 95; assertions 644 and 662 to 683): a
Standalone Chat, Chat's chat on no project, runs as one or more Standalone
Chat Runs, each a Session of Session Kind `standalone` keyed by its Session's
id; a Standalone Chat Read is one person's read mark in one. Standalone Chat
Kind, Model Family and Reasoning Effort are enums
(`design/database/physical-appendix.md`, Enum or table). Session Kind gains
`standalone`, with no surface and off the timeline; a Session works no Project
exactly when it is `standalone`, and `(id, kind_code)` is unique for a run's
key. An Environment that is not Pilot's own may now hold the repository the
controller reports for it. Every row of Chat's is new, and every Session of the
record works a Project: nothing is backfilled.

Revision ID: 0074
Revises: 0073
Create Date: 2026-12-12

"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0074"
down_revision: str | None = "0073"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

STANDALONE_CHAT_KIND = ("environment", "pilot")
MODEL_FAMILY = ("sonnet", "opus", "fable")
REASONING_EFFORT = ("low", "medium", "high", "xhigh", "max")


def upgrade() -> None:
    """Upgrade database schema."""
    bind = op.get_bind()
    postgresql.ENUM(*STANDALONE_CHAT_KIND, name="standalone_chat_kind").create(bind)
    postgresql.ENUM(*MODEL_FAMILY, name="model_family").create(bind)
    postgresql.ENUM(*REASONING_EFFORT, name="reasoning_effort").create(bind)

    op.alter_column("session_kinds", "surface", nullable=True)
    op.execute(
        "INSERT INTO session_kinds (code, name, surface, on_timeline)"
        " VALUES ('standalone', 'Standalone chat', NULL, false)"
    )
    op.alter_column("sessions", "project_id", nullable=True)
    op.create_check_constraint(
        "ck_sessions_project",
        "sessions",
        "(project_id IS NULL) = (kind_code = 'standalone')",
    )
    op.create_unique_constraint(
        "sessions_id_kind_code_key", "sessions", ["id", "kind_code"]
    )

    op.drop_constraint("ck_environments_repo", "environments", type_="check")
    op.create_check_constraint(
        "ck_environments_repo",
        "environments",
        "(use_code IS NULL) = (server_created_at IS NULL)"
        " AND (use_code IS NULL OR repo IS NOT NULL)",
    )

    op.create_table(
        "standalone_chats",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "kind_code",
            postgresql.ENUM(name="standalone_chat_kind", create_type=False),
            nullable=False,
        ),
        sa.Column("environment_id", sa.Text(), nullable=True),
        sa.Column("cwd", sa.Text(), nullable=True),
        sa.Column(
            "model_code",
            postgresql.ENUM(name="model_family", create_type=False),
            nullable=False,
        ),
        sa.Column(
            "reasoning_effort_code",
            postgresql.ENUM(name="reasoning_effort", create_type=False),
            nullable=False,
        ),
        sa.Column("conversation_id", sa.Text(), nullable=True),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("last_message_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "(kind_code = 'environment') = (environment_id IS NOT NULL)"
            " AND (kind_code = 'environment') = (cwd IS NOT NULL)",
            name="ck_standalone_chats_binding",
        ),
        sa.ForeignKeyConstraint(["environment_id"], ["environments.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_standalone_chats_last_message_at",
        "standalone_chats",
        ["last_message_at", "id"],
    )
    op.create_index(
        "ix_standalone_chats_environment_id", "standalone_chats", ["environment_id"]
    )

    op.create_table(
        "standalone_chat_runs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("session_kind_code", sa.Text(), nullable=False),
        sa.Column("standalone_chat_id", sa.Uuid(), nullable=False),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "session_kind_code = 'standalone'",
            name="ck_standalone_chat_runs_session_kind",
        ),
        sa.ForeignKeyConstraint(
            ["id", "session_kind_code"], ["sessions.id", "sessions.kind_code"]
        ),
        sa.ForeignKeyConstraint(["standalone_chat_id"], ["standalone_chats.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "uq_standalone_chat_runs_open",
        "standalone_chat_runs",
        ["standalone_chat_id"],
        unique=True,
        postgresql_where=sa.text("closed_at IS NULL"),
    )
    op.create_index(
        "ix_standalone_chat_runs_standalone_chat_id",
        "standalone_chat_runs",
        ["standalone_chat_id", "id"],
    )

    op.create_table(
        "standalone_chat_reads",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("standalone_chat_id", sa.Uuid(), nullable=False),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["standalone_chat_id"], ["standalone_chats.id"]),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("user_id", "standalone_chat_id"),
    )


def downgrade() -> None:
    """Downgrade database schema: every chat is lost with its tables, its
    runs' Sessions staying, which fail the column that takes a Project again;
    and an Environment not Pilot's own loses its reported repository."""
    op.drop_table("standalone_chat_reads")
    op.drop_index("ix_standalone_chat_runs_standalone_chat_id", "standalone_chat_runs")
    op.drop_index("uq_standalone_chat_runs_open", "standalone_chat_runs")
    op.drop_table("standalone_chat_runs")
    op.drop_index("ix_standalone_chats_environment_id", "standalone_chats")
    op.drop_index("ix_standalone_chats_last_message_at", "standalone_chats")
    op.drop_table("standalone_chats")

    op.execute("UPDATE environments SET repo = NULL WHERE use_code IS NULL")
    op.drop_constraint("ck_environments_repo", "environments", type_="check")
    op.create_check_constraint(
        "ck_environments_repo",
        "environments",
        "(use_code IS NULL) = (server_created_at IS NULL)"
        " AND (use_code IS NULL) = (repo IS NULL)",
    )

    op.drop_constraint("sessions_id_kind_code_key", "sessions", type_="unique")
    op.drop_constraint("ck_sessions_project", "sessions", type_="check")
    op.alter_column("sessions", "project_id", nullable=False)
    op.execute("DELETE FROM session_kinds WHERE code = 'standalone'")
    op.alter_column("session_kinds", "surface", nullable=False)

    bind = op.get_bind()
    postgresql.ENUM(name="reasoning_effort").drop(bind)
    postgresql.ENUM(name="model_family").drop(bind)
    postgresql.ENUM(name="standalone_chat_kind").drop(bind)
