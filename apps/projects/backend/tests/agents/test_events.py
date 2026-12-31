"""Agents' old events go by what each app last told Core of itself. When one may go is in
pilot-platform's own suite."""

from collections.abc import Iterator

import pytest
from pilot_core_client.errors import UnavailableError
from sqlalchemy import create_engine, func, select, text, update
from sqlalchemy.pool import NullPool

from app.agents.events import EVENT_CLEAN_UP
from app.agents.models import EVENTS
from app.database import scoped_session
from app.services.container import ServiceContainer
from tests.support.app_runs import AppRuns
from tests.support.core import OwnCore, as_the_app_of
from tests.support.supervisor import reconciled, wait_until

EVENT = EVENTS.table.c

AN_HOUR_AND_MORE = 3700


def _save_an_old_event_and_a_new_one(container: ServiceContainer) -> None:
    with scoped_session(container) as session:
        EVENTS.save(session, "tree_felled", {"tree": "oak"})
        EVENTS.save(session, "tree_felled", {"tree": "ash"})
        session.execute(
            update(EVENTS.table)
            .where(EVENT.id == 1)
            .values(saved_at=func.now() - text("interval '2 hours'"))
        )


def _left(container: ServiceContainer) -> list[int]:
    with scoped_session(container) as session:
        return list(session.scalars(select(EVENT.id).order_by(EVENT.id)))


class ToldCore:
    """A Core, with what the apps told it as the test has it."""

    def __init__(self, own_core: OwnCore) -> None:
        self.url = own_core.url
        database = own_core.database()
        own_core.start(database)
        self._engine = create_engine(database, poolclass=NullPool)

    def was_told(self, app: str, without_trouble: int) -> None:
        with self._engine.begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO apps VALUES (:app, :seconds, now())"
                    " ON CONFLICT (name) DO UPDATE"
                    " SET without_trouble_seconds = :seconds, told_at = now()"
                ),
                {"app": app, "seconds": without_trouble},
            )


@pytest.fixture
def told_core(own_core: OwnCore) -> Iterator[ToldCore]:
    yield ToldCore(own_core)


def test_the_old_ones_go_once_every_app_has_been_without_trouble_for_an_hour(
    app_runs: AppRuns, told_core: ToldCore
) -> None:
    """The app does it by itself, from its start on."""
    container = app_runs.start(**as_the_app_of(told_core.url)).container
    _save_an_old_event_and_a_new_one(container)
    clean_up = container.agents_event_clean_up()._clean_up

    told_core.was_told("core", AN_HOUR_AND_MORE)
    # Projects never told anything.
    clean_up.clean_up()
    assert _left(container) == [1, 2]

    told_core.was_told("projects", 60)
    # It had trouble a minute ago.
    clean_up.clean_up()
    assert _left(container) == [1, 2]
    app_runs.end()

    told_core.was_told("projects", AN_HOUR_AND_MORE)
    container = app_runs.start(**as_the_app_of(told_core.url)).container

    wait_until(lambda: _left(container) == [2], "the clean-up")


def test_none_goes_where_core_doesnt_answer(
    app_runs: AppRuns, own_core: OwnCore
) -> None:
    container = app_runs.start(**as_the_app_of(own_core.url)).container
    _save_an_old_event_and_a_new_one(container)

    with pytest.raises(UnavailableError):
        container.agents_event_clean_up()._clean_up.clean_up()

    assert _left(container) == [1, 2]


def test_none_goes_where_there_is_no_core(app_runs: AppRuns) -> None:
    container = app_runs.start().container
    _save_an_old_event_and_a_new_one(container)

    reconciled(container.supervisor())

    assert EVENT_CLEAN_UP not in container.supervisor()._jobs
    assert _left(container) == [1, 2]
