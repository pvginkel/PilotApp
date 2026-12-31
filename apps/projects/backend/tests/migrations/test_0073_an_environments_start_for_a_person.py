"""Revision 0073: an Environment's latest start for a person (DB decision 95;
683), over a record as revision 0072 leaves it: its downgrade builds 0072's
schema in the test's transaction, and its upgrade gives every row none."""

from sqlalchemy import inspect, select
from sqlalchemy.orm import Session as DbSession

from app.models import Environment
from tests.support.environments import reported_environment
from tests.support.revisions import run_revision
from tests.support.schema import schema_differences


class TestRevision0073:
    def test_its_downgrade_takes_the_start_and_its_upgrade_adds_it(
        self, session: DbSession
    ) -> None:
        run_revision(session, "0073", "downgrade")

        assert "started_for_person_at" not in {
            column["name"]
            for column in inspect(session.connection()).get_columns("environments")
        }

        run_revision(session, "0073", "upgrade")

        assert schema_differences(session) == []

    def test_every_environment_has_none(self, session: DbSession) -> None:
        environment = reported_environment(session)
        run_revision(session, "0073", "downgrade")

        run_revision(session, "0073", "upgrade")

        assert session.execute(
            select(Environment.id, Environment.started_for_person_at)
        ).all() == [(environment.id, None)]
