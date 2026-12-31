"""Agents' tables stand in a schema of their own, `agents`, in a database that the
revisions made: no key leads from one side to the other, and a database that is made anew
has it anew."""

from collections.abc import Iterator

import pytest
from flask import Flask
from sqlalchemy import inspect, text
from sqlalchemy.orm import Session

from app.agents.models import EVENTS
from app.app_config import AppSettings
from app.config import Settings
from app.database import (
    drop_all_tables,
    get_pending_migrations,
    scoped_session,
    upgrade_database,
)
from app.extensions import db
from app.utils.pool_guard import PoolGuard
from app.utils.statement_cap import StatementCap
from tests.conftest_infrastructure import RunDatabases, _app_on


def _keys_across(session: Session) -> list[str]:
    """Each foreign key between two schemas."""
    return list(
        session.scalars(
            text(
                "SELECT k.conrelid::regclass || ' -> ' || k.confrelid::regclass"
                " FROM pg_constraint k"
                " JOIN pg_class one ON one.oid = k.conrelid"
                " JOIN pg_class other ON other.oid = k.confrelid"
                " WHERE k.contype = 'f' AND one.relnamespace <> other.relnamespace"
            )
        )
    )


def test_no_key_leads_from_one_side_to_the_other(session: Session) -> None:
    assert _keys_across(session) == []

    session.execute(
        text(
            "ALTER TABLE agents.app_events"
            " ADD FOREIGN KEY (kind) REFERENCES users (handle)"
        )
    )
    assert _keys_across(session) == ["agents.app_events -> users"]


class TestADatabaseMadeAnew:
    @pytest.fixture
    def app_of_its_own(
        self,
        run_databases: RunDatabases,
        test_settings: Settings,
        test_app_settings: AppSettings,
        pool_guard: PoolGuard,
        statement_cap: StatementCap,
    ) -> Iterator[Flask]:
        """On a database that this drops, tables and all."""
        url = run_databases.clone()
        try:
            with _app_on(url, test_settings, test_app_settings) as app:
                yield app
        finally:
            run_databases.drop(url)
            # An upgrade holds a connection beside those of what it calls, and what
            # SQLAlchemy asks to find the tables is long.
            pool_guard.drain()
            statement_cap.drain()

    def test_has_the_schema_anew_and_upgrades_again(
        self, app_of_its_own: Flask
    ) -> None:
        """As `upgrade-db --recreate` and the loading of the seeds make it."""
        with scoped_session(app_of_its_own.container) as session:
            EVENTS.save(session, "tree_felled", {"tree": "oak"})

        with app_of_its_own.app_context():
            assert upgrade_database(recreate=True)
            assert get_pending_migrations() == []
            assert upgrade_database() == []

        with scoped_session(app_of_its_own.container) as session:
            assert session.execute(EVENTS.table.select()).all() == []

    def test_has_nothing_of_the_schema_in_between(self, app_of_its_own: Flask) -> None:
        with app_of_its_own.app_context():
            drop_all_tables()

            schemas = inspect(db.engine)
            assert "agents" not in schemas.get_schema_names()
            assert schemas.get_table_names() == []
