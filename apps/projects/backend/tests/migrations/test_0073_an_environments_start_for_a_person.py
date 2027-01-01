"""Revision 0073: an Environment's latest start for a person (DB decision 95;
683), over a record as revision 0072 leaves it: its downgrade builds 0072's
schema in the test's transaction, once revision 0082's has put each row together
again, and its upgrade gives every row none."""

from sqlalchemy import inspect, text
from sqlalchemy.orm import Session as DbSession

from tests.support.environments import ENV, reported_environment
from tests.support.revisions import run_revision
from tests.support.schema import schema_differences


class TestRevision0073:
    def test_its_downgrade_takes_the_start_and_its_upgrade_adds_it(
        self, session: DbSession
    ) -> None:
        run_revision(session, "0085", "downgrade")
        run_revision(session, "0084", "downgrade")
        run_revision(session, "0083", "downgrade")
        run_revision(session, "0082", "downgrade")
        run_revision(session, "0073", "downgrade")

        assert "started_for_person_at" not in {
            column["name"]
            for column in inspect(session.connection()).get_columns("environments")
        }

        run_revision(session, "0073", "upgrade")
        run_revision(session, "0082", "upgrade")
        run_revision(session, "0083", "upgrade")
        run_revision(session, "0084", "upgrade")
        run_revision(session, "0085", "upgrade")

        assert schema_differences(session) == []

    def test_every_environment_has_none(self, session: DbSession) -> None:
        reported_environment(session)
        run_revision(session, "0085", "downgrade")
        run_revision(session, "0084", "downgrade")
        run_revision(session, "0083", "downgrade")
        run_revision(session, "0082", "downgrade")
        run_revision(session, "0073", "downgrade")

        run_revision(session, "0073", "upgrade")

        assert session.execute(
            text("SELECT id, started_for_person_at FROM environments")
        ).all() == [(ENV, None)]
