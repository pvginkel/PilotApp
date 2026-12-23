"""A Usage Reading without figures, recorded for the usage endpoint's answer
alone, coming while a halt holds, while an overrule holds and after an
overrule's end: each goes on as if it had not come (F135.10; DB 266, 268, 274,
642). And the halts' reads leave the answers out (DB 709)."""

import json
from collections.abc import Generator
from datetime import timedelta
from queue import Empty

import pytest
from dependency_injector import providers
from sqlalchemy.orm import Session

from app.models import User
from app.models.reference import OverruleKind
from app.services.container import ServiceContainer
from app.services.controller_shapes import ControllerUsageReading
from app.services.quota_wall import quota_back, verdict
from app.services.sse_connection_manager import SSEConnection, SSEConnectionManager
from app.services.usage_halts import Halt, Offer, UsageWatcher
from app.services.usage_service import UsageService
from tests.services.usage_halts.support import (
    COOPERATIVE,
    HALTS,
    RECEIVED_AT,
    WEEK,
    WEEK_RESETS_AT,
    _Clock,
    _halts,
    _overrule,
    _record,
)
from tests.support.statements import sent
from tests.support.supervisor import Supervise
from tests.support.usage_answers import usage_answer

ALLOWANCE = OverruleKind.ALLOWANCE

MINUTE = timedelta(minutes=1)


@pytest.fixture(params=[False, True], ids=["fresh", "stale"])
def unread(request: pytest.FixtureRequest) -> bool:
    """Whether the reading without figures is stale: an answer the controller
    could not read, or, fresh, one with neither window."""
    stale: bool = request.param
    return stale


def _without_figures(db: Session, minutes: int, *, stale: bool) -> None:
    _record(
        db,
        stale=stale,
        received_at=RECEIVED_AT + minutes * MINUTE,
        answer={"note": "Heron"},
    )


class TestWhileAHaltHolds:
    def test_it_holds_on_at_the_last_figures(
        self, session: Session, unread: bool
    ) -> None:
        held = _record(session, week=0.92)
        _without_figures(session, 10, stale=unread)

        assert HALTS.holding(session) == (WEEK,)
        assert HALTS.halts(session) == [
            Halt(
                WEEK,
                0.92,
                held.received_at,
                held.taken_at,
                False,
                Offer(ALLOWANCE, 0.97),
                COOPERATIVE,
            )
        ]
        assert HALTS.offer(session) == Offer(ALLOWANCE, 0.97)
        assert HALTS.week_halt_stands(session)

    def test_it_ends_no_run_of_the_readings_that_hold_it(
        self, session: Session, unread: bool
    ) -> None:
        held = _record(session, week=0.92)
        _without_figures(session, 10, stale=unread)
        _record(session, week=0.93, received_at=RECEIVED_AT + 20 * MINUTE)

        assert [halt.since for halt in HALTS.halts(session)] == [held.received_at]

    def test_a_stale_one_lifts_at_its_minute(
        self, session: Session, clock: type[_Clock], unread: bool
    ) -> None:
        _record(session, week=0.92, stale=True)
        _without_figures(session, 10, stale=unread)
        clock.at = WEEK_RESETS_AT + MINUTE - timedelta(seconds=1)
        before = HALTS.holding(session)

        clock.at = WEEK_RESETS_AT + MINUTE

        assert (before, HALTS.holding(session)) == ((WEEK,), ())


class TestWhileAnOverruleHolds:
    def test_it_holds_on(self, session: Session, person: User, unread: bool) -> None:
        _record(session, week=0.92)
        _overrule(session, person, target=0.97)
        _without_figures(session, 10, stale=unread)

        assert HALTS.decide(session) is False
        assert HALTS.holding(session) == ()

    def test_one_made_after_a_drop_is_not_ended_by_it(
        self, session: Session, person: User, unread: bool
    ) -> None:
        _record(session, week=0.96)
        _record(session, week=0.92, received_at=RECEIVED_AT + MINUTE)
        _overrule(session, person, target=0.97)
        _without_figures(session, 10, stale=unread)

        assert HALTS.decide(session) is False

    def test_a_drop_from_the_figures_before_it_ends_the_overrule(
        self, session: Session, person: User, unread: bool
    ) -> None:
        _record(session, week=0.92)
        made = _overrule(session, person, target=0.97)
        _without_figures(session, 10, stale=unread)
        _record(session, week=0.91, received_at=RECEIVED_AT + 20 * MINUTE)

        assert HALTS.decide(session) is True
        assert made.ended_at is not None

    def test_a_stale_week_before_it_ends_the_overrule_at_its_minute(
        self, session: Session, clock: type[_Clock], person: User, unread: bool
    ) -> None:
        _record(session, week=0.92, stale=True)
        made = _overrule(session, person, target=0.97)
        _without_figures(session, 10, stale=unread)
        clock.at = WEEK_RESETS_AT + MINUTE

        assert HALTS.decide(session) is True
        assert made.ended_at is not None


class TestAfterAnOverrulesEnd:
    @pytest.mark.parametrize(("at_end", "stands"), [(0.97, True), (0.02, False)])
    def test_whether_the_halt_held_is_the_last_figures_to_say(
        self, session: Session, person: User, unread: bool, at_end: float, stands: bool
    ) -> None:
        """At the end, the reading without figures the latest received."""
        _record(session, week=0.92)
        _record(session, week=at_end, received_at=RECEIVED_AT + 10 * MINUTE)
        _without_figures(session, 12, stale=unread)
        _overrule(session, person, ended_at=RECEIVED_AT + 15 * MINUTE)

        assert _halts().week_halt_stands(session) is stands

    def test_one_received_since_holds_none(
        self, session: Session, person: User, unread: bool
    ) -> None:
        halts = _halts()
        _record(session, week=0.02)
        _overrule(session, person, ended_at=RECEIVED_AT + 10 * MINUTE)
        _without_figures(session, 20, stale=unread)
        after_it = halts.week_halt_stands(session)
        _record(session, week=0.92, received_at=RECEIVED_AT + 30 * MINUTE)

        assert (after_it, halts.week_halt_stands(session)) == (False, True)

    def test_the_halt_held_again_began_at_the_end(
        self, session: Session, person: User, unread: bool
    ) -> None:
        _record(session, week=0.92)
        ended = _overrule(session, person, ended_at=RECEIVED_AT + 10 * MINUTE).ended_at
        _without_figures(session, 20, stale=unread)

        assert [halt.since for halt in HALTS.halts(session)] == [ended]


class _Asked:
    """What the watcher asks of the session start and of the halt files."""

    def __init__(self) -> None:
        self.times = 0

    def ask(self) -> None:
        self.times += 1

    release_held = send_nudges = hard_stop = request = ask


@pytest.fixture
def asked(container: ServiceContainer) -> _Asked:
    asked = _Asked()
    container.session_start_service.override(providers.Object(asked))
    container.halt_file_service.override(providers.Object(asked))
    return asked


@pytest.fixture
def connection(container: ServiceContainer, person: User) -> Generator[SSEConnection]:
    manager: SSEConnectionManager = container.sse_connection_manager()
    assert person.subject is not None
    opened = manager.on_connect("ada-1", person.subject)
    yield opened
    manager.on_disconnect(opened)


class TestWatcher:
    def test_it_turns_nothing_and_tells_nothing(
        self,
        container: ServiceContainer,
        supervise: Supervise,
        session: Session,
        asked: _Asked,
        connection: SSEConnection,
    ) -> None:
        usage = UsageService(container=container)
        watcher = UsageWatcher(
            container=container,
            supervisor=supervise(container)[0],
            usage_service=usage,
            usage_halts=HALTS,
        )
        usage.receive(_served(0.92))
        conditions = connection.next_frame(timeout=0)
        assert conditions is not None
        assert [
            condition["code"]
            for condition in json.loads(conditions.removeprefix("data: "))["payload"][
                "conditions"
            ]
        ] == ["week_halt"]
        week = connection.next_frame(timeout=0)
        assert week is not None
        assert json.loads(week.removeprefix("data: "))["payload"]["share"] == 0.92
        turned = asked.times

        usage.receive(_served(None))
        watcher.run_timer(session)

        assert asked.times == turned
        with pytest.raises(Empty):
            connection.next_frame(timeout=0)


def _served(week: float | None) -> ControllerUsageReading:
    """A fresh reading as the controller serves it, with neither window where
    `week` is None."""
    return ControllerUsageReading.model_validate(
        {
            "takenAt": (RECEIVED_AT + (0 if week else 10) * MINUTE).isoformat(),
            "stale": False,
            "staleReason": None,
            "windows": [
                {
                    "window": "seven_day",
                    "share": week,
                    "resetsAt": WEEK_RESETS_AT.isoformat(),
                }
            ]
            if week
            else [],
            "answer": {"note": "Heron"},
        }
    )


class TestReads:
    def test_what_decides_on_the_usage_reads_no_answer(
        self, session: Session, person: User
    ) -> None:
        for nth, week in enumerate((0.92, 0.99, 0.93)):
            _record(
                session,
                week=week,
                received_at=RECEIVED_AT + nth * 10 * MINUTE,
                answer=usage_answer(),
            )
        _overrule(session, person, ended_at=RECEIVED_AT + 10 * MINUTE)
        session.expire_all()
        with sent(session) as before:
            HALTS.halts(session)
            HALTS.offer(session)
            _halts().week_halt_stands(session)
            quota_back(session)
            verdict(session, RECEIVED_AT)
        _overrule(session, person, made_at=RECEIVED_AT + 15 * MINUTE)
        with sent(session) as holding:
            assert HALTS.decide(session) is True

        texts = before.texts + holding.texts
        assert any("FROM usage_readings" in text for text in texts)
        assert not any("answer" in text for text in texts)
