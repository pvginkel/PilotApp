"""Revision 0082: an environment has a row on each side, over a record with an
environment of each kind that production has. Its way down gives back what was there."""

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import inspect, text
from sqlalchemy.orm import Session as DbSession

from app.agents.models import Environment as AgentsEnvironment
from app.models import Environment
from tests.support.revisions import run_revision
from tests.support.schema import schema_differences

AT = datetime(2026, 12, 9, 10, 0, tzinfo=UTC)

NOTHING: dict[str, Any] = {
    "use_code": None,
    "exempt": False,
    "repo": None,
    "last_state": None,
    "last_seen_at": None,
    "server_created_at": None,
    "server_started_at": None,
    "started_pod_at": None,
    "stop_due_at": None,
    "delete_due_at": None,
    "started_for_person_at": None,
    "halt_requested_at": None,
}

OWN = {"repo": "example/Example", "server_created_at": AT, "last_seen_at": AT}
POOLED = OWN | {"use_code": "pool"}
CLAIMED = {
    "server_started_at": AT + timedelta(hours=1),
    "started_pod_at": AT + timedelta(hours=2),
    "stop_due_at": AT + timedelta(hours=3),
}

REPORTED: dict[str, dict[str, Any]] = {
    "example-pool-gone": POOLED | {"last_state": "gone"},
    "example-pool-stopped": POOLED
    | {"last_state": "stopped", "delete_due_at": AT + timedelta(days=7)},
    "example-pool-running": POOLED
    | CLAIMED
    | {"last_state": "running", "halt_requested_at": AT + timedelta(hours=4)},
    # Its create was answered, and no report of the stream's has come yet.
    "example-pool-new": POOLED | {"last_seen_at": None, "server_started_at": AT},
    "example-store": OWN | {"last_state": "running", "exempt": True},
    "example-operators": {
        "last_state": "running",
        "last_seen_at": AT,
        "repo": "example/Downloads",
        "started_for_person_at": AT + timedelta(hours=5),
    },
    "example-operators-claimed": CLAIMED
    | {"last_state": "running", "last_seen_at": AT},
    # Reported before the record had an environment's repository.
    "example-operators-gone": {"last_state": "gone", "last_seen_at": AT},
}
"""Those that a report has reached."""

UNREPORTED: dict[str, dict[str, Any]] = {
    "example-transcript-only": {},
    # The fleet's next list didn't have it.
    "example-conversation-only": {"last_state": "gone"},
}
"""Those that a transcript or a conversation alone names."""


def _rows(session: DbSession) -> dict[str, dict[str, Any]]:
    """Every value of every row, by its id, whatever columns the table has."""
    rows = session.execute(text("SELECT * FROM environments")).mappings()
    return {row["id"]: dict(row) for row in rows}


def _record_of_every_kind(session: DbSession) -> dict[str, dict[str, Any]]:
    """Revision 0081's schema with the environments of `REPORTED` and `UNREPORTED`; the
    rows."""
    run_revision(session, "0085", "downgrade")
    run_revision(session, "0084", "downgrade")
    run_revision(session, "0083", "downgrade")
    run_revision(session, "0082", "downgrade")
    rows = {
        env_id: {"id": env_id, "name": f"The {env_id}"} | NOTHING | columns
        for env_id, columns in (REPORTED | UNREPORTED).items()
    }
    columns = ["id", "name", *NOTHING]
    values = ", ".join(
        "CAST(:use_code AS environment_use)" if each == "use_code" else f":{each}"
        for each in columns
    )
    session.execute(
        text(f"INSERT INTO environments ({', '.join(columns)}) VALUES ({values})"),
        list(rows.values()),
    )
    assert _rows(session) == rows
    return rows


class TestRevision0082:
    def test_its_way_down_puts_the_table_together_and_its_way_up_splits_it(
        self, session: DbSession
    ) -> None:
        run_revision(session, "0085", "downgrade")
        run_revision(session, "0084", "downgrade")
        run_revision(session, "0083", "downgrade")
        run_revision(session, "0082", "downgrade")

        database = inspect(session.connection())
        assert database.get_table_names(schema="agents") == ["app_events"]
        columns = {column["name"] for column in database.get_columns("environments")}
        assert columns == {"id", "name", *NOTHING}

        run_revision(session, "0082", "upgrade")
        run_revision(session, "0083", "upgrade")
        run_revision(session, "0084", "upgrade")
        run_revision(session, "0085", "upgrade")

        assert schema_differences(session) == []

    def test_agents_has_each_that_a_report_has_reached_and_no_other(
        self, session: DbSession
    ) -> None:
        had = _record_of_every_kind(session)

        run_revision(session, "0082", "upgrade")
        # The model has what this one adds to the table.
        run_revision(session, "0085", "upgrade")

        kept = {
            row.id: {
                column: getattr(row, column)
                for column in ("id", "name", *NOTHING)
                if column not in ("use_code", "halt_requested_at")
            }
            | {"pooled": row.pooled}
            for row in session.query(AgentsEnvironment)
        }
        assert kept == {
            env_id: {
                column: value
                for column, value in had[env_id].items()
                if column not in ("use_code", "halt_requested_at")
            }
            | {"pooled": had[env_id]["use_code"] == "pool"}
            for env_id in REPORTED
        }

    def test_the_copy_has_each_and_a_number_where_agents_told_of_it(
        self, session: DbSession
    ) -> None:
        had = _record_of_every_kind(session)

        run_revision(session, "0082", "upgrade")

        assert _rows(session) == {
            env_id: {
                column: row[column]
                for column in ("id", "name", "repo", "last_state", "halt_requested_at")
            }
            | {"as_of": 0 if env_id in REPORTED else None}
            for env_id, row in had.items()
        }

    def test_its_way_down_gives_back_what_was_there(self, session: DbSession) -> None:
        had = _record_of_every_kind(session)
        database = inspect(session.connection())
        indexes = database.get_indexes("environments")
        checks = database.get_check_constraints("environments")

        run_revision(session, "0082", "upgrade")
        run_revision(session, "0082", "downgrade")

        assert _rows(session) == had
        database = inspect(session.connection())
        assert database.get_indexes("environments") == indexes
        assert database.get_check_constraints("environments") == checks

    def test_its_way_down_takes_agents_word_and_no_environment_pilot_never_touched(
        self, session: DbSession
    ) -> None:
        """An event that today's app hasn't handled yet is in Agents' row alone."""
        session.add_all(
            [
                Environment(id="env-a", name="Before", last_state="running", as_of=3),
                AgentsEnvironment(
                    id="env-a",
                    name="After",
                    repo="example/Example",
                    last_state="stopped",
                    exempt=True,
                    pooled=False,
                ),
                AgentsEnvironment(
                    id="env-b", name="Untouched", exempt=False, pooled=False
                ),
            ]
        )
        session.flush()

        run_revision(session, "0085", "downgrade")
        run_revision(session, "0084", "downgrade")
        run_revision(session, "0083", "downgrade")
        run_revision(session, "0082", "downgrade")

        assert _rows(session) == {
            "env-a": {"id": "env-a", "name": "After"}
            | NOTHING
            | {"repo": "example/Example", "last_state": "stopped", "exempt": True}
        }
