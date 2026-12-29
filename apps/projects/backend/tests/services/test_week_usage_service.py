"""The week's usage as the usage ring, its popover and its buttons show it (F196,
F135.11): read, off the answer that came with the figures, and told to every
person's connections at once as it moves. The readings come through the usage
service, as the fleet stream hands them to it; their answers are invented. Read
off test connections' queues."""

import json
import logging
import threading
from collections.abc import Callable, Generator
from datetime import UTC, datetime, timedelta
from queue import Empty
from typing import Any

import pytest
from dependency_injector import providers
from sqlalchemy.orm import Session

from app.models import User
from app.models.reference import OverruleKind
from app.services import usage_halts as usage_halts_module
from app.services import week_usage_service as week_usage_module
from app.services.container import ServiceContainer
from app.services.controller_shapes import ControllerUsageReading
from app.services.sse_connection_manager import SSEConnection, SSEConnectionManager
from app.services.usage_halts import UsageWatcher
from app.services.usage_service import UsageService
from app.services.week_usage_service import WeekUsageService
from tests.services.usage_halts.support import HALTS, _overrule
from tests.support.people import put_person
from tests.support.supervisor import WAIT_SECONDS, Supervise
from tests.support.usage_answers import usage_answer

ALLOWANCE = OverruleKind.ALLOWANCE

RUN_OUT = OverruleKind.RUN_OUT

TAKEN_AT = datetime(2031, 3, 9, 18, 20, tzinfo=UTC)

WEEK_RESETS_AT = datetime(2031, 3, 13, 6, tzinfo=UTC)

MINUTE = timedelta(minutes=1)


def _reading(
    week: float | None = 0.4,
    *,
    five_hour: float | None = None,
    minutes: int = 0,
    stale: bool = False,
    answer: dict[str, Any] | None = None,
) -> ControllerUsageReading:
    """A reading as the controller serves it, its figures taken `minutes` after
    TAKEN_AT."""
    return ControllerUsageReading.model_validate(
        {
            "takenAt": (TAKEN_AT + minutes * MINUTE).isoformat(),
            "stale": stale,
            "staleReason": "endpoint-error" if stale else None,
            "windows": [
                {
                    "window": window,
                    "share": share,
                    "resetsAt": WEEK_RESETS_AT.isoformat(),
                }
                for window, share in (("five_hour", five_hour), ("seven_day", week))
                if share is not None
            ],
            "answer": answer,
        }
    )


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> Callable[[datetime], None]:
    """Sets the halts' clock to a time, the real one until then."""

    def set_to(at: datetime) -> None:
        class Clock(datetime):
            @classmethod
            def now(cls, tz: Any = None) -> Any:
                return at

        monkeypatch.setattr(usage_halts_module, "datetime", Clock)

    return set_to


@pytest.fixture
def usage(container: ServiceContainer) -> UsageService:
    """A usage service of its own, on the test's session."""
    return UsageService(container=container)


@pytest.fixture
def week(container: ServiceContainer) -> WeekUsageService:
    return WeekUsageService(container, HALTS, container.sse_connection_manager())


def _read(week: WeekUsageService) -> dict[str, Any]:
    return week.usage().model_dump(mode="json")


def _limits(week: WeekUsageService) -> list[tuple[str, float]]:
    """Each limit read, by its kind and its share."""
    return [(limit.kind.value, limit.share) for limit in week.usage().limits]


def _products(week: WeekUsageService) -> list[str]:
    return [product.name for product in week.usage().products]


HERONS = [("week", 0.4), ("week_model", 0.125)]
"""The limits of `usage_answer()`."""


class TestUsage:
    def test_before_the_first_reading(self, week: WeekUsageService) -> None:
        assert _read(week) == {
            "share": None,
            "stops_at": 0.9,
            "as_of": None,
            "limits": [],
            "products": [],
            "ahead": None,
        }

    def test_a_fresh_reading_with_an_answer(
        self, usage: UsageService, week: WeekUsageService
    ) -> None:
        usage.receive(_reading(answer=usage_answer()))

        assert _read(week) == {
            "share": 0.4,
            "stops_at": 0.9,
            "as_of": None,
            "limits": [
                {
                    "kind": "week",
                    "name": None,
                    "model": None,
                    "share": 0.4,
                    "resets_at": "2031-03-13T06:00:00.250000Z",
                },
                {
                    "kind": "week_model",
                    "name": None,
                    "model": "Heron",
                    "share": 0.125,
                    "resets_at": "2031-03-13T06:00:00.250000Z",
                },
            ],
            "products": [
                {"name": "Workbench", "share": 0.7},
                {"name": "Sketchpad", "share": 0.3},
            ],
            "ahead": {
                "ahead_of": 0.9,
                "offers": [
                    {"kind": "allowance", "target": 0.95},
                    {"kind": "run_out", "target": None},
                ],
                "given": None,
            },
        }

    @pytest.mark.parametrize(
        "answer",
        [
            None,
            usage_answer(limits=None),
            usage_answer(limits=[{"kind": "weekly_all", "percent": None}]),
        ],
        ids=["no answer", "an answer without limits", "none with its share"],
    )
    def test_without_a_limit_it_is_the_weeks_alone_from_the_readings_share(
        self,
        usage: UsageService,
        week: WeekUsageService,
        answer: dict[str, Any] | None,
    ) -> None:
        usage.receive(_reading(0.41, five_hour=0.2, answer=answer))

        read = _read(week)

        assert read["limits"] == [
            {
                "kind": "week",
                "name": None,
                "model": None,
                "share": 0.41,
                "resets_at": "2031-03-13T06:00:00Z",
            }
        ]
        assert read["products"] == []

    def test_an_answer_without_the_breakdown_has_its_limits_and_no_products(
        self, usage: UsageService, week: WeekUsageService
    ) -> None:
        usage.receive(_reading(answer=usage_answer(seven_day_breakdown=None)))

        assert (_limits(week), _products(week)) == (HERONS, [])

    def test_a_reading_without_the_week_or_an_answer_has_no_limit(
        self, usage: UsageService, week: WeekUsageService
    ) -> None:
        usage.receive(_reading(None, five_hour=0.2))

        read = _read(week)

        assert (read["share"], read["limits"], read["ahead"]) == (None, [], None)

    def test_while_stale_it_says_when_the_figures_were_taken(
        self, usage: UsageService, week: WeekUsageService
    ) -> None:
        usage.receive(_reading(answer=usage_answer()))
        usage.receive(_reading(stale=True, answer=usage_answer()))
        stale = _read(week)
        usage.receive(_reading(minutes=30, answer=usage_answer()))

        assert (stale["share"], stale["as_of"]) == (0.4, "2031-03-09T18:20:00Z")
        assert _read(week)["as_of"] is None

    def test_once_a_stale_week_counts_as_reset_the_share_goes_and_the_figures_stay(
        self,
        usage: UsageService,
        week: WeekUsageService,
        clock: Callable[[datetime], None],
    ) -> None:
        usage.receive(_reading(stale=True, answer=usage_answer()))
        clock(WEEK_RESETS_AT + MINUTE)

        read = _read(week)

        assert (read["share"], read["ahead"]) == (None, None)
        assert read["as_of"] == "2031-03-09T18:20:00Z"
        assert (_limits(week), _products(week)) == (HERONS, ["Workbench", "Sketchpad"])


class TestWhichAnswer:
    """The answer of the first reading kept with the figures the ring shows."""

    def test_the_good_polls_though_one_came_since_that_cannot_be_read(
        self, usage: UsageService, week: WeekUsageService
    ) -> None:
        usage.receive(_reading(0.3, minutes=-10, answer=usage_answer(30)))
        usage.receive(_reading(answer=usage_answer(40)))
        usage.receive(_reading(stale=True, answer=usage_answer(55)))
        usage.receive(_reading(stale=True, answer={"error": "Loom"}))

        assert week.usage().share == 0.4
        assert (_limits(week), _products(week)) == (HERONS, ["Workbench", "Sketchpad"])

    def test_the_stale_repeats_where_the_good_poll_was_missed(
        self, usage: UsageService, week: WeekUsageService
    ) -> None:
        usage.receive(_reading(0.3, minutes=-10, answer=usage_answer(30)))
        usage.receive(_reading(stale=True, answer=usage_answer(40)))
        usage.receive(_reading(stale=True, answer=usage_answer(55)))

        assert week.usage().share == 0.4
        assert _limits(week) == HERONS

    def test_a_reading_without_figures_beside_them_changes_nothing(
        self, usage: UsageService, week: WeekUsageService
    ) -> None:
        """The answers of a controller that has read none since it started, and
        a fresh one's with neither window."""
        usage.receive(_reading(answer=usage_answer(40)))
        usage.receive(
            ControllerUsageReading.model_validate(
                {
                    "takenAt": None,
                    "stale": True,
                    "staleReason": "endpoint-error",
                    "windows": [],
                    "answer": usage_answer(55),
                }
            )
        )
        usage.receive(_reading(None, minutes=10, answer=usage_answer(56)))

        assert _limits(week) == HERONS

    def test_none_where_the_figures_first_came_without_one(
        self, usage: UsageService, week: WeekUsageService
    ) -> None:
        usage.receive(_reading())
        usage.receive(_reading(answer=usage_answer(40)))

        assert (_limits(week), _products(week)) == ([("week", 0.4)], [])


class TestAhead:
    def test_the_one_given_is_there_by_its_id(
        self,
        session: Session,
        person: User,
        usage: UsageService,
        week: WeekUsageService,
    ) -> None:
        usage.receive(_reading())
        given = _overrule(session, person, kind=RUN_OUT, target=None, ahead=True)

        read = _read(week)

        assert read["stops_at"] is None
        assert read["ahead"] == {
            "ahead_of": 0.9,
            "offers": [
                {"kind": "allowance", "target": 0.95},
                {"kind": "run_out", "target": None},
            ],
            "given": {"id": given.id, "kind": "run_out"},
        }

    def test_at_the_second_limit_run_out_is_all_there_is(
        self,
        session: Session,
        person: User,
        usage: UsageService,
        week: WeekUsageService,
    ) -> None:
        usage.receive(_reading(0.96))
        _overrule(session, person, target=0.98)

        read = _read(week)

        assert read["stops_at"] == 0.98
        assert read["ahead"] == {
            "ahead_of": 0.98,
            "offers": [{"kind": "run_out", "target": None}],
            "given": None,
        }

    def test_none_while_the_weeks_halt_holds(
        self, usage: UsageService, week: WeekUsageService
    ) -> None:
        usage.receive(_reading(0.93))

        read = _read(week)

        assert (read["share"], read["stops_at"], read["ahead"]) == (0.93, 0.9, None)


class _Quiet:
    """What the watcher asks of the session start and of the halt files."""

    def ask(self) -> None:
        pass

    release_held = send_nudges = hard_stop = request = ask


@pytest.fixture
def watcher(
    container: ServiceContainer, supervise: Supervise, usage: UsageService
) -> UsageWatcher:
    """A watcher of its own on the usage service of the test."""
    quiet = providers.Object(_Quiet())
    container.session_start_service.override(quiet)
    container.halt_file_service.override(quiet)
    return UsageWatcher(
        container=container,
        supervisor=supervise(container)[0],
        usage_service=usage,
        usage_halts=HALTS,
    )


@pytest.fixture
def tabs(
    container: ServiceContainer, person: User, service_user: User
) -> Generator[dict[str, SSEConnection]]:
    """A connection of two persons, and of the service user."""
    manager: SSEConnectionManager = container.sse_connection_manager()
    ben = put_person(container, "ben", "Ben Example")
    opened = {
        "ada": manager.on_connect("ada-1", person.subject),
        "ben": manager.on_connect("ben-1", ben.subject),
        "fleet": manager.on_connect("fleet-1", service_user.subject),
    }
    yield opened
    for connection in opened.values():
        manager.on_disconnect(connection)


def _told(connection: SSEConnection) -> list[dict[str, Any]]:
    """The week's usage told on the connection since last read, each as told."""
    told = []
    while True:
        try:
            frame = connection.next_frame(timeout=0)
        except Empty:
            return told
        assert frame is not None
        event = json.loads(frame.removeprefix("data: "))
        if event["type"] == "usage_changed":
            told.append(event["payload"])


class TestTold:
    """Each moment the week's usage moves, no halt holding but where one is
    said to."""

    def test_every_recorded_reading_tells_every_person_what_the_read_says(
        self,
        usage: UsageService,
        week: WeekUsageService,
        watcher: UsageWatcher,
        tabs: dict[str, SSEConnection],
    ) -> None:
        usage.receive(_reading(answer=usage_answer()))
        first = _read(week)
        heard = {name: _told(tab) for name, tab in tabs.items()}
        # A poll that moves its `taken_at` alone.
        usage.receive(_reading(minutes=10, answer=usage_answer()))
        usage.receive(_reading(minutes=10, stale=True, answer=usage_answer()))
        stale = _read(week)

        assert heard == {"ada": [first], "ben": [first], "fleet": []}
        assert _told(tabs["ada"]) == [first, stale]
        assert stale["as_of"] == "2031-03-09T18:30:00Z"

    def test_a_reading_not_recorded_or_without_figures_tells_nothing(
        self,
        session: Session,
        usage: UsageService,
        watcher: UsageWatcher,
        tabs: dict[str, SSEConnection],
    ) -> None:
        usage.receive(_reading(answer=usage_answer()))
        _told(tabs["ada"])

        usage.receive(_reading(answer=usage_answer()))
        usage.receive(_reading(None, minutes=10, answer=usage_answer(55)))
        watcher.run_timer(session)

        assert _told(tabs["ada"]) == []

    def test_an_overrule_made_and_its_end_are_told(
        self,
        session: Session,
        person: User,
        usage: UsageService,
        watcher: UsageWatcher,
        tabs: dict[str, SSEConnection],
    ) -> None:
        usage.receive(_reading(0.92))
        _overrule(session, person, target=0.97, made_at=datetime.now(UTC))
        watcher.overruled()
        usage.receive(_reading(0.97, minutes=10))

        assert [(told["share"], told["stops_at"]) for told in _told(tabs["ada"])] == [
            (0.92, 0.9),
            (0.92, 0.97),
            (0.97, 0.9),
        ]

    def test_one_made_ahead_and_taken_back_are_told(
        self,
        session: Session,
        person: User,
        usage: UsageService,
        watcher: UsageWatcher,
        tabs: dict[str, SSEConnection],
    ) -> None:
        usage.receive(_reading())
        _told(tabs["ada"])

        given = _overrule(session, person, target=0.95, ahead=True)
        watcher.preapproved()
        given.ended_at = datetime.now(UTC)
        session.flush()
        watcher.preapproved()

        assert [
            (told["stops_at"], told["ahead"]["given"]) for told in _told(tabs["ada"])
        ] == [(0.95, {"id": given.id, "kind": "allowance"}), (0.9, None)]

    def test_one_made_ahead_that_takes_hold_or_lapses_is_told_as_it_stands_then(
        self,
        session: Session,
        person: User,
        usage: UsageService,
        watcher: UsageWatcher,
        tabs: dict[str, SSEConnection],
    ) -> None:
        usage.receive(_reading())
        _overrule(session, person, target=0.95, made_at=datetime.now(UTC), ahead=True)
        watcher.preapproved()
        _told(tabs["ada"])

        usage.receive(_reading(0.91, minutes=10))
        [taken_hold] = _told(tabs["ada"])
        behind = _overrule(
            session, person, target=0.98, made_at=datetime.now(UTC), ahead=True
        )
        watcher.preapproved()
        [waiting] = _told(tabs["ada"])
        usage.receive(_reading(0.1, minutes=20))
        [lapsed] = _told(tabs["ada"])

        assert (taken_hold["stops_at"], taken_hold["ahead"]["ahead_of"]) == (0.95, 0.95)
        assert taken_hold["ahead"]["given"] is None
        assert waiting["stops_at"] == 0.98
        assert waiting["ahead"]["given"] == {"id": behind.id, "kind": "allowance"}
        assert (lapsed["share"], lapsed["stops_at"]) == (0.1, 0.9)
        assert lapsed["ahead"]["given"] is None

    def test_one_given_in_the_others_place_is_told(
        self,
        session: Session,
        person: User,
        usage: UsageService,
        watcher: UsageWatcher,
        tabs: dict[str, SSEConnection],
    ) -> None:
        usage.receive(_reading())
        first = _overrule(session, person, target=0.95, ahead=True)
        watcher.preapproved()
        _told(tabs["ada"])

        first.ended_at = datetime.now(UTC)
        session.flush()
        second = _overrule(session, person, kind=RUN_OUT, target=None, ahead=True)
        watcher.preapproved()

        [told] = _told(tabs["ada"])
        assert told["stops_at"] is None
        assert told["ahead"]["given"] == {"id": second.id, "kind": "run_out"}

    def test_the_tick_tells_a_stale_week_a_minute_past_its_reset_once(
        self,
        session: Session,
        usage: UsageService,
        watcher: UsageWatcher,
        tabs: dict[str, SSEConnection],
        clock: Callable[[datetime], None],
    ) -> None:
        """No halt holds, and no overrule ends there."""
        usage.receive(_reading(stale=True, answer=usage_answer()))
        _told(tabs["ada"])

        clock(WEEK_RESETS_AT + timedelta(seconds=59))
        watcher.run_timer(session)
        assert _told(tabs["ada"]) == []

        clock(WEEK_RESETS_AT + MINUTE)
        watcher.run_timer(session)
        watcher.run_timer(session)

        [told] = _told(tabs["ada"])
        assert (told["share"], told["as_of"]) == (None, "2031-03-09T18:20:00Z")

    def test_the_first_tick_after_a_start_tells_it(
        self,
        session: Session,
        usage: UsageService,
        watcher: UsageWatcher,
        container: ServiceContainer,
        supervise: Supervise,
        tabs: dict[str, SSEConnection],
    ) -> None:
        """What this process told last is its own, nothing at its start."""
        usage.receive(_reading())
        _told(tabs["ada"])
        restarted = UsageWatcher(
            container=container,
            supervisor=supervise(container)[0],
            usage_service=UsageService(container=container),
            usage_halts=HALTS,
        )

        restarted.run_timer(session)
        restarted.run_timer(session)

        assert [told["share"] for told in _told(tabs["ada"])] == [0.4]


class TestTell:
    def test_of_two_at_once_the_last_sent_is_the_last_read(
        self, week: WeekUsageService, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A reading's and a press's, say, the first held up as it sends."""
        shares = iter([0.4, 0.5])
        read = week.usage()
        monkeypatch.setattr(
            week, "usage", lambda: read.model_copy(update={"share": next(shares)})
        )
        sending, go_on = threading.Event(), threading.Event()
        sent: list[float] = []

        def send(_container: Any, _manager: Any, payload: Any, *_: Any) -> None:
            if payload["share"] == 0.4:
                sending.set()
                assert go_on.wait(WAIT_SECONDS)
            sent.append(payload["share"])

        monkeypatch.setattr(week_usage_module, "tell_every_person", send)
        first = threading.Thread(target=week.tell)
        second = threading.Thread(target=week.tell)
        first.start()
        assert sending.wait(WAIT_SECONDS)
        second.start()
        second.join(0.2)
        go_on.set()
        first.join(WAIT_SECONDS)
        second.join(WAIT_SECONDS)

        assert sent == [0.4, 0.5]


class TestTheRestOfTheAnswer:
    def test_none_of_it_is_in_the_read_the_event_or_the_log(
        self,
        usage: UsageService,
        week: WeekUsageService,
        watcher: UsageWatcher,
        tabs: dict[str, SSEConnection],
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """A mark in every other part of the answer, a limit's and a product's
        included."""
        answer = usage_answer(
            limits=[
                {
                    "kind": "weekly_scoped",
                    "percent": 41,
                    "scope": {"model": {"id": "MARK", "display_name": "Heron"}},
                    "group": "MARK",
                    "severity": "MARK",
                    "MARK": "MARK",
                },
                {"kind": "MARK", "percent": None},
            ],
            seven_day_breakdown={
                "as_of": "MARK",
                "rows": [
                    {
                        "key": "MARK",
                        "display_name": "Workbench",
                        "percent": 70,
                        "percent_of_limit": "MARK",
                    },
                    {"display_name": "MARK"},
                ],
            },
            spend={"MARK": "MARK"},
            MARK=["MARK"],
        )

        with caplog.at_level(logging.DEBUG):
            usage.receive(_reading(answer=answer))

        [told] = _told(tabs["ada"])
        assert told == _read(week)
        assert [limit["model"] for limit in told["limits"]] == ["Heron"]
        assert told["products"] == [{"name": "Workbench", "share": 0.7}]
        assert "MARK" not in json.dumps(told)
        assert "Usage reading" in caplog.text
        for part in ("MARK", "Heron", "Workbench"):
            assert part not in caplog.text
