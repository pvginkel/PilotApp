"""Everything as it stands: a stream gives it to whoever asks without a number, and an app
that follows begins with it, by the stream's address or with the stream itself."""

import logging
import threading
from collections.abc import Callable, Iterator, Mapping
from itertools import takewhile
from typing import Any

import httpx
import pytest
from sqlalchemy import URL, Engine, create_engine, select, text
from sqlalchemy.orm import Session

from pilot_platform.events import following
from pilot_platform.events.saved import Event, Events
from pilot_platform.events.stream import (
    EventStream,
    read,
    read_as_it_stands,
)
from tests import databases
from tests.conftest import Lamp
from tests.following import serving, until
from tests.sides import (
    CONNECTION,
    EVENT,
    THE_WHOLE,
    WITHOUT_A_NUMBER,
    BoardByTheStream,
    Lamps,
    stuck_seconds,
)

NewBoard = Callable[[], BoardByTheStream]


def _every_lamp(session: Session) -> Iterator[tuple[str, Mapping[str, Any]]]:
    for lamp in session.scalars(select(Lamp).order_by(Lamp.name)):
        yield "lamp_turned", {"name": lamp.name, "state": lamp.state}


class TestTheStream:
    def test_it_gives_marked_events_then_the_number_and_then_each_new_event(
        self, lamps: Lamps, engine: Engine, events: Events
    ) -> None:
        lamps.turn("hall", "lit")
        lamps.turn("hall", "off")
        lamps.turn("attic", "lit")
        stream = EventStream(engine, events, everything=_every_lamp, look_every=0.02)
        with (
            serving(stream) as site,
            httpx.stream("GET", site.url, timeout=10) as answer,
        ):
            assert answer.headers["Content-Type"].startswith("text/event-stream")
            lines = answer.iter_lines()

            def frame() -> list[str]:
                return list(takewhile(bool, lines))

            assert frame() == [":"]
            assert frame() == [
                "as_it_stands: 3",
                "event: lamp_turned",
                'data: {"name": "attic", "state": "lit"}',
            ]
            assert frame() == [
                "as_it_stands: 3",
                "event: lamp_turned",
                'data: {"name": "hall", "state": "off"}',
            ]
            assert frame() == ["id: 3"]

            lamps.turn("hall", "lit")
            assert frame() == [
                "id: 4",
                "event: lamp_turned",
                'data: {"name": "hall", "state": "lit"}',
            ]

    def test_where_there_is_nothing_it_gives_the_number_alone(
        self, engine: Engine, events: Events
    ) -> None:
        stream = EventStream(engine, events, everything=_every_lamp)
        with stream.opened(None) as opened:
            assert read_as_it_stands(opened.lines) == (0, [])

    def test_its_number_does_not_claim_what_changed_as_it_was_read(
        self, lamps: Lamps, engine: Engine, events: Events
    ) -> None:
        lamps.turn("hall", "off")

        def meanwhile(session: Session) -> list[tuple[str, Mapping[str, Any]]]:
            lamps.turn("hall", "lit")
            return list(_every_lamp(session))

        stream = EventStream(engine, events, everything=meanwhile)
        with stream.opened(None) as opened:
            lit = {"name": "hall", "state": "lit"}
            assert read_as_it_stands(opened.lines) == (
                1,
                [Event(1, "lamp_turned", lit, as_it_stands=True)],
            )
            # It has the change already, and tells of it once more.
            assert next(read(opened.lines)) == Event(2, "lamp_turned", lit)

    def test_nothing_of_it_is_marked_as_an_event_that_has_happened(
        self, lamps: Lamps, engine: Engine, events: Events
    ) -> None:
        lamps.turn("hall", "lit")
        stream = EventStream(engine, events, everything=_every_lamp)
        with stream.opened(None) as opened:
            lamps.turn("hall", "off")
            assert next(read(opened.lines)).id == 2

    def test_it_holds_no_connection_as_it_gives_it(
        self, database: URL, lamps: Lamps, events: Events
    ) -> None:
        lamps.turn("hall", "lit")
        one = create_engine(database, pool_size=1, max_overflow=0, pool_timeout=5)
        stream = EventStream(one, events, everything=_every_lamp)
        with stream.opened(None) as opened:
            for line in opened.lines:
                with one.connect() as connection:
                    assert connection.scalar(text("SELECT 1")) == 1
                if line == "id: 1":
                    break
        one.dispose()

    def test_it_breaks_off_where_the_app_stops(
        self, lamps: Lamps, engine: Engine, events: Events
    ) -> None:
        lamps.turn("hall", "lit")
        lamps.turn("attic", "lit")
        stream = EventStream(engine, events, everything=_every_lamp)
        said = stream.answer(None).iter_encoded()
        assert next(said) == b":\n\n"
        assert next(said).startswith(b"as_it_stands: 2\n")

        stream.end()

        assert list(said) == []

    def test_an_app_that_does_not_say_what_there_is_gives_none(
        self, engine: Engine, events: Events
    ) -> None:
        with pytest.raises(ValueError, match="Nothing says what there is"):
            EventStream(engine, events).answer(None)


class TestReadingIt:
    ONE = 'as_it_stands: 7\nevent: lamp_turned\ndata: {"name": "a: b"}\n\n'

    def test_it_is_whole_with_its_number_and_leaves_the_lines_behind_it(self) -> None:
        # As a newer app can write it, too.
        said = f":\n\nretry: 5\n\n{self.ONE}kind: whole\nid: 7\n\nid: 8\nevent: a\ndata: {{}}\n\n"
        lines = iter(said.splitlines())

        assert read_as_it_stands(lines) == (
            7,
            [Event(7, "lamp_turned", {"name": "a: b"}, as_it_stands=True)],
        )
        assert list(read(lines)) == [Event(8, "a", {})]

    @pytest.mark.parametrize("left", ["", "id: 7\n"])
    def test_one_that_breaks_off_is_none(self, left: str) -> None:
        assert read_as_it_stands(iter(f"{self.ONE}{left}".splitlines())) is None


@pytest.fixture(params=["by its address", "handed over"])
def new_board(
    request: pytest.FixtureRequest, boards_engine: Engine, lamps: Lamps
) -> Iterator[NewBoard]:
    """A process of the board, which the test starts and its end stops. It follows the
    stream that the lamps have by then."""
    boards = []

    def new_board() -> BoardByTheStream:
        handed_over = request.param == "handed over"
        source = lamps.stream if handed_over else f"{lamps.address}/events"
        boards.append(BoardByTheStream(boards_engine, source))
        return boards[-1]

    yield new_board
    for board in boards:
        board.behind_an_act = lambda: None
        board.stop()


class TestAnAppThatBeginsWithIt:
    def test_it_takes_everything_and_then_each_event_behind_it(
        self, lamps: Lamps, new_board: NewBoard
    ) -> None:
        lamps.turn("hall", "lit")
        lamps.turn("attic", "off")

        board = new_board()
        board.start()
        until(lambda: board.is_at(2))
        assert board.lamps == {"hall": "lit", "attic": "off"}
        assert board.as_of == {"hall": 2, "attic": 2}

        lamps.turn("attic", "lit")
        until(lambda: board.is_at(3))
        assert board.lamps == {"hall": "lit", "attic": "lit"}
        # Each comes with its number.
        assert board.as_of == {"hall": 2, "attic": 3}
        # It can tell what has happened from what is so now.
        assert board.acts == [THE_WHOLE, "attic lit"]
        assert board.reported == []

    def test_what_changes_as_it_is_given_is_not_lost(
        self, lamps: Lamps, new_board: NewBoard
    ) -> None:
        lamps.turn("hall", "off")
        behind = iter([lambda: lamps.turn("hall", "lit")])
        lamps.behind_the_whole = lambda: next(behind, lambda: None)()

        board = new_board()
        board.start()

        until(lambda: board.is_at(2))
        assert board.acts == [THE_WHOLE, "hall lit"]
        assert board.lamps == {"hall": "lit"}

    def test_where_there_is_nothing_yet(
        self, lamps: Lamps, new_board: NewBoard
    ) -> None:
        board = new_board()
        board.start()
        until(lambda: board.is_at(0))

        lamps.turn("hall", "lit")
        until(lambda: board.is_at(1))
        assert board.acts == [THE_WHOLE, "hall lit"]

    def test_again_it_goes_on_from_its_number(
        self, lamps: Lamps, new_board: NewBoard
    ) -> None:
        board = new_board()
        board.start()
        until(lambda: board.is_at(0))
        board.stop()
        lamps.turn("hall", "lit")
        lamps.turn("hall", "off")

        board = new_board()
        board.start()

        until(lambda: board.is_at(2))
        assert board.acts == [THE_WHOLE, "hall lit", "hall off"]

    def test_a_number_that_was_never_given_out_has_it_begin_so_again(
        self, lamps: Lamps, new_board: NewBoard
    ) -> None:
        board = new_board()
        board.start()
        until(lambda: board.is_at(0))
        for name in ("hall", "attic", "stairs"):
            lamps.turn(name, "lit")
        until(lambda: board.is_at(3))
        board.stop()
        lamps.is_made_anew()
        lamps.turn("porch", "lit")

        board = new_board()
        board.start()

        until(lambda: board.is_at(1))
        # It is told of all that there is, so it knows what is there no more.
        assert board.lamps == {"porch": "lit"}
        lamps.turn("porch", "off")
        until(lambda: board.is_at(2))
        assert board.acts[-2:] == [THE_WHOLE, "porch off"]
        assert board.reported == []

    def test_one_that_cannot_be_taken_is_asked_for_anew_until_it_can(
        self, lamps: Lamps, new_board: NewBoard
    ) -> None:
        asked = 0

        def count() -> None:
            nonlocal asked
            asked += 1

        lamps.behind_the_whole = count
        lamps.turn("hall", "lit")
        board = new_board()
        board.cannot.add(THE_WHOLE)
        board.start()

        until(lambda: asked > 2)
        assert board.problems == {
            EVENT: "The whole of lamps can't be taken: CannotError: no room for the"
            " whole"
        }
        assert (stuck_seconds() or 0) > 0
        # Nothing of it is saved.
        assert (board.last_event, board.lamps, board.acts) == (None, {}, [])

        # It is another one by then. The next one to be counted can have been read before
        # that, and the one behind it can't.
        lamps.turn("hall", "off")
        asked_by_then = asked
        until(lambda: asked > asked_by_then + 1)
        board.cannot.clear()

        until(lambda: board.is_at(2))
        until(lambda: board.problems == {})
        assert board.lamps == {"hall": "off"}
        assert board.acts == [THE_WHOLE]
        assert board.reported == [EVENT]
        assert stuck_seconds() == 0
        # The same stream goes on.
        lamps.turn("hall", "lit")
        until(lambda: board.is_at(3))

    def test_where_two_processes_of_the_app_begin_one_takes_it(
        self,
        lamps: Lamps,
        new_board: NewBoard,
        boards_engine: Engine,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        caplog.set_level(logging.INFO, following.__name__)
        lamps.turn("hall", "lit")
        first, second = new_board(), new_board()
        go_on = threading.Event()

        def hold_up() -> None:
            go_on.wait(15)

        first.behind_an_act = second.behind_an_act = hold_up
        first.start()
        second.start()
        databases.until_one_waits_for_a_row(boards_engine)
        go_on.set()

        # Each goes on behind it.
        until(lambda: caplog.messages.count("Following lamps from event 1 on") == 2)
        lamps.turn("hall", "off")
        until(lambda: first.is_at(2))
        assert first.acts == [THE_WHOLE, "hall off"]
        assert first.reported == second.reported == []

    def test_the_process_that_did_not_take_it_goes_on_from_what_the_other_one_took(
        self, lamps: Lamps, new_board: NewBoard, boards_engine: Engine
    ) -> None:
        first, second = new_board(), new_board()
        took_it, go_on = threading.Event(), threading.Event()

        def hold_up() -> None:
            took_it.set()
            go_on.wait(15)

        first.behind_an_act = hold_up
        first.start()
        assert took_it.wait(15)
        # The second one is given a later whole than the first one took.
        lamps.turn("hall", "lit")
        second.start()
        databases.until_one_waits_for_a_row(boards_engine)
        first.follower.close()
        go_on.set()
        first.stop()

        until(lambda: second.is_at(1))
        assert second.acts == [THE_WHOLE, "hall lit"]


class TestAnAppWhoseStreamBreaksOffHalfway:
    def test_it_saves_nothing_of_it_and_asks_anew(
        self, boards_engine: Engine, lamps: Lamps
    ) -> None:
        lamps.turn("hall", "lit")
        lamps.turn("attic", "lit")
        lamps.breaks_off = True
        board = BoardByTheStream(boards_engine, f"{lamps.address}/events")
        board.start()

        until(lambda: lamps.asked.count(WITHOUT_A_NUMBER) > 3)
        assert board.problems == {
            CONNECTION: "The stream of lamps is not open: _NotOpenError: it ended"
            " before everything was given"
        }
        assert (board.last_event, board.lamps, board.acts) == (None, {}, [])
        # The app isn't stuck.
        assert stuck_seconds() == 0

        lamps.breaks_off = False
        until(lambda: board.is_at(2))
        assert board.lamps == {"hall": "lit", "attic": "lit"}
        assert board.acts == [THE_WHOLE]
        until(lambda: board.problems == {})
        assert board.reported == [CONNECTION]
        # Everything and the events behind it are one stream.
        assert set(lamps.asked) == {WITHOUT_A_NUMBER}
        board.stop()
