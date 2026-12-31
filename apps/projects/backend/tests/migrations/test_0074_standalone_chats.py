"""Revision 0074: Chat's chats on no project, and every Environment's
repository (DB decisions 93 to 95), over a record as revision 0073 leaves it:
its downgrade builds 0073's schema in the test's transaction, once revision
0080's has built the check on the use it drops, and its upgrade backfills
nothing."""

from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import inspect, select, text
from sqlalchemy.orm import Session as DbSession

from app.extensions import db as app_db
from app.models import Environment, Project
from app.models import Session as AgentSession
from tests.support.environments import reported_environment
from tests.support.revisions import run_revision


class TestRevision0074:
    def test_its_downgrade_takes_chats_tables_and_its_upgrade_adds_them(
        self, session: DbSession
    ) -> None:
        run_revision(session, "0080", "downgrade")
        run_revision(session, "0074", "downgrade")

        tables = set(inspect(session.connection()).get_table_names())
        assert {
            "standalone_chats",
            "standalone_chat_runs",
            "standalone_chat_reads",
        }.isdisjoint(tables)
        assert (
            session.scalar(
                text("SELECT count(*) FROM session_kinds WHERE code = 'standalone'")
            )
            == 0
        )

        run_revision(session, "0074", "upgrade")
        run_revision(session, "0080", "upgrade")

        context = MigrationContext.configure(session.connection())
        assert compare_metadata(context, app_db.metadata) == []

    def test_every_session_keeps_its_project(
        self, session: DbSession, project_session: AgentSession, project: Project
    ) -> None:
        run_revision(session, "0080", "downgrade")
        run_revision(session, "0074", "downgrade")

        run_revision(session, "0074", "upgrade")

        assert session.execute(
            select(AgentSession.id, AgentSession.project_id)
        ).all() == [(project_session.id, project.id)]

    def test_a_reported_repository_waits_for_the_next_report(
        self, session: DbSession
    ) -> None:
        """No row of an environment Pilot did not create has one before the
        upgrade; the fleet consumer's next report fills it."""
        environment = reported_environment(session)
        run_revision(session, "0080", "downgrade")
        run_revision(session, "0074", "downgrade")

        run_revision(session, "0074", "upgrade")

        assert session.execute(select(Environment.id, Environment.repo)).all() == [
            (environment.id, None)
        ]

    def test_its_downgrade_drops_a_reported_repository(
        self, session: DbSession
    ) -> None:
        """Before it, only Pilot's own held a repository (DB 644 as decision
        89 had it)."""
        environment = reported_environment(session)
        environment.repo = "example/Downloads"
        session.flush()

        run_revision(session, "0080", "downgrade")
        run_revision(session, "0074", "downgrade")

        assert (
            session.execute(
                text("SELECT repo FROM environments WHERE id = :id"),
                {"id": environment.id},
            ).scalar_one()
            is None
        )
