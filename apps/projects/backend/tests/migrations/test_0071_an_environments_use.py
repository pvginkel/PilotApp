"""Revision 0071: an Environment's use (DB decision 89; 643, 644), over a
record as revision 0070 leaves it: its downgrade builds 0070's schema in the
test's transaction, once revision 0080's has given the store its use back, and
its upgrade gives every Environment the server created the pool's use and any
other none, the hand-made store's included."""

from datetime import UTC, datetime

from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import inspect, select, text
from sqlalchemy.orm import Session as DbSession

from app.extensions import db as app_db
from app.models import Environment
from app.models.reference import EnvironmentUse
from tests.support.environments import reported_environment
from tests.support.revisions import run_revision

CREATED_AT = datetime(2026, 11, 2, 8, 15, tzinfo=UTC)


class TestRevision0071:
    def test_its_downgrade_takes_the_use_and_its_upgrade_adds_it(
        self, session: DbSession
    ) -> None:
        run_revision(session, "0080", "downgrade")
        run_revision(session, "0071", "downgrade")

        assert "use_code" not in {
            column["name"]
            for column in inspect(session.connection()).get_columns("environments")
        }

        run_revision(session, "0071", "upgrade")
        run_revision(session, "0080", "upgrade")

        context = MigrationContext.configure(session.connection())
        assert compare_metadata(context, app_db.metadata) == []

    def test_the_servers_creates_are_the_pools_and_any_other_has_none(
        self, session: DbSession
    ) -> None:
        """`environment` is a row of the controller's report, Pilot's own none."""
        environment = reported_environment(session)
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
            session.execute(select(Environment.id, Environment.use_code)).all()
        ) == {
            environment.id: None,
            "example-camp-1": EnvironmentUse.POOL,
            "example-gone-1": EnvironmentUse.POOL,
            "operators-env": None,
        }
