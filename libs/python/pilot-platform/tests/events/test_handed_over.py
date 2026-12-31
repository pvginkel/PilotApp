"""An app follows a part of itself: it is handed the stream in place of an address, and
reads it on the thread that it follows on."""

import itertools
import threading
import time
from collections.abc import Callable, Iterator
from typing import Any

import pytest
from sqlalchemy import URL, Engine, create_engine, event

from pilot_platform.events import following
from pilot_platform.events.saved import Events
from pilot_platform.events.stream import (
    EventStream,
    NeverGivenOutError,
    read_as_it_stands,
)
from tests import databases
from tests.conftest import Model
from tests.following import SIGN_OF_LIFE, serving, until
from tests.sides import (
    CONNECTION,
    EVENT,
    THE_WHOLE,
    BoardByTheStream,
    BoardModel,
    Lamps,
    stuck_seconds,
)

NewBoard = Callable[..., BoardByTheStream]


@pytest.fixture
def new_board(boards_engine: Engine) -> Iterator[NewBoard]:
    boards = []

    def new_board(stream: EventStream, **how: object) -> BoardByTheStream:
        boards.append(BoardByTheStream(boards_engine, stream, **how))
        return boards[-1]

    yield new_board
    for board in boards:
        board.behind_an_act = lambda: None
        board.stop()


@pytest.fixture
def quiet(engine: Engine, events: Events) -> EventStream:
    """A stream that looks for events once a minute, and says nothing in between."""
    return EventStream(
        engine,
        events,
        everything=lambda _: [],
        look_every=60,
        sign_of_life_after=60,
    )


class TestTheStream:
    def test_it_has_the_lines_that_it_has_over_http(self, lamps: Lamps) -> None:
        name = "Zoë\nof the hall\r\n\u2028"
        lamps.turn(name, "lit")
        # Up to the number that ends everything.
        answer = lamps.stream.answer(None).iter_encoded()
        over_http = b"".join(itertools.islice(answer, 3)).decode().splitlines()

        with lamps.stream.opened(None) as opened:
            here = list(itertools.islice(opened.lines, len(over_http)))

        assert here == over_http
        assert here[-2:] == ["id: 1", ""]
        given = read_as_it_stands(iter(here))
        assert given is not None
        assert given[1][0].data == {"name": name, "state": "lit"}

    def test_a_number_that_was_never_given_out(self, quiet: EventStream) -> None:
        with pytest.raises(NeverGivenOutError) as refused, quiet.opened(1):
            pass
        assert refused.value.number == 1

    def test_every_one_ends_with_the_app_and_one_that_opens_then_too(
        self, quiet: EventStream
    ) -> None:
        read: list[list[str]] = []

        def read_it() -> None:
            with quiet.opened(0) as opened:
                read.append(list(opened.lines))

        readers = [threading.Thread(target=read_it) for _ in range(2)]
        for reader in readers:
            reader.start()
        until(lambda: len(quiet._read_here) == 2)

        quiet.end()

        for reader in readers:
            reader.join(5)
        read_it()
        assert read == [[":", ""]] * 3
        assert quiet._read_here == set()

    def test_the_end_of_one_leaves_the_others_open(
        self, engine: Engine, events: Events, lamps: Lamps, new_board: NewBoard
    ) -> None:
        stream = EventStream(
            engine,
            events,
            everything=lambda _: [],
            look_every=0.02,
            sign_of_life_after=0.05,
        )
        with serving(stream) as site, site.follow() as follower:
            assert follower.next() == SIGN_OF_LIFE
            board = new_board(stream)
            other = new_board(stream)
            board.start()
            until(lambda: board.is_at(0))
            other.start()

            board.stop()

            lamps.turn("hall", "lit")
            assert follower.next_event().id == 1
            until(lambda: other.is_at(1))


class TestTheConnection:
    @pytest.fixture
    def one(self) -> Iterator[Engine]:
        """An app with both sides in its database, and one connection for all of it. A
        thread that took a second one would wait for it, and fail."""
        with databases.of_a_run() as url:
            both = databases.as_behind_the_pooler(url)
            Model.metadata.create_all(both)
            BoardModel.metadata.create_all(both)
            one = _with_one_connection(url)
            yield one
            one.dispose()

    def test_it_is_given_back_before_the_follower_takes_one(
        self, one: Engine, events: Events
    ) -> None:
        lamps = Lamps(one, events)
        lamps.turn("hall", "lit")
        lamps.turn("attic", "lit")
        board = BoardByTheStream(one, lamps.stream)
        board.cannot.add("stairs")
        board.start()
        until(lambda: board.is_at(2))

        lamps.turn("hall", "off")
        lamps.turn("stairs", "lit")
        until(lambda: EVENT in board.problems)
        board.cannot.clear()
        until(lambda: board.is_at(4))

        assert board.acts == [THE_WHOLE, "hall off", "stairs lit"]
        assert board.reported == [EVENT]
        board.stop()
        lamps.stop()


def _with_one_connection(url: URL) -> Engine:
    return create_engine(url, pool_size=1, max_overflow=0, pool_timeout=3)


class TestWhatGoesWrong:
    def test_a_stream_that_ends_is_a_lost_connection(
        self, lamps: Lamps, new_board: NewBoard
    ) -> None:
        board = new_board(lamps.stream)
        board.start()
        until(lambda: board.is_at(0))

        lamps.stream.end()

        until(lambda: CONNECTION in board.problems)
        assert board.problems == {
            CONNECTION: "The stream of lamps is not open: _NotOpenError: it ended"
        }
        assert stuck_seconds() == 0

    def test_so_is_one_that_ends_as_everything_is_given(
        self, lamps: Lamps, new_board: NewBoard
    ) -> None:
        lamps.turn("hall", "lit")
        lamps.behind_the_whole = lamps.stream.end
        board = new_board(lamps.stream)
        board.start()

        until(lambda: CONNECTION in board.problems)
        assert board.problems[CONNECTION] == (
            "The stream of lamps is not open: _NotOpenError: it ended before everything"
            " was given"
        )
        assert (board.last_event, board.lamps) == (None, {})

    def test_so_is_one_that_cannot_look_and_it_goes_on_once_it_can(
        self, engine: Engine, lamps: Lamps, new_board: NewBoard
    ) -> None:
        board = new_board(lamps.stream)
        board.start()
        until(lambda: board.is_at(0))

        def fail(*_: Any) -> None:
            raise ConnectionError("the database is away")

        event.listen(engine, "before_cursor_execute", fail)
        until(lambda: CONNECTION in board.problems)
        assert board.problems[CONNECTION] == (
            "The stream of lamps is not open: ConnectionError: the database is away"
        )
        event.remove(engine, "before_cursor_execute", fail)
        lamps.turn("hall", "lit")

        until(lambda: board.is_at(1))
        until(lambda: board.problems == {})
        assert board.acts == [THE_WHOLE, "hall lit"]

    def test_an_event_that_it_cannot_handle_is_tried_until_it_works(
        self, lamps: Lamps, new_board: NewBoard
    ) -> None:
        board = new_board(lamps.stream)
        board.cannot.add("attic")
        board.start()
        until(lambda: board.is_at(0))
        for name in ("hall", "attic", "stairs"):
            lamps.turn(name, "lit")

        until(lambda: EVENT in board.problems)
        assert board.problems == {
            EVENT: "Event 2 of lamps, lamp_turned, can't be handled: CannotError: "
            "no room for attic"
        }
        assert (stuck_seconds() or 0) > 0
        assert board.acts == [THE_WHOLE, "hall lit"]

        board.cannot.clear()
        until(lambda: board.is_at(3))
        until(lambda: board.problems == {})
        assert board.acts == [THE_WHOLE, "hall lit", "attic lit", "stairs lit"]
        assert board.reported == [EVENT]
        assert stuck_seconds() == 0

    def test_the_pauses_grow_to_half_a_minute(
        self, lamps: Lamps, new_board: NewBoard, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        waited: list[float] = []
        board = new_board(
            lamps.stream,
            first_pause=following.FIRST_PAUSE_SECONDS,
            longest_pause=following.LONGEST_PAUSE_SECONDS,
        )

        def wait(seconds: float) -> bool:
            waited.append(seconds)
            if len(waited) == 7:
                board.follower.close()
            return False

        monkeypatch.setattr(board.follower._closed, "wait", wait)
        # Its app has begun to stop, and gives nothing any more.
        lamps.stream.end()

        board.follower.run()

        assert waited == [1, 2, 4, 8, 16, 30, 30]


class TestItsEnd:
    def test_it_ends_at_once_where_it_waits_for_an_event(
        self, quiet: EventStream, new_board: NewBoard
    ) -> None:
        board = new_board(quiet)
        board.start()
        until(lambda: board.is_at(0))
        until(lambda: board.follower._end_the_read is not None)
        began = time.monotonic()

        board.stop()

        assert time.monotonic() - began < 3
        # The end of the app is no problem of its.
        assert board.reported == []
        assert quiet._read_here == set()

    def test_it_ends_where_it_is_closed_as_the_stream_opens(
        self, engine: Engine, events: Events, new_board: NewBoard
    ) -> None:
        def everything(_: object) -> list[tuple[str, dict[str, Any]]]:
            board.follower.close()
            return []

        stream = EventStream(engine, events, everything=everything, look_every=60)
        board = new_board(stream)

        board.follower.run()

        assert board.last_event is None
        assert board.reported == []
