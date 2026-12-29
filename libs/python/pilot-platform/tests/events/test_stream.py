"""The stream of an app's events, over HTTP on the server that the apps run on: which
events a follower gets, in which order, and what it hears meanwhile."""

import random
import threading
import time
import uuid
from collections.abc import Callable, Sequence
from types import SimpleNamespace

import httpx
import pytest
from sqlalchemy import URL, Engine, create_engine, select, text
from sqlalchemy.orm import Session

from pilot_platform.events import stream as streams
from pilot_platform.events.saved import Event, Events
from pilot_platform.events.stream import NEVER_GIVEN_OUT, EventStream, read
from tests.conftest import Lamp, Transactions
from tests.following import SIGN_OF_LIFE, Site, Told, serving

Save = Callable[..., None]


@pytest.fixture
def save(transactions: Transactions, events: Events) -> Save:
    """Saves an event for each kind, each in a transaction of its own."""

    def save(*kinds: str) -> None:
        for kind in kinds:
            with transactions.begin() as session:
                events.save(session, kind, {})

    return save


def _nothing(_session: Session, _events: Events) -> None:
    pass


def _a_change(session: Session, _events: Events) -> None:
    # PostgreSQL gives the transaction a number of its own by it, before it has any of
    # an event's.
    session.add(Lamp(name=uuid.uuid4().hex, state="lit"))
    session.flush()


def _an_event_taken_back(session: Session, events: Events) -> None:
    savepoint = session.begin_nested()
    events.save(session, "taken_back", {})
    savepoint.rollback()


def _an_event_in_a_savepoint(session: Session, events: Events) -> None:
    with session.begin_nested():
        events.save(session, "in_a_savepoint", {})


def _one_view_for_all(session: Session, _events: Events) -> None:
    session.connection(execution_options={"isolation_level": "REPEATABLE READ"})
    session.scalars(select(Lamp)).all()


BEFORE_IT = [
    _nothing,
    _a_change,
    _an_event_taken_back,
    _an_event_in_a_savepoint,
    _one_view_for_all,
]
"""What else a transaction can have done before it saves its event."""


class TestWhatItGives:
    def test_every_event_after_the_number_in_order_and_then_each_new_one(
        self, site: Site, transactions: Transactions, events: Events, save: Save
    ) -> None:
        save("one", "two", "three")

        with site.follow(after=1) as follower:
            assert follower.next_event() == Told(2, "two", {})
            assert follower.next_event() == Told(3, "three", {})

            data = {"name": "Zoë\nof the hall\r\n\u2028", "lit": True, "since": None}
            with transactions.begin() as session:
                events.save(session, "four", data)
            assert follower.next_event() == Told(4, "four", data)

    def test_a_long_backlog_is_whole_and_in_order(
        self, site: Site, transactions: Transactions, events: Events
    ) -> None:
        count = streams._AT_ONCE * 2 + 1
        with transactions.begin() as session:
            for number in range(1, count + 1):
                events.save(session, "lamp_changed", {"number": number})

        with site.follow() as follower:
            told = [follower.next_event() for _ in range(count)]
            assert follower.told_meanwhile() == []

        assert [each.data["number"] for each in told] == list(range(1, count + 1))
        assert [each.id for each in told] == list(range(1, count + 1))

    def test_a_new_one_is_there_within_about_a_second_of_its_commit(
        self, engine: Engine, events: Events, save: Save
    ) -> None:
        # As an app makes it.
        with (
            serving(EventStream(engine, events)) as site,
            site.follow() as follower,
        ):
            assert follower.next() == SIGN_OF_LIFE
            save("one")
            committed = time.monotonic()

            assert follower.next_event().kind == "one"
            # A slow machine has its time: that a look comes once a second is held on a
            # clock by hand below.
            assert time.monotonic() - committed < 5


class TestNoneIsPassedOver:
    """Two transactions write at once, and are over in the other order than that of their
    events' numbers."""

    @pytest.mark.parametrize("before_low", BEFORE_IT)
    @pytest.mark.parametrize("before_high", BEFORE_IT)
    def test_the_one_with_the_lower_number_commits_last(
        self,
        site: Site,
        transactions: Transactions,
        events: Events,
        before_low: Callable[[Session, Events], None],
        before_high: Callable[[Session, Events], None],
    ) -> None:
        with (
            transactions() as low,
            transactions() as high,
            site.follow() as follower,
        ):
            # The one with the higher number has begun first.
            before_high(high, events)
            before_low(low, events)
            events.save(low, "low", {})
            events.save(high, "high", {})

            high.commit()
            told = follower.told_meanwhile()
            assert not {"low", "high"} & {each.kind for each in told}

            low.commit()
            while "high" not in {each.kind for each in told}:
                told.append(follower.next_event())

        numbers = {each.kind: each.id for each in told}
        assert numbers["low"] < numbers["high"]
        assert list(numbers.values()) == sorted(numbers.values())

    def test_the_one_with_the_lower_number_is_rolled_back(
        self, site: Site, transactions: Transactions, events: Events, save: Save
    ) -> None:
        with transactions() as low, site.follow() as follower:
            events.save(low, "low", {})
            save("high")
            assert follower.told_meanwhile() == []

            low.rollback()

            assert follower.next_event() == Told(2, "high", {})

    def test_one_that_goes_on_saving_holds_back_no_more_than_what_is_behind_it(
        self, site: Site, transactions: Transactions, events: Events, save: Save
    ) -> None:
        with transactions() as long, site.follow() as follower:
            save("before")
            events.save(long, "first_of_the_long", {})
            save("between")
            events.save(long, "last_of_the_long", {})

            assert follower.next_event().kind == "before"
            assert follower.told_meanwhile() == []

            long.commit()
            assert [follower.next_event().kind for _ in range(3)] == [
                "first_of_the_long",
                "between",
                "last_of_the_long",
            ]

    def test_a_long_transaction_without_an_event_holds_nothing_back(
        self, site: Site, transactions: Transactions, events: Events, save: Save
    ) -> None:
        # As the migration of another app on the same server.
        with transactions() as other, site.follow() as follower:
            _a_change(other, events)
            save("one")

            assert follower.next_event().kind == "one"

    def test_followers_get_each_committed_event_once_and_in_order_whoever_writes(
        self, site: Site, transactions: Transactions, events: Events
    ) -> None:
        committed: list[tuple[int, int]] = []

        def write(writer: int) -> None:
            chance = random.Random(writer)
            for turn in range(60):
                with transactions() as session:
                    for _ in range(chance.randint(1, 3)):
                        events.save(session, "turn", {"of": [writer, turn]})
                        time.sleep(chance.random() / 200)
                    if chance.random() < 0.3:
                        session.rollback()
                    else:
                        session.commit()
                        committed.append((writer, turn))

        writers = [threading.Thread(target=write, args=[n]) for n in range(5)]
        with site.follow() as follower, site.follow() as another:
            for writer in writers:
                writer.start()
            told: list[Told | str | None] = []
            too: list[Told | str | None] = []
            while any(each.is_alive() for each in writers):
                told.append(follower.next())
                too.append(another.next())
            with transactions.begin() as session:
                events.save(session, "last", {})
            told += _up_to_the_last(follower.next)
            too += _up_to_the_last(another.next)

        with transactions() as session:
            saved: Sequence[int] = session.scalars(
                select(events.table.c.id).order_by(events.table.c.id)
            ).all()
        for each in (told, too):
            given = [one for one in each if isinstance(one, Told)]
            assert [one.id for one in given] == saved
            assert {tuple(one.data["of"]) for one in given[:-1]} == set(committed)


def _up_to_the_last(read: Callable[[], Told | str | None]) -> list[Told | str | None]:
    told = [read()]
    while not (isinstance(told[-1], Told) and told[-1].kind == "last"):
        assert told[-1] is not None
        told.append(read())
    return told


class TestTheNumberAskedWith:
    def test_one_that_was_never_given_out_is_refused_and_said_to_be_that(
        self, site: Site, save: Save
    ) -> None:
        save("one", "two")

        refused = httpx.get(site.url, params={"after": 3})

        assert refused.status_code == 409
        assert refused.json() == {
            "error": "Event 3 was never given out",
            "details": {"message": "The last one given out is 2"},
            "code": NEVER_GIVEN_OUT,
        }

    def test_one_whose_event_is_gone_is_no_reason_to_refuse(
        self, site: Site, transactions: Transactions, events: Events, save: Save
    ) -> None:
        save("one", "two")
        with transactions.begin() as session:
            session.execute(events.table.delete())

        with site.follow(after=2) as follower:
            save("three")
            assert follower.next_event() == Told(3, "three", {})

    def test_none_is_needed_where_there_was_no_event_yet(
        self, site: Site, save: Save
    ) -> None:
        with site.follow(after=0) as follower:
            save("one")
            assert follower.next_event() == Told(1, "one", {})
        assert httpx.get(site.url, params={"after": 2}).status_code == 409


class TestWhileItWaits:
    def test_it_is_a_stream_that_nothing_on_the_way_may_keep(self, site: Site) -> None:
        with site.follow() as follower:
            headers = follower.answer.headers

        assert headers["Content-Type"].partition(";")[0] == "text/event-stream"
        assert headers["Cache-Control"] == "no-cache"
        assert headers["X-Accel-Buffering"] == "no"

    def test_it_says_that_it_is_open_and_then_gives_a_sign_every_fifteen_seconds(
        self, engine: Engine, events: Events, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        now = 0.0
        waited: list[float] = []

        def wait(seconds: float) -> bool:
            nonlocal now
            now += seconds
            waited.append(seconds)
            return False

        monkeypatch.setattr(streams, "time", SimpleNamespace(monotonic=lambda: now))
        stream = EventStream(engine, events)
        monkeypatch.setattr(stream._ended, "wait", wait)
        said = stream.answer(0).iter_encoded()

        moments = []
        for _ in range(4):
            assert next(said) == b":\n\n"
            moments.append(now)
        assert moments == [0, 15, 30, 45]
        # It looks for events once a second.
        assert set(waited) == {1.0}

    def test_it_holds_no_connection(
        self, database: URL, engine: Engine, events: Events, save: Save
    ) -> None:
        save("one")
        # One for all of them. A stream that kept it would leave none to open the next.
        one = create_engine(database, pool_size=1, max_overflow=0, pool_timeout=5)
        with (
            serving(EventStream(one, events, look_every=60)) as site,
            site.follow() as first,
        ):
            assert first.next_event().kind == "one"
            with site.follow() as second:
                assert second.next_event().kind == "one"
                with one.connect() as connection:
                    assert connection.scalar(text("SELECT 1")) == 1
        one.dispose()


class TestItsEnd:
    def test_every_open_one_is_over_at_once_as_the_app_stops(
        self, engine: Engine, events: Events
    ) -> None:
        stream = EventStream(engine, events, look_every=60)
        with (
            serving(stream) as site,
            site.follow() as first,
            site.follow() as second,
        ):
            assert first.next() == second.next() == SIGN_OF_LIFE
            asked = time.monotonic()
            stream.end()

            assert first.next() is second.next() is None
            assert time.monotonic() - asked < 5

            # One that comes while the app is about to be gone.
            with site.follow() as late:
                assert [late.next(), late.next()] == [SIGN_OF_LIFE, None]


class TestReadingIt:
    def test_what_is_none_of_an_events_three_fields_is_passed_over(self) -> None:
        # As a newer app can write it.
        said = (
            ":\n\n"
            'id: 7\nevent: lamp_turned\nretry: 5\ndata: {"name": "a: b"}\n\n'
            "retry: 5\n\n"
            ": still there\n\n"
            "id: 9\nevent: lamp_painted\ndata: {}\n\n"
        )

        assert list(read(said.splitlines())) == [
            Event(7, "lamp_turned", {"name": "a: b"}),
            Event(9, "lamp_painted", {}),
        ]

    def test_one_that_breaks_off_is_no_event(self) -> None:
        said = "id: 7\nevent: lamp_turned\ndata: {}"

        assert list(read(said.splitlines())) == []
