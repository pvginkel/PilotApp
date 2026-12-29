"""An app follows another one's events: two apps made of the library, each with a database
of its own, over HTTP on the server that the apps run on."""

import logging
import multiprocessing
import threading
import time
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from prometheus_client import REGISTRY
from sqlalchemy import URL, Engine, inspect, text

from pilot_platform.events import following
from pilot_platform.events.clean_up import CleanUp, Told
from pilot_platform.events.saved import Events
from tests import databases
from tests.conftest import Transactions
from tests.following import until
from tests.sides import (
    CONNECTION,
    DIED,
    EVENT,
    LAMPS,
    THE_WHOLE,
    Board,
    BoardModel,
    CannotError,
    Lamps,
    follow_and_die,
)

NewBoard = Callable[..., Board]

AS_AN_APP_HAS_THEM = {
    "first_pause": following.FIRST_PAUSE_SECONDS,
    "longest_pause": following.LONGEST_PAUSE_SECONDS,
}
"""The pauses between two tries, which a test's board has shorter."""


@pytest.fixture(scope="module")
def boards_database() -> Iterator[URL]:
    with databases.of_a_run() as url:
        BoardModel.metadata.create_all(databases.as_behind_the_pooler(url))
        yield url


@pytest.fixture
def boards_engine(boards_database: URL) -> Engine:
    engine = databases.as_behind_the_pooler(boards_database)
    with engine.begin() as connection:
        connection.execute(text("SET LOCAL lock_timeout = '10s'"))
        connection.execute(text("TRUNCATE followed_apps, copies, acts"))
    return engine


@pytest.fixture
def lamps(engine: Engine, events: Events) -> Iterator[Lamps]:
    lamps = Lamps(engine, events)
    yield lamps
    lamps.stop()


@pytest.fixture
def new_board(boards_engine: Engine, lamps: Lamps) -> Iterator[NewBoard]:
    """A process of the board, which the test starts and its end stops."""
    boards = []

    def new_board(**how: object) -> Board:
        boards.append(Board(boards_engine, lamps.address, **how))
        return boards[-1]

    yield new_board
    for board in boards:
        board.behind_an_act = lambda: None
        board.stop()


def _stuck_seconds() -> float | None:
    return REGISTRY.get_sample_value("pilot_stuck_event_seconds", {"follows": LAMPS})


def test_the_table_is_as_the_data_model_has_it(boards_engine: Engine) -> None:
    looked = inspect(boards_engine)
    columns = looked.get_columns("followed_apps")

    assert [(each["name"], str(each["type"])) for each in columns] == [
        ("name", "TEXT"),
        ("last_event", "BIGINT"),
    ]
    assert not any(each["nullable"] for each in columns)
    assert looked.get_pk_constraint("followed_apps")["constrained_columns"] == ["name"]


class TestHowItStarts:
    def test_with_the_whole_and_then_with_each_event_behind_it(
        self, lamps: Lamps, new_board: NewBoard
    ) -> None:
        lamps.turn("hall", "lit")
        lamps.turn("attic", "off")

        board = new_board().start()
        until(lambda: board.is_at(2))
        assert board.lamps == {"hall": "lit", "attic": "off"}

        lamps.turn("attic", "lit")
        until(lambda: board.is_at(3))
        assert board.lamps == {"hall": "lit", "attic": "lit"}
        assert board.acts == [THE_WHOLE, "attic lit"]
        assert lamps.asked == ["all", "2"]
        assert board.reported == []

    def test_an_event_that_is_saved_as_the_whole_is_on_its_way_is_not_lost(
        self, lamps: Lamps, new_board: NewBoard
    ) -> None:
        lamps.turn("hall", "lit")
        lamps.behind_the_whole = lambda: lamps.turn("attic", "lit")

        board = new_board().start()

        until(lambda: board.is_at(2))
        assert board.acts == [THE_WHOLE, "attic lit"]

    def test_where_there_was_no_event_yet(
        self, lamps: Lamps, new_board: NewBoard
    ) -> None:
        board = new_board().start()
        until(lambda: board.is_at(0))

        lamps.turn("hall", "lit")
        until(lambda: board.is_at(1))
        assert board.lamps == {"hall": "lit"}

    def test_again_it_goes_on_from_its_number(
        self, lamps: Lamps, new_board: NewBoard
    ) -> None:
        board = new_board().start()
        until(lambda: board.is_at(0))
        board.stop()
        lamps.turn("hall", "lit")
        lamps.turn("hall", "off")

        board = new_board().start()

        until(lambda: board.is_at(2))
        assert board.acts == [THE_WHOLE, "hall lit", "hall off"]
        assert lamps.asked.count("all") == 1

    def test_without_the_other_app_it_goes_on_trying(
        self, lamps: Lamps, new_board: NewBoard
    ) -> None:
        lamps.turn("hall", "lit")
        lamps.stop()
        board = new_board().start()
        until(lambda: CONNECTION in board.problems)
        assert board.last_event is None

        lamps.start()

        until(lambda: board.is_at(1))
        until(lambda: board.problems == {})
        assert board.reported == [CONNECTION]
        assert board.lamps == {"hall": "lit"}

    def test_a_whole_that_cannot_be_taken_is_asked_for_anew_until_it_can(
        self, lamps: Lamps, new_board: NewBoard
    ) -> None:
        lamps.turn("hall", "lit")
        board = new_board()
        board.cannot.add(THE_WHOLE)
        board.start()

        until(lambda: lamps.asked.count("all") > 2)
        assert list(board.problems) == [EVENT]
        assert board.problems[EVENT] == (
            "The whole of lamps can't be taken: CannotError: no room for the whole"
        )
        assert (_stuck_seconds() or 0) > 0
        # Nothing of it is saved.
        assert (board.last_event, board.lamps, board.acts) == (None, {}, [])

        # It is another one by then.
        lamps.turn("hall", "off")
        board.cannot.clear()

        until(lambda: board.is_at(2))
        until(lambda: board.problems == {})
        assert board.lamps == {"hall": "off"}
        assert board.acts == [THE_WHOLE]
        assert _stuck_seconds() == 0


class TestALostConnection:
    def test_the_other_app_stops_and_is_back(
        self, lamps: Lamps, new_board: NewBoard
    ) -> None:
        board = new_board().start()
        until(lambda: board.is_at(0))
        lamps.turn("hall", "lit")
        until(lambda: board.is_at(1))

        lamps.stop()
        until(lambda: CONNECTION in board.problems)
        lamps.turn("hall", "off")
        lamps.turn("attic", "lit")
        # The app isn't stuck.
        assert _stuck_seconds() == 0

        lamps.start()
        until(lambda: board.is_at(3))
        assert board.acts[-3:] == ["hall lit", "hall off", "attic lit"]
        assert board.problems == {}
        assert board.reported == [CONNECTION]
        assert lamps.asked.count("all") == 1

    def test_a_stream_that_says_nothing_is_taken_for_lost(
        self, lamps: Lamps, new_board: NewBoard
    ) -> None:
        # As long as three signs of life.
        assert following.LOST_AFTER_SECONDS == 45
        lamps.stop()
        lamps.signs_of_life_every = 60
        lamps.start()

        board = new_board(lost_after=0.2).start()

        until(lambda: CONNECTION in board.reported)
        until(lambda: len(lamps.asked) > 3)

    def test_a_quiet_one_with_its_signs_of_life_is_not(
        self, lamps: Lamps, new_board: NewBoard
    ) -> None:
        board = new_board(lost_after=1).start()
        until(lambda: len(lamps.asked) == 2)
        time.sleep(1.3)

        assert board.reported == []
        assert lamps.asked == ["all", "0"]

    def test_a_refusal_is_one(self, lamps: Lamps, new_board: NewBoard) -> None:
        board = new_board()
        board.follower._url = f"{lamps.address}/no-such-address"
        board.start()

        until(lambda: CONNECTION in board.problems)
        assert board.problems[CONNECTION] == (
            "The stream of lamps is not open: _NotOpenError: the answer was a 404"
        )


class TestAnEventThatItCannotHandle:
    def test_it_is_tried_until_it_works_and_nothing_behind_it_is_handled(
        self,
        lamps: Lamps,
        new_board: NewBoard,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        board = new_board()
        board.cannot.add("attic")
        board.start()
        until(lambda: board.is_at(0))
        for name in ("hall", "attic", "stairs"):
            lamps.turn(name, "lit")

        # It has tried some times.
        until(lambda: lamps.asked.count("1") > 3)
        assert board.problems == {
            EVENT: "Event 2 of lamps, lamp_turned, can't be handled: CannotError: "
            "no room for attic"
        }
        assert board.reported == [EVENT]
        assert board.acts == [THE_WHOLE, "hall lit"]
        assert board.lamps == {"hall": "lit"}
        # The log has why, and once.
        why = [each for each in caplog.records if each.name == following.__name__]
        why = [each for each in why if each.levelno == logging.ERROR]
        assert len(why) == 1
        assert why[0].exc_info is not None and why[0].exc_info[0] is CannotError

        board.cannot.clear()
        until(lambda: board.is_at(3))
        assert board.acts == [THE_WHOLE, "hall lit", "attic lit", "stairs lit"]
        until(lambda: board.problems == {})

    def test_the_figure_grows_from_the_first_failure_until_it_is_handled(
        self, lamps: Lamps, new_board: NewBoard, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        now = 1000.0
        clock = SimpleNamespace(perf_counter=lambda: now)
        monkeypatch.setattr(following, "time", clock)
        board = new_board()
        board.cannot |= {"hall", "attic"}
        board.start()
        until(lambda: board.is_at(0))
        assert _stuck_seconds() == 0

        lamps.turn("hall", "lit")
        until(lambda: EVENT in board.problems)
        now = 1300.0
        until(lambda: lamps.asked.count("0") > 3)
        assert _stuck_seconds() == 300

        # A connection that is lost beside it changes nothing.
        lamps.stop()
        until(lambda: CONNECTION in board.problems)
        now = 1400.0
        assert _stuck_seconds() == 400
        assert set(board.problems) == {CONNECTION, EVENT}
        lamps.start()
        until(lambda: list(board.problems) == [EVENT])

        # Stuck on the next one, it begins anew.
        lamps.turn("attic", "lit")
        board.cannot.remove("hall")
        until(lambda: board.is_at(1))
        until(lambda: EVENT in board.problems and "attic" in board.problems[EVENT])
        assert _stuck_seconds() == 0
        now = 1410.0
        assert _stuck_seconds() == 10

        board.cannot.clear()
        until(lambda: board.is_at(2))
        until(lambda: board.problems == {})
        assert _stuck_seconds() == 0

    def test_it_is_over_too_where_another_process_of_the_app_handled_it(
        self, lamps: Lamps, new_board: NewBoard
    ) -> None:
        stuck = new_board()
        stuck.cannot.add("hall")
        stuck.start()
        until(lambda: stuck.is_at(0))
        lamps.turn("hall", "lit")
        until(lambda: EVENT in stuck.problems)

        # The next version of the app, as it takes over.
        new_board().start()

        # No event comes behind it.
        until(lambda: stuck.problems == {})
        assert stuck.acts == [THE_WHOLE, "hall lit"]

    def test_one_of_a_kind_that_it_does_not_know_is_passed_over(
        self, lamps: Lamps, new_board: NewBoard
    ) -> None:
        board = new_board().start()
        until(lambda: board.is_at(0))
        lamps.tell_only("lamp_painted")
        until(lambda: board.is_at(1))

        lamps.turn("hall", "lit")
        until(lambda: board.is_at(2))
        assert board.acts == [THE_WHOLE, "hall lit"]
        assert board.reported == []


class TestEachEventIsActedOnOnce:
    @pytest.mark.parametrize("at", ["act", "number"])
    def test_where_the_app_dies_between_the_act_and_the_saving_of_its_number(
        self, lamps: Lamps, new_board: NewBoard, boards_database: URL, at: str
    ) -> None:
        board = new_board().start()
        until(lambda: board.is_at(0))
        board.stop()
        lamps.turn("hall", "lit")

        dying = multiprocessing.get_context("spawn").Process(
            target=follow_and_die,
            args=[
                boards_database.render_as_string(hide_password=False),
                lamps.address,
                at,
            ],
        )
        dying.start()
        dying.join(30)

        assert dying.exitcode == DIED
        assert (board.last_event, board.acts) == (0, [THE_WHOLE])

        new_board().start()
        until(lambda: board.is_at(1))
        assert board.acts == [THE_WHOLE, "hall lit"]

    def test_where_two_processes_of_the_app_meet_the_same_one(
        self, lamps: Lamps, new_board: NewBoard, boards_engine: Engine
    ) -> None:
        first, second = new_board(), new_board()
        go_on = threading.Event()
        first.start()
        until(lambda: first.is_at(0))

        def hold_up() -> None:
            go_on.wait(15)

        first.behind_an_act = second.behind_an_act = hold_up
        second.start()
        until(lambda: lamps.asked.count("0") == 2)

        # Whichever comes first is held up in the middle of it.
        lamps.turn("hall", "lit")
        databases.until_one_waits_for_a_row(boards_engine)
        go_on.set()

        states = ["lit" if turn % 2 else "off" for turn in range(40)]
        for state in states:
            lamps.turn("hall", state)
        until(lambda: first.is_at(41))
        assert first.acts == [THE_WHOLE, "hall lit", *(f"hall {s}" for s in states)]
        assert first.reported == second.reported == []

    def test_where_two_processes_of_the_app_start_with_the_whole(
        self, lamps: Lamps, new_board: NewBoard, boards_engine: Engine
    ) -> None:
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

        until(lambda: lamps.asked.count("1") == 2)
        assert first.acts == [THE_WHOLE]
        assert first.reported == second.reported == []


class TestTheOthersDatabaseIsMadeAnew:
    def test_it_starts_again_with_the_whole(
        self, lamps: Lamps, new_board: NewBoard
    ) -> None:
        board = new_board().start()
        until(lambda: board.is_at(0))
        for state in ("lit", "off", "lit"):
            lamps.turn("hall", state)
        until(lambda: board.is_at(3))

        lamps.stop()
        lamps.is_made_anew()
        lamps.turn("attic", "lit")
        lamps.start()

        until(lambda: board.is_at(1))
        assert board.lamps == {"attic": "lit"}
        lamps.turn("attic", "off")
        until(lambda: board.is_at(2))
        assert board.acts[-3:] == ["hall lit", THE_WHOLE, "attic off"]
        until(lambda: board.problems == {})

    def test_also_where_its_events_come_past_the_number_before_the_whole_is_taken(
        self, lamps: Lamps, new_board: NewBoard
    ) -> None:
        board = new_board().start()
        until(lambda: board.is_at(0))
        lamps.turn("hall", "lit")
        lamps.turn("hall", "off")
        until(lambda: board.is_at(2))
        lamps.stop()
        lamps.is_made_anew()
        lamps.turn("attic", "lit")
        board.cannot.add(THE_WHOLE)
        lamps.start()
        until(lambda: EVENT in board.problems)

        # Its number would be refused no more, and what is up to it is unknown here.
        for name in ("stairs", "porch", "shed"):
            lamps.turn(name, "lit")
        board.stop()
        # It goes on by what it has.
        assert board.lamps == {"hall": "off"}

        board = new_board().start()
        until(lambda: board.is_at(4))
        assert set(board.lamps) == {"attic", "stairs", "porch", "shed"}

    def test_a_stream_from_before_ends_where_another_process_started_anew(
        self, lamps: Lamps, new_board: NewBoard
    ) -> None:
        board = new_board().start()
        until(lambda: board.is_at(0))
        for name in ("hall", "attic", "stairs"):
            lamps.turn(name, "lit")
        until(lambda: board.is_at(3))

        board.stands_at(1)
        lamps.turn("porch", "lit")

        until(lambda: board.is_at(4))
        assert board.acts[-3:] == ["attic lit", "stairs lit", "porch lit"]
        assert lamps.asked == ["all", "0", "1"]
        assert board.reported == []


class TestTheCleanUp:
    def test_it_empties_the_table_under_one_that_has_handled_everything(
        self,
        lamps: Lamps,
        new_board: NewBoard,
        engine: Engine,
        events: Events,
        transactions: Transactions,
    ) -> None:
        board = new_board().start()
        until(lambda: board.is_at(0))
        lamps.turn("hall", "lit")
        lamps.turn("hall", "off")
        until(lambda: board.is_at(2))

        with transactions.begin() as session:
            session.execute(
                text("UPDATE app_events SET saved_at = saved_at - interval '2 hours'")
            )
        told = Told(datetime.now(UTC), without_trouble=timedelta(hours=3))
        CleanUp(engine, events, lambda: [told]).clean_up()
        with transactions() as session:
            assert session.scalar(text("SELECT count(*) FROM app_events")) == 0

        # Neither the open stream nor one asked for anew misses anything by it.
        lamps.turn("hall", "lit")
        until(lambda: board.is_at(3))
        board.stop()
        board = new_board().start()
        lamps.turn("attic", "lit")
        until(lambda: board.is_at(4))
        assert lamps.asked == ["all", "0", "3"]
        assert board.acts == [
            THE_WHOLE,
            "hall lit",
            "hall off",
            "hall lit",
            "attic lit",
        ]


class TestSigningIn:
    def test_each_try_asks_for_what_it_signs_in_with(
        self, lamps: Lamps, new_board: NewBoard
    ) -> None:
        tokens = iter(["first", "second"])
        board = new_board(token=lambda: next(tokens)).start()
        until(lambda: lamps.signed_in_with == "Bearer first")

        lamps.stop()
        lamps.start()

        until(lambda: lamps.signed_in_with == "Bearer second")
        assert board.last_event == 0

    def test_where_there_is_none_to_be_had_the_connection_is_lost(
        self, lamps: Lamps, new_board: NewBoard
    ) -> None:
        def refused() -> str:
            raise CannotError("a wrong secret")

        board = new_board(token=refused).start()

        until(lambda: CONNECTION in board.problems)
        assert board.problems[CONNECTION] == (
            "The stream of lamps is not open: CannotError: a wrong secret"
        )
        assert lamps.asked == ["all"]

    def test_where_nobody_signs_in_it_sends_nothing(
        self, lamps: Lamps, new_board: NewBoard
    ) -> None:
        new_board().start()
        until(lambda: lamps.asked == ["all", "0"])
        assert lamps.signed_in_with is None


class TestThePauses:
    @pytest.fixture
    def follow(
        self, new_board: NewBoard, monkeypatch: pytest.MonkeyPatch
    ) -> Callable[[Board, int], list[float]]:
        """Follows for so many tries, and gives the pauses between them."""

        def follow(board: Board, tries: int) -> list[float]:
            waited: list[float] = []

            def wait(seconds: float) -> bool:
                waited.append(seconds)
                if len(waited) == tries:
                    board.follower.close()
                return False

            monkeypatch.setattr(board.follower._closed, "wait", wait)
            board.follower.run()
            return waited

        return follow

    def test_they_grow_to_half_a_minute(
        self,
        lamps: Lamps,
        new_board: NewBoard,
        follow: Callable[[Board, int], list[float]],
    ) -> None:
        lamps.stop()
        board = new_board(**AS_AN_APP_HAS_THEM)
        assert follow(board, 8) == [1, 2, 4, 8, 16, 30, 30, 30]

    def test_they_do_too_while_the_app_is_stuck(
        self,
        lamps: Lamps,
        new_board: NewBoard,
        follow: Callable[[Board, int], list[float]],
    ) -> None:
        # The stream opens each time.
        first = new_board().start()
        until(lambda: first.is_at(0))
        first.stop()
        lamps.turn("hall", "lit")
        board = new_board(**AS_AN_APP_HAS_THEM)
        board.cannot.add("hall")

        assert follow(board, 4) == [1, 2, 4, 8]

    def test_they_begin_anew_once_the_stream_was_open(
        self,
        lamps: Lamps,
        new_board: NewBoard,
        follow: Callable[[Board, int], list[float]],
    ) -> None:
        first = new_board().start()
        until(lambda: first.is_at(0))
        first.stop()
        lamps.stop()
        tried = 0

        def report_problem(name: str, detail: str) -> None:
            nonlocal tried
            tried += 1
            if tried == 3:
                lamps.start()

        def end_problem(name: str) -> None:
            # The stream is open, and is lost again at once.
            lamps.stop()

        board = new_board(
            **AS_AN_APP_HAS_THEM,
            report_problem=report_problem,
            end_problem=end_problem,
        )
        assert follow(board, 5) == [1, 2, 4, 1, 2]


class TestItsEnd:
    def test_it_ends_at_once_where_it_waits_for_an_event(
        self, lamps: Lamps, new_board: NewBoard
    ) -> None:
        lamps.stop()
        lamps.signs_of_life_every = 60
        lamps.start()
        board = new_board(lost_after=60).start()
        until(lambda: board.follower._reads_from is not None)

        board.stop()

        # The end of the app is no problem of its.
        assert board.reported == []

    def test_it_ends_at_once_in_a_pause(
        self, lamps: Lamps, new_board: NewBoard
    ) -> None:
        lamps.stop()
        board = new_board(first_pause=60).start()
        until(lambda: CONNECTION in board.problems)

        board.stop()

    def test_it_ends_behind_the_event_that_it_is_at(
        self, lamps: Lamps, new_board: NewBoard
    ) -> None:
        board = new_board().start()
        until(lambda: board.is_at(0))
        at_it, go_on = threading.Event(), threading.Event()

        def hold_up() -> None:
            at_it.set()
            go_on.wait(15)

        board.behind_an_act = hold_up
        lamps.turn("hall", "lit")
        assert at_it.wait(15)
        lamps.turn("attic", "lit")
        board.follower.close()
        go_on.set()
        board.stop()

        assert (board.last_event, board.acts) == (1, [THE_WHOLE, "hall lit"])
        assert board.reported == []

    def test_one_that_is_closed_before_it_runs_does_nothing(
        self, lamps: Lamps, new_board: NewBoard
    ) -> None:
        board = new_board()
        board.follower.close()
        board.follower.run()

        assert lamps.asked == []
