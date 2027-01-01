"""Revision 0081: Agents' schema with the table of its events, over a database as
revision 0080 leaves it."""

from sqlalchemy import func, inspect, select
from sqlalchemy.orm import Session as DbSession

from app.agents.models import EVENTS
from tests.support.revisions import run_revision
from tests.support.schema import schema_differences


class TestRevision0081:
    def test_its_upgrade_makes_the_schema_with_the_librarys_table(
        self, session: DbSession
    ) -> None:
        run_revision(session, "0085", "downgrade")
        run_revision(session, "0084", "downgrade")
        run_revision(session, "0083", "downgrade")
        run_revision(session, "0082", "downgrade")
        run_revision(session, "0081", "downgrade")
        assert "agents" not in inspect(session.connection()).get_schema_names()

        run_revision(session, "0081", "upgrade")
        run_revision(session, "0082", "upgrade")
        run_revision(session, "0083", "upgrade")
        run_revision(session, "0084", "upgrade")
        run_revision(session, "0085", "upgrade")

        assert schema_differences(session) == []
        assert session.scalar(select(func.count()).select_from(EVENTS.table)) == 0
        EVENTS.save(session, "tree_felled", {"tree": "oak"})
        assert session.scalar(select(EVENTS.table.c.id)) == 1
