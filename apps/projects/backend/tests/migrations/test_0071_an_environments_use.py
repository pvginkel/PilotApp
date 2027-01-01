"""Revision 0071: an Environment's use (DB decision 89; 643, 644), over a
record as revision 0070 leaves it: its downgrade builds 0070's schema in the
test's transaction, once revision 0082's has put each row together again and
0080's has given the store its use back, and
its upgrade gives every Environment the server created the pool's use and any
other none, the hand-made store's included."""

from datetime import UTC, datetime

from sqlalchemy import inspect, text
from sqlalchemy.orm import Session as DbSession

from tests.support.environments import ENV, reported_environment
from tests.support.revisions import run_revision
from tests.support.schema import schema_differences

CREATED_AT = datetime(2026, 11, 2, 8, 15, tzinfo=UTC)


class TestRevision0071:
    def test_its_downgrade_takes_the_use_and_its_upgrade_adds_it(
        self, session: DbSession
    ) -> None:
        run_revision(session, "0085", "downgrade")
        run_revision(session, "0084", "downgrade")
        run_revision(session, "0083", "downgrade")
        run_revision(session, "0082", "downgrade")
        run_revision(session, "0080", "downgrade")
        run_revision(session, "0071", "downgrade")

        assert "use_code" not in {
            column["name"]
            for column in inspect(session.connection()).get_columns("environments")
        }

        run_revision(session, "0071", "upgrade")
        run_revision(session, "0080", "upgrade")
        run_revision(session, "0082", "upgrade")
        run_revision(session, "0083", "upgrade")
        run_revision(session, "0084", "upgrade")
        run_revision(session, "0085", "upgrade")

        assert schema_differences(session) == []

    def test_the_servers_creates_are_the_pools_and_any_other_has_none(
        self, session: DbSession
    ) -> None:
        """`ENV` is a row of the controller's report, Pilot's own none."""
        reported_environment(session)
        run_revision(session, "0085", "downgrade")
        run_revision(session, "0084", "downgrade")
        run_revision(session, "0083", "downgrade")
        run_revision(session, "0082", "downgrade")
        run_revision(session, "0080", "downgrade")
        run_revision(session, "0071", "downgrade")
        session.execute(
            text(
                "INSERT INTO environments"
                " (id, name, exempt, last_state, server_created_at, repo,"
                " delete_due_at)"
                " VALUES ('example-camp-1', 'camp', false, 'stopped', :at,"
                " 'example/Example', :at),"
                " ('example-gone-1', 'example-gone-1', false, 'gone', :at,"
                " 'example/Example', NULL),"
                " ('operators-env', 'Operators', false, 'running', NULL, NULL,"
                " NULL)"
            ),
            {"at": CREATED_AT},
        )

        run_revision(session, "0071", "upgrade")

        assert dict(
            session.execute(text("SELECT id, use_code FROM environments")).all()
        ) == {
            ENV: None,
            "example-camp-1": "pool",
            "example-gone-1": "pool",
            "operators-env": None,
        }
