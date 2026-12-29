"""When an app's own events go, by the moments at which they were saved and at which the
apps last told how they are."""

import threading
from collections.abc import Collection, Iterator, Sequence
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import Engine, select, update

from pilot_platform.events import clean_up
from pilot_platform.events.clean_up import CleanUp, Told, cutoff
from pilot_platform.events.saved import Events
from tests.conftest import Transactions
from tests.following import until

NOON = datetime(2026, 12, 29, 12, 0, tzinfo=UTC)


def _told(at: str, trouble_until: str) -> Told:
    """An app that told how it is at a time of the day, and had trouble until another."""
    moment = _at(at)
    return Told(moment, without_trouble=moment - _at(trouble_until))


def _at(time_of_day: str) -> datetime:
    return datetime.combine(
        NOON, datetime.strptime(time_of_day, "%H:%M:%S").time(), tzinfo=UTC
    )


class TestTheCutoff:
    @pytest.mark.parametrize(
        ("apps", "moment"),
        [
            pytest.param(
                [_told("10:41:20", "07:00:00"), _told("10:41:05", "08:30:00")],
                "09:41:05",
                id="an hour before the oldest of the moments at which they told",
            ),
            pytest.param(
                [_told("10:41:20", "09:41:05"), _told("10:41:05", "09:41:05")],
                "09:41:05",
                id="with trouble that was over just by then",
            ),
            pytest.param(
                [_told("11:59:30", "01:30:00"), _told("03:20:00", "01:00:00")],
                "02:20:00",
                id="with an app that is away since the night, which misses nothing",
            ),
        ],
    )
    def test_where_events_go(self, apps: Sequence[Told], moment: str) -> None:
        assert cutoff(apps) == _at(moment)
        assert cutoff(apps[::-1]) == _at(moment)

    @pytest.mark.parametrize(
        "apps",
        [
            pytest.param(
                [_told("10:41:20", "07:00:00"), _told("10:41:05", "10:29:05")],
                id="one had trouble since",
            ),
            pytest.param(
                [_told("10:41:20", "09:41:06"), _told("10:41:05", "07:00:00")],
                id="one had trouble since, and none in the hour before it told",
            ),
            pytest.param(
                [_told("10:41:20", "07:00:00"), None], id="one never told anything"
            ),
            pytest.param([None, None], id="none ever told anything"),
            pytest.param([], id="nobody knows of an app"),
        ],
    )
    def test_where_none_goes(self, apps: Collection[Told | None]) -> None:
        assert cutoff(apps) is None


@pytest.fixture
def saved(transactions: Transactions, events: Events) -> None:
    """An event for each of some moments, whose kind says which."""
    table = events.table
    with transactions.begin() as session:
        for moment in ("08:00:00", "09:41:04", "09:41:05", "10:30:00"):
            events.save(session, moment, {})
            session.execute(
                update(table).where(table.c.kind == moment).values(saved_at=_at(moment))
            )


@pytest.mark.usefixtures("saved")
class TestCleaningUp:
    def _left(self, transactions: Transactions, events: Events) -> list[str]:
        with transactions() as session:
            return list(
                session.scalars(select(events.table.c.kind).order_by(events.table.c.id))
            )

    def test_the_events_from_before_the_cutoff_go(
        self, engine: Engine, transactions: Transactions, events: Events
    ) -> None:
        apps = [_told("10:41:20", "07:00:00"), _told("10:41:05", "08:30:00")]

        CleanUp(engine, events, lambda: apps).clean_up()

        assert self._left(transactions, events) == ["09:41:05", "10:30:00"]
        with engine.connect() as connection:
            assert events.given_out(connection) == 4

    def test_none_goes_where_an_app_had_trouble(
        self, engine: Engine, transactions: Transactions, events: Events
    ) -> None:
        apps = [_told("10:41:20", "07:00:00"), _told("10:41:05", "10:29:05")]

        CleanUp(engine, events, lambda: apps).clean_up()

        assert len(self._left(transactions, events)) == 4

    def test_none_goes_while_nobody_can_say_how_the_apps_are(
        self,
        engine: Engine,
        transactions: Transactions,
        events: Events,
        running: list[CleanUp],
    ) -> None:
        asked = 0
        can_say = threading.Event()

        def how_the_apps_are() -> list[Told]:
            nonlocal asked
            asked += 1
            if not can_say.is_set():
                raise ConnectionError("nobody answers")
            return [_told("10:41:05", "08:30:00")]

        _run(CleanUp(engine, events, how_the_apps_are, every=0.01), running)
        until(lambda: asked > 2)
        assert len(self._left(transactions, events)) == 4

        # It is tried again.
        can_say.set()
        until(lambda: len(self._left(transactions, events)) == 2)


@pytest.fixture
def running() -> Iterator[list[CleanUp]]:
    """Those that run, which the test's end closes."""
    running: list[CleanUp] = []
    yield running
    for each in running:
        each.close()


def _run(each: CleanUp, running: list[CleanUp]) -> threading.Thread:
    running.append(each)
    thread = threading.Thread(target=each.run, daemon=True)
    thread.start()
    return thread


class TestItsTime:
    def test_it_is_some_minutes_from_one_to_the_next(
        self, engine: Engine, events: Events, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        each = CleanUp(engine, events, lambda: [])
        waited = []

        def wait(seconds: float) -> bool:
            waited.append(seconds)
            if len(waited) == 3:
                each.close()
            return False

        monkeypatch.setattr(each._closed, "wait", wait)
        each.run()

        assert waited == [300, 300, 300]
        assert clean_up.WITHOUT_TROUBLE == timedelta(minutes=60)

    def test_it_ends_at_once_as_the_app_stops(
        self, engine: Engine, events: Events, running: list[CleanUp]
    ) -> None:
        asked = threading.Event()

        def how_the_apps_are() -> list[Told]:
            asked.set()
            return []

        each = CleanUp(engine, events, how_the_apps_are)
        thread = _run(each, running)
        assert asked.wait(5)

        each.close()

        thread.join(5)
        assert not thread.is_alive()
