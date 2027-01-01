"""For which try of a start the tree of a lease's environment was made afresh.

`agents.leases.fresh_for` is the app's id of the try: so a start that is made again goes on
from where it was, with no second reset. Until now Pilot's claim said that, which an
environment had none of from its take to its reset.

**A start under way whose environment was created for it, or reset, goes on with the tree
that it has:** its try is worked out here as the app then does. One that a pause or a usage
halt holds is reset as it goes on, whatever was made before.

**One whose reset is still to come has Pilot's claim on its environment from here on,** as
the app then claims one that it gives to a lease. So the shutdown timer has it, whatever
becomes of the start. The way down takes the claim off again, by which the app before it
knows that the reset is still to come.

Revision ID: 0084
Revises: 0083
Create Date: 2027-01-01

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0084"
down_revision: str | None = "0083"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# The starts on a new conversation in an environment of the pool, but for those that a
# pause or a usage halt holds, each with its try.
_STARTS = """
WITH starts AS (
 SELECT leases.id AS lease_id, leases.environment_id,
  sessions.controller_session IS NULL AS is_coming_up,
  (SELECT turns.id FROM turns WHERE turns.session_id = sessions.id
   ORDER BY turns.seq DESC LIMIT 1)
  || '.' || coalesce(
   (SELECT max(holds.id) FROM holds WHERE holds.session_id = sessions.id
     AND holds.kind_code IN ('week_halt', 'five_hour_halt', 'pause')), 0)
  || '.' || coalesce(
   (SELECT max(session_records.seq) FROM session_records
    WHERE session_records.session_id = sessions.id
     AND session_records.kind_code = 'server'
     AND session_records.payload ->> 'type' = 'session-gone'), 0) AS its_try
 FROM lease_registrations
 JOIN agents.leases ON leases.id = lease_registrations.id
 JOIN sessions ON sessions.id = lease_registrations.work_id
  AND sessions.environment_id = leases.environment_id
 WHERE leases.repo IS NOT NULL
  AND sessions.conversation_id IS NULL
  AND sessions.state_code IN ('starting', 'held')
  AND NOT EXISTS (
   SELECT FROM holds WHERE holds.session_id = sessions.id AND holds.ended_at IS NULL
    AND holds.kind_code IN ('week_halt', 'five_hour_halt', 'pause')
  )
)
"""


def upgrade() -> None:
    """Upgrade database schema."""
    op.add_column(
        "leases", sa.Column("fresh_for", sa.Text(), nullable=True), schema="agents"
    )
    op.execute(
        f"{_STARTS}"
        " UPDATE agents.leases SET fresh_for = starts.its_try"
        " FROM starts, agents.environments"
        " WHERE leases.id = starts.lease_id"
        " AND environments.id = starts.environment_id"
        " AND environments.pooled AND environments.server_started_at IS NOT NULL"
    )
    op.execute(
        f"{_STARTS}"
        " UPDATE agents.environments SET server_started_at = now()"
        " FROM starts"
        " WHERE environments.id = starts.environment_id AND starts.is_coming_up"
        " AND environments.pooled AND environments.server_started_at IS NULL"
    )


def downgrade() -> None:
    """Downgrade database schema."""
    op.execute(
        f"{_STARTS}"
        " UPDATE agents.environments"
        " SET server_started_at = NULL, started_pod_at = NULL, stop_due_at = NULL"
        " FROM starts JOIN agents.leases ON leases.id = starts.lease_id"
        " WHERE environments.id = starts.environment_id AND starts.is_coming_up"
        " AND environments.pooled"
        " AND leases.fresh_for IS DISTINCT FROM starts.its_try"
    )
    op.drop_column("leases", "fresh_for", schema="agents")
