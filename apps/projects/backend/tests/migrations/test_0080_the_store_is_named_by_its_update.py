"""Revision 0080: the store is named by the Store Update that made it, over a record
with an environment of each kind that production has, and a store of each past that a
`create` can have had. Its way down gives back what was there."""

from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import inspect, text
from sqlalchemy.orm import Session as DbSession

from app.services.environment_store import recorded_store
from tests.support.revisions import run_revision
from tests.support.schema import schema_differences

MADE_AT = datetime(2026, 12, 9, 10, 0, tzinfo=UTC)
"""Where the record's first Store Update was made."""

TIED = {
    2: "example-store-lost",
    # Its first store was lost before it came up, and it made another.
    5: "example-store-again",
    6: "example-store",
}
"""The updates that name a store after the upgrade, by the store of each."""

STORES = {*TIED.values(), "example-store-never-up"}
"""The record's stores."""


def _rows(session: DbSession, table: str) -> list[dict[str, Any]]:
    """Every value of every row, whatever columns the table has at the moment."""
    rows = session.execute(text(f"SELECT * FROM {table} ORDER BY id")).mappings()
    return [dict(row) for row in rows]


def _uses(session: DbSession) -> dict[str, str | None]:
    return {row["id"]: row["use_code"] for row in _rows(session, "environments")}


def _values_of_the_use(session: DbSession) -> Sequence[str]:
    return session.scalars(
        text(
            "SELECT enumlabel FROM pg_enum"
            " WHERE enumtypid = 'environment_use'::regtype ORDER BY enumsortorder"
        )
    ).all()


def _record_of_every_kind(session: DbSession) -> None:
    """Revision 0079's schema with the pool's environments gone, stopped and running;
    the operator's own, the hand-made store among them; one no report ever reached; and
    four stores that three of the updates made, the last of them the store."""
    run_revision(session, "0085", "downgrade")
    run_revision(session, "0084", "downgrade")
    run_revision(session, "0083", "downgrade")
    run_revision(session, "0082", "downgrade")
    run_revision(session, "0080", "downgrade")
    environments = [
        ("example-pool-gone", "pool", "example/Example", 1, "gone"),
        ("example-pool-stopped", "pool", "example/Example", 2, "stopped"),
        ("example-pool-running", "pool", "example/Example", 3, "running"),
        ("example-hand-made", None, "example/Store", None, "stopped"),
        ("example-own", None, None, None, "running"),
        ("example-never-reported", None, None, None, None),
        ("example-store-lost", "store", "example/Store", 25, "gone"),
        ("example-store-never-up", "store", "example/Store", 121, "gone"),
        ("example-store-again", "store", "example/Store", 122, "gone"),
        ("example-store", "store", "example/Store", 145, None),
    ]
    session.execute(
        text(
            "INSERT INTO environments"
            " (id, name, exempt, use_code, repo, server_created_at, last_state,"
            " delete_due_at, halt_requested_at)"
            " VALUES (:id, :id, false, CAST(:use AS environment_use), :repo, :created,"
            " :state, :delete, :halt)"
        ),
        [
            {
                "id": env_id,
                "use": use,
                "repo": repo,
                "created": None if after is None else MADE_AT + timedelta(hours=after),
                "state": state,
                "delete": MADE_AT if state == "stopped" and use == "pool" else None,
                "halt": MADE_AT if env_id == "example-own" else None,
            }
            for env_id, use, repo, after, state in environments
        ],
    )
    updates = [
        (1, "reset", 0),
        (2, "create", 24),
        (3, "reset", 48),
        # It made none: a name the fleet held, until its lift was asked.
        (4, "create", 96),
        (5, "create", 120),
        (6, "create", 144),
        (7, "restart", 168),
    ]
    session.execute(
        text(
            "INSERT INTO store_updates (id, act_code, made_at, lifted_at)"
            " OVERRIDING SYSTEM VALUE"
            " VALUES (:id, CAST(:act AS store_update_act), :made, :lifted)"
        ),
        [
            {
                "id": number,
                "act": act,
                "made": MADE_AT + timedelta(hours=after),
                "lifted": MADE_AT + timedelta(hours=after + 23),
            }
            for number, act, after in updates
        ],
    )


class TestRevision0080:
    def test_its_downgrade_gives_the_store_its_use_and_its_upgrade_takes_it(
        self, session: DbSession
    ) -> None:
        run_revision(session, "0085", "downgrade")
        run_revision(session, "0084", "downgrade")
        run_revision(session, "0083", "downgrade")
        run_revision(session, "0082", "downgrade")
        run_revision(session, "0080", "downgrade")

        columns = inspect(session.connection()).get_columns("store_updates")
        assert "environment_id" not in {column["name"] for column in columns}
        assert _values_of_the_use(session) == ["pool", "store"]

        run_revision(session, "0080", "upgrade")

        assert _values_of_the_use(session) == ["pool"]
        run_revision(session, "0082", "upgrade")
        run_revision(session, "0083", "upgrade")
        run_revision(session, "0084", "upgrade")
        run_revision(session, "0085", "upgrade")
        assert schema_differences(session) == []

    def test_each_store_is_tied_to_the_latest_create_made_before_it_was(
        self, session: DbSession
    ) -> None:
        _record_of_every_kind(session)

        run_revision(session, "0080", "upgrade")

        named = {
            row["id"]: row["environment_id"] for row in _rows(session, "store_updates")
        }
        assert named == dict.fromkeys(range(1, 8)) | TIED
        assert recorded_store(session) == "example-store"

    def test_the_use_is_the_pools_alone_and_all_else_of_each_stays(
        self, session: DbSession
    ) -> None:
        _record_of_every_kind(session)
        had = _rows(session, "environments")

        run_revision(session, "0080", "upgrade")

        for row in had:
            if row["id"] in STORES:
                row["use_code"] = None
        assert _rows(session, "environments") == had
        assert {env for env, use in _uses(session).items() if use == "pool"} == {
            "example-pool-gone",
            "example-pool-stopped",
            "example-pool-running",
        }

    def test_its_way_down_gives_back_what_was_there(self, session: DbSession) -> None:
        """A store that its update names no more among them."""
        _record_of_every_kind(session)
        had = {
            table: _rows(session, table) for table in ("environments", "store_updates")
        }
        indexes = inspect(session.connection()).get_indexes("environments")
        checks = inspect(session.connection()).get_check_constraints("environments")

        run_revision(session, "0080", "upgrade")
        run_revision(session, "0080", "downgrade")

        assert {
            table: _rows(session, table) for table in ("environments", "store_updates")
        } == had
        assert {env for env, use in _uses(session).items() if use == "store"} == STORES
        assert inspect(session.connection()).get_indexes("environments") == indexes
        assert (
            inspect(session.connection()).get_check_constraints("environments")
            == checks
        )
