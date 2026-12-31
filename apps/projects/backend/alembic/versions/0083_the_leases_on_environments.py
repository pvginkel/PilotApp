"""The leases on environments.

`lease_registrations` is what the app needs an environment for, or a place for work
that still waits for one: the truth of its leases. `agents.leases` is Agents' copy, and
`agents.lease_holders` has who sends a list of them, with the number of the last.

**What is under way, stopped or waiting at this moment has its lease from here on,** by
the rule that the app then goes by. So Agents has every lease before anything asks which
environments are free, and an app that hasn't sent its first list yet frees nothing.

A job and what runs in the store have the store's lease beside their own, as the app has
it. An environment that a setting alone names as the store is no part of the record, and
gets its lease with the app's first list.

Revision ID: 0083
Revises: 0082
Create Date: 2026-12-31

"""

from collections.abc import Sequence
from typing import Any

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0083"
down_revision: str | None = "0082"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_STRENGTHS = ("kept_running", "kept_idle", "reserved")

_REGISTER = """
WITH store AS (
 SELECT * FROM (
  SELECT environments.id, environments.last_state, store_updates.made_at
  FROM store_updates
  JOIN environments ON environments.id = store_updates.environment_id
  WHERE store_updates.act_code = 'create'
  ORDER BY store_updates.made_at DESC, store_updates.id DESC
  LIMIT 1
 ) AS made
 WHERE last_state IS DISTINCT FROM 'gone'
), open_documents AS (
 -- A run whose documents are in two environments started afresh, and only the one it is
 -- in now is there.
 SELECT DISTINCT ON (items.created_by_session_id)
  items.created_by_session_id AS session_id,
  documents.source_environment_id AS environment_id
 FROM documents
 JOIN items ON items.id = documents.id
 JOIN sessions ON sessions.id = items.created_by_session_id
 WHERE items.done_at IS NULL AND documents.source_environment_id IS NOT NULL
 ORDER BY items.created_by_session_id,
  documents.source_environment_id IS DISTINCT FROM sessions.environment_id,
  documents.source_environment_id
), runs AS (
 SELECT work.id AS work_id, items.title, items.created_at, work.repo,
  CASE WHEN work.repo IS NOT NULL THEN projects.slug END AS environment_name,
  sessions.environment_id AS is_in,
  open_documents.environment_id AS documents_in,
  CASE
   WHEN sessions.environment_id IS NULL AND work.repo IS NULL THEN NULL
   WHEN sessions.state_code IN ('running', 'starting') THEN 'kept_running'
   WHEN sessions.state_code = 'held' AND NOT EXISTS (
    SELECT FROM holds
    WHERE holds.session_id = sessions.id AND holds.ended_at IS NULL
     AND holds.kind_code IN ('week_halt', 'five_hour_halt', 'pause')
   ) THEN 'kept_running'
   WHEN sessions.environment_id IS NULL THEN NULL
   WHEN sessions.state_code = 'held' THEN 'kept_idle'
   WHEN items.done_at IS NULL AND (
    sessions.state_code IN ('stopped', 'failed') OR sessions.nudge_owed_at IS NOT NULL
   ) THEN 'reserved'
  END AS strength
 FROM work
 JOIN sessions ON sessions.id = work.id
 JOIN items ON items.id = work.id
 JOIN projects ON projects.id = work.project_id
 LEFT JOIN open_documents ON open_documents.session_id = work.id
), chats AS (
 SELECT DISTINCT ON (standalone_chats.id)
  standalone_chats.id AS chat_id, standalone_chats.title,
  standalone_chats.last_message_at, sessions.environment_id
 FROM standalone_chats
 JOIN standalone_chat_runs
  ON standalone_chat_runs.standalone_chat_id = standalone_chats.id
 JOIN sessions ON sessions.id = standalone_chat_runs.id
 WHERE sessions.state_code IN ('running', 'starting', 'held')
  AND sessions.environment_id IS NOT NULL
  AND sessions.environment_id IS DISTINCT FROM (SELECT id FROM store)
 ORDER BY standalone_chats.id, sessions.created_at DESC
)
INSERT INTO lease_registrations
 (id, work_id, standalone_chat_id, environment_id, reason, strength, since, repo,
  environment_name)
SELECT gen_random_uuid(), needs.*
FROM (
 SELECT work_id, NULL::uuid, CASE WHEN strength IS NULL THEN documents_in ELSE is_in END,
  coalesce(title, 'A work item with no title'),
  coalesce(strength, 'reserved')::lease_strength, created_at, repo, environment_name
 FROM runs
 WHERE strength IS NOT NULL OR documents_in IS NOT NULL
 UNION ALL
 SELECT NULL, chat_id, environment_id, title, 'kept_running', last_message_at, NULL, NULL
 FROM chats
 UNION ALL
 SELECT NULL, NULL, id, 'Pilot runs in it', 'kept_running', made_at, NULL, NULL
 FROM store
) AS needs
"""

_SEND = """
INSERT INTO agents.leases
 (id, holder, held_for, reason, strength, since, repo, environment_name,
  environment_id)
SELECT id, 'projects',
 CASE
  WHEN work_id IS NOT NULL THEN 'work/' || work_id
  WHEN standalone_chat_id IS NOT NULL THEN 'chat/' || standalone_chat_id
  ELSE 'store'
 END,
 reason, strength::text::agents.lease_strength, since, repo, environment_name,
 environment_id
FROM lease_registrations
WHERE environment_id IS NULL
 OR environment_id IN (SELECT id FROM agents.environments)
"""


def upgrade() -> None:
    """Upgrade database schema."""
    for schema in (None, "agents"):
        postgresql.ENUM(*_STRENGTHS, name="lease_strength", schema=schema).create(
            op.get_bind()
        )
    op.create_table(
        "lease_holders",
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("last_list", sa.BigInteger(), nullable=False),
        sa.PrimaryKeyConstraint("name"),
        schema="agents",
    )
    op.create_table(
        "leases",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("holder", sa.Text(), nullable=False),
        sa.Column("held_for", sa.Text(), nullable=False),
        *_columns_of_both(schema="agents"),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["holder"], ["agents.lease_holders.name"]),
        sa.ForeignKeyConstraint(["environment_id"], ["agents.environments.id"]),
        sa.CheckConstraint(
            "repo IS NOT NULL OR environment_name IS NULL",
            name="ck_leases_environment_name",
        ),
        schema="agents",
    )
    op.create_index(
        op.f("ix_agents_leases_environment_id"),
        "leases",
        ["environment_id"],
        schema="agents",
    )
    op.create_table(
        "lease_registrations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("work_id", sa.Uuid(), nullable=True),
        sa.Column("standalone_chat_id", sa.Uuid(), nullable=True),
        *_columns_of_both(schema=None),
        sa.Column("ahead_since", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["work_id"], ["work.id"]),
        sa.ForeignKeyConstraint(["standalone_chat_id"], ["standalone_chats.id"]),
        sa.ForeignKeyConstraint(["environment_id"], ["environments.id"]),
        sa.CheckConstraint(
            "work_id IS NULL OR standalone_chat_id IS NULL",
            name="ck_lease_registrations_held_for",
        ),
        sa.CheckConstraint(
            "repo IS NOT NULL OR environment_name IS NULL",
            name="ck_lease_registrations_environment_name",
        ),
        sa.CheckConstraint(
            "ahead_since IS NULL OR standalone_chat_id IS NOT NULL",
            name="ck_lease_registrations_ahead_since",
        ),
    )
    for column in ("work_id", "standalone_chat_id"):
        op.create_index(
            f"uq_lease_registrations_{column}",
            "lease_registrations",
            [column],
            unique=True,
        )
    op.create_index(
        "uq_lease_registrations_store",
        "lease_registrations",
        ["environment_id"],
        unique=True,
        postgresql_where=sa.text("work_id IS NULL AND standalone_chat_id IS NULL"),
    )
    # The table's, so that it goes wherever the table does.
    op.execute("CREATE SEQUENCE lease_list_numbers OWNED BY lease_registrations.id")

    op.execute(_REGISTER)
    op.execute(
        "INSERT INTO agents.lease_holders (name, last_list)"
        " VALUES ('projects', nextval('lease_list_numbers'))"
    )
    op.execute(_SEND)


def downgrade() -> None:
    """Downgrade database schema."""
    op.drop_table("lease_registrations")
    op.drop_table("leases", schema="agents")
    op.drop_table("lease_holders", schema="agents")
    op.execute("DROP TYPE lease_strength")
    op.execute("DROP TYPE agents.lease_strength")


def _columns_of_both(schema: str | None) -> list[sa.Column[Any]]:
    """What a lease and its registration both have."""
    return [
        sa.Column("environment_id", sa.Text(), nullable=True),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column(
            "strength",
            postgresql.ENUM(name="lease_strength", schema=schema, create_type=False),
            nullable=False,
        ),
        sa.Column("since", sa.DateTime(timezone=True), nullable=False),
        sa.Column("repo", sa.Text(), nullable=True),
        sa.Column("environment_name", sa.Text(), nullable=True),
    ]
