"""This app follows Agents, whose side is a part of it: it does what it is to do about
each event once, also where it ends between the event and that, and says what goes wrong
in its health. The apps are whole ones, with no controller and no Core."""

import threading
from collections.abc import Callable
from types import SimpleNamespace
from typing import Any

import pytest
from dependency_injector import providers
from pilot_platform.events.following import STUCK_EVENT_SECONDS
from pilot_platform.events.saved import Event
from pilot_platform.events.stream import EventStream, read
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.agents.models import EVENTS
from app.database import scoped_session
from app.models import FOLLOWED_APPS
from app.services.container import ServiceContainer
from tests.support.app_runs import AppRun, AppRuns
from tests.support.locks import in_thread
from tests.support.supervisor import listening, metric_value, wait_until

FELLED = "tree_felled"

pytestmark = pytest.mark.usefixtures("ample_checks")


def _note(session: Session, event: Event) -> None:
    """What the app does about an event here: it writes it down, in a table that has room
    for the same one twice."""
    session.execute(
        text("INSERT INTO felled VALUES (:tree, :id, :as_it_stands)"),
        {**event.data, "id": event.id, "as_it_stands": event.as_it_stands},
    )


class Forest:
    """The apps of a test, each of which writes down which trees Agents says are
    felled."""

    def __init__(self, app_runs: AppRuns) -> None:
        self._app_runs = app_runs
        self.handle: Callable[[Session, Event], None] = _note
        self.standing: list[tuple[str, dict[str, Any]]] = []
        """What Agents gives as it stands."""

    def start(self) -> AppRun:
        return self._app_runs.start(plug_in=self._plug_in)

    def _plug_in(self, container: ServiceContainer) -> None:
        with scoped_session(container) as session:
            session.execute(
                text(
                    "CREATE TABLE IF NOT EXISTS felled"
                    " (tree text, number bigint, as_it_stands boolean)"
                )
            )
        container.agents_following.add_kwargs(
            handle={FELLED: lambda session, event: self.handle(session, event)},
            first_pause=0.05,
            longest_pause=0.2,
        )
        if self.standing:
            stream = EventStream(
                container.engine(), EVENTS, everything=lambda session: self.standing
            )
            container.agents_event_stream.override(
                providers.Object(SimpleNamespace(stream=stream))
            )


@pytest.fixture
def forest(app_runs: AppRuns) -> Forest:
    return Forest(app_runs)


def _fell(run: AppRun, tree: str) -> None:
    with scoped_session(run.container) as session:
        EVENTS.save(session, FELLED, {"tree": tree})


def _felled(run: AppRun) -> list[tuple[str, int, bool]]:
    with scoped_session(run.container) as session:
        return [
            tuple(row)
            for row in session.execute(text("SELECT * FROM felled ORDER BY number"))
        ]


def _last_event(run: AppRun) -> int | None:
    followed = FOLLOWED_APPS.table.c
    with scoped_session(run.container) as session:
        return session.scalar(
            select(followed.last_event).where(followed.name == "agents")
        )


def _problems(run: AppRun) -> dict[str, str]:
    """What it says of itself, still ready whatever that is."""
    answer = run.app.test_client().get("/health/readyz")
    assert answer.status_code == 200
    problems: dict[str, str] = answer.get_json().get("problems", {})
    return problems


class TestHowItFollows:
    def test_it_begins_with_nothing_as_it_stands_and_goes_on_from_there(
        self, forest: Forest
    ) -> None:
        run = forest.start()
        wait_until(lambda: _last_event(run) == 0, "the start")

        _fell(run, "oak")
        _fell(run, "ash")

        wait_until(lambda: _last_event(run) == 2, "both events handled")
        assert _felled(run) == [("oak", 1, False), ("ash", 2, False)]
        assert _problems(run) == {}
        assert metric_value(STUCK_EVENT_SECONDS, follows="agents") == 0

    def test_what_stands_goes_where_the_events_go_and_is_marked(
        self, forest: Forest
    ) -> None:
        forest.standing = [(FELLED, {"tree": "elm"}), ("tree_sold", {"tree": "fir"})]
        run = forest.start()
        wait_until(lambda: _last_event(run) == 0, "the start")

        _fell(run, "oak")

        wait_until(lambda: _last_event(run) == 1, "the event handled")
        assert _felled(run) == [("elm", 0, True), ("oak", 1, False)]


class TestAnAppThatEndsBetweenTheTwo:
    def test_an_event_and_its_handling_handles_it_once_when_it_is_back(
        self, forest: Forest
    ) -> None:
        run = forest.start()
        wait_until(lambda: _last_event(run) == 0, "the start")
        with run.ended(behind="agents.app_events"):
            _fell(run, "oak")

        run = forest.start()

        wait_until(lambda: _last_event(run) == 1, "the event handled")
        _fell(run, "ash")
        wait_until(lambda: _last_event(run) == 2, "the next one handled")
        assert _felled(run) == [("oak", 1, False), ("ash", 2, False)]

    @pytest.mark.parametrize("when", ["before", "behind"])
    def test_so_does_one_that_ends_as_it_handles_it(
        self, forest: Forest, when: str
    ) -> None:
        run = forest.start()
        wait_until(lambda: _last_event(run) == 0, "the start")
        with run.ended(**{when: "followed_apps"}):
            _fell(run, "oak")

        run = forest.start()

        _fell(run, "ash")
        wait_until(lambda: _last_event(run) == 2, "both events handled")
        assert _felled(run) == [("oak", 1, False), ("ash", 2, False)]


class TestWhatGoesWrong:
    def test_an_event_that_cant_be_handled_is_a_problem_until_it_can(
        self, forest: Forest
    ) -> None:
        def refuse(session: Session, event: Event) -> None:
            _note(session, event)
            raise ValueError(f"no saw for {event.data['tree']}")

        run = forest.start()
        wait_until(lambda: _last_event(run) == 0, "the start")
        forest.handle = refuse

        _fell(run, "oak")

        wait_until(lambda: "agents_event" in _problems(run), "a problem")
        said = _problems(run)
        assert said.keys() == {"agents_event"}
        assert "no saw for oak" in said["agents_event"]
        assert metric_value(STUCK_EVENT_SECONDS, follows="agents") > 0
        assert (_last_event(run), _felled(run)) == (0, [])

        forest.handle = _note
        wait_until(lambda: _problems(run) == {}, "well again")
        assert _felled(run) == [("oak", 1, False)]
        assert metric_value(STUCK_EVENT_SECONDS, follows="agents") == 0

    def test_a_stream_that_is_lost_is_a_problem_until_it_is_open_again(
        self, forest: Forest
    ) -> None:
        run = forest.start()
        wait_until(lambda: _last_event(run) == 0, "the start")

        with run.container.engine().begin() as connection:
            connection.execute(text("ALTER SCHEMA agents RENAME TO away"))
        wait_until(lambda: "agents_connection" in _problems(run), "a lost stream")
        assert _problems(run).keys() == {"agents_connection"}

        with run.container.engine().begin() as connection:
            connection.execute(text("ALTER SCHEMA away RENAME TO agents"))
        wait_until(lambda: _problems(run) == {}, "an open stream")
        _fell(run, "oak")
        wait_until(lambda: _last_event(run) == 1, "the event handled")


def test_the_stream_ends_as_the_app_begins_to_stop(forest: Forest) -> None:
    """For whoever reads it, and with no trouble told of."""
    run = forest.start()
    wait_until(lambda: _last_event(run) == 0, "the start")
    opened = threading.Event()

    def reads_on() -> list[Event]:
        with run.container.agents().event_stream.opened(0) as stream:
            opened.set()
            return list(read(stream.lines))

    reader = in_thread(reads_on)
    opened.wait()
    with listening("app.services.health_service") as log:
        run.stop()

    assert reader.result() == []
    assert log.records == []
