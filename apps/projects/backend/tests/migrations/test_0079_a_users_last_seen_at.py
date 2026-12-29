"""Revision 0079: when a User was last seen goes, and all else of a User stays, over the
database that production has, which is revision 0077's. The table's checks are
`tests/models/test_user.py`'s, on a database that every revision made."""

from typing import Any

from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import inspect, text
from sqlalchemy.orm import Session as DbSession

from app.extensions import db as app_db
from tests.support.revisions import run_revision


def _users(session: DbSession) -> dict[str, dict[str, Any]]:
    """Every value of every row, whatever columns the table has at the moment."""
    rows = session.execute(text("SELECT * FROM users")).mappings()
    return {row["handle"]: dict(row) for row in rows}


def _as_production_has_it(session: DbSession) -> None:
    """Revision 0077's schema, and beside Pilot two persons, each with a value of this app's
    own that a new row hasn't, and a service user."""
    run_revision(session, "0079", "downgrade")
    run_revision(session, "0078", "downgrade")
    session.execute(
        text(
            "INSERT INTO users (id, kind_code, subject, handle, name, email, alarms,"
            " join_calls, alarm_seen_at, avatar_slot, last_seen_at) VALUES"
            " (gen_random_uuid(), 'person', 'subject-ada', 'ada', 'Ada Example',"
            " 'ada@example.com', true, false, NULL, 1, '2026-12-28T08:00:00Z'),"
            " (gen_random_uuid(), 'person', 'subject-ben', 'ben', 'Ben Example', NULL,"
            " false, true, '2026-12-20T06:30:00Z', 2, '2026-12-29T09:15:00Z'),"
            " (gen_random_uuid(), 'service', 'subject-fleet', 'fleet',"
            " 'KubeCoder fleet', NULL, true, true, NULL, NULL, NULL)"
        )
    )


class TestRevision0079:
    def test_its_downgrade_adds_the_column_and_its_upgrade_takes_it(
        self, session: DbSession
    ) -> None:
        run_revision(session, "0079", "downgrade")
        columns = inspect(session.connection()).get_columns("users")
        assert "last_seen_at" in {column["name"] for column in columns}

        run_revision(session, "0079", "upgrade")

        context = MigrationContext.configure(session.connection())
        assert compare_metadata(context, app_db.metadata) == []

    def test_all_else_of_each_user_stays_as_it_was_in_production(
        self, session: DbSession
    ) -> None:
        """`join_calls` and `alarm_seen_at` among it, which Core has nowhere."""
        _as_production_has_it(session)
        had = _users(session)

        run_revision(session, "0078", "upgrade")
        run_revision(session, "0079", "upgrade")

        for user in had.values():
            del user["last_seen_at"]
        assert _users(session) == had
        assert had.keys() == {"agent", "ada", "ben", "fleet"}
        assert had["ada"]["join_calls"] is False
        assert had["ben"]["alarm_seen_at"] is not None
