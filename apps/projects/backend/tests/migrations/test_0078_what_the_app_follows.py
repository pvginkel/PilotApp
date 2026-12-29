"""Revision 0078: what the app follows, over a database as revision 0077 leaves it; and
whom the revisions, all of them, make."""

from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import func, inspect, select
from sqlalchemy.orm import Session as DbSession

from app.extensions import db as app_db
from app.models import FOLLOWED_APPS, User
from app.services.test_data_service import PILOT
from tests.conftest_infrastructure import RunDatabases
from tests.support.people import in_the_copy
from tests.support.revisions import run_revision


class TestRevision0078:
    def test_its_upgrade_makes_the_librarys_table_and_leaves_the_users_alone(
        self, session: DbSession, person: User
    ) -> None:
        """As on the two stages, whose Pilot is from the first revision of then."""
        had = in_the_copy(session)
        run_revision(session, "0078", "downgrade")
        assert "followed_apps" not in inspect(session.connection()).get_table_names()

        run_revision(session, "0078", "upgrade")

        context = MigrationContext.configure(session.connection())
        assert compare_metadata(context, app_db.metadata) == []
        assert (
            session.scalar(select(func.count()).select_from(FOLLOWED_APPS.table)) == 0
        )
        assert in_the_copy(session) == had
        assert had["agent"].id == PILOT.id


def test_a_deploy_leaves_nobody_in_a_new_database(run_databases: RunDatabases) -> None:
    """Everybody comes from Core, Pilot itself among them."""
    assert run_databases.of_a_deploy == set()
