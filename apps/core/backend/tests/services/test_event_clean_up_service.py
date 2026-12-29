"""Core's own events go by what the apps told Core. When one may go is in pilot-platform's
own suite."""

import threading
import time
from collections.abc import Callable, Iterator
from datetime import timedelta

import pytest
from pilot_core_client.core import Core
from sqlalchemy import func, select, update

from app.database import scoped_session
from app.models import EVENTS
from app.services import health_service
from app.services.core_telling import CoreTelling
from tests.support.clock import clock_by_hand
from tests.support.people import a_person
from tests.support.signing_core import PROJECTS, SigningCore

AN_HOUR_AND_MORE = 3700.0


@pytest.fixture
def core(committed_core: SigningCore) -> SigningCore:
    """With an event of two hours ago, and one of just now."""
    for handle, slot in (("ada", 1), ("ben", 2)):
        with scoped_session(committed_core.container):
            committed_core.container.people_service().make(a_person(handle, slot))
    events = EVENTS.table
    with scoped_session(committed_core.container) as session:
        session.execute(
            update(events)
            .where(events.c.id == 1)
            .values(saved_at=func.now() - timedelta(hours=2))
        )
    return committed_core


@pytest.fixture
def core_tells(core: SigningCore) -> Iterator[Callable[[float], None]]:
    """Has Core tell of itself, once it has been without trouble for so long."""
    container = core.container
    health = container.health_service()
    telling: CoreTelling = container.core_telling()

    with clock_by_hand(health_service) as move_on:
        health.report_problem("the start", "it is just now")
        health.end_problem("the start")

        def tell(seconds: float) -> None:
            move_on(seconds)
            telling.tell()

        yield tell


@pytest.fixture
def projects_tells(core: SigningCore) -> Callable[[float], None]:
    """Has Projects tell of itself, by its own client."""
    return lambda seconds: Core(core.url).tell(
        "projects", seconds, core.services_token(client=PROJECTS)
    )


def _events(core: SigningCore) -> list[int]:
    with scoped_session(core.container) as session:
        events = EVENTS.table.c
        return list(session.scalars(select(events.id).order_by(events.id)))


def _clean_up(core: SigningCore) -> None:
    core.container.event_clean_up_service()._clean_up.clean_up()


def test_the_old_ones_go_once_every_app_has_been_without_trouble_for_an_hour(
    core: SigningCore,
    core_tells: Callable[[float], None],
    projects_tells: Callable[[float], None],
) -> None:
    _clean_up(core)
    assert _events(core) == [1, 2]

    core_tells(AN_HOUR_AND_MORE)
    # Projects never told anything.
    _clean_up(core)
    assert _events(core) == [1, 2]

    projects_tells(60)
    # It had trouble a minute ago.
    _clean_up(core)
    assert _events(core) == [1, 2]

    projects_tells(AN_HOUR_AND_MORE)
    _clean_up(core)
    assert _events(core) == [2]


def test_none_goes_where_core_itself_had_trouble(
    core: SigningCore,
    core_tells: Callable[[float], None],
    projects_tells: Callable[[float], None],
) -> None:
    projects_tells(AN_HOUR_AND_MORE)
    core_tells(60)

    _clean_up(core)

    assert _events(core) == [1, 2]


def test_it_runs_from_its_start_until_core_begins_to_stop(
    core: SigningCore,
    core_tells: Callable[[float], None],
    projects_tells: Callable[[float], None],
) -> None:
    core_tells(AN_HOUR_AND_MORE)
    projects_tells(AN_HOUR_AND_MORE)

    core.container.event_clean_up_service().start()

    deadline = time.perf_counter() + 30
    while _events(core) != [2]:
        assert time.perf_counter() < deadline
        time.sleep(0.01)
    core.container.lifecycle_coordinator().shutdown()
    assert "event-clean-up" not in {each.name for each in threading.enumerate()}
