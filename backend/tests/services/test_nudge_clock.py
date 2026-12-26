"""The clock a halted run's nudge waits by, where no usage halt decides when it
goes (`clock_wait`; F135.8; D379, D381)."""

from datetime import datetime, timedelta
from typing import Any

import pytest
from sqlalchemy.orm import Session as DbSession

from app import models
from app.models import Project, ProjectTransition, Turn, User
from app.models.reference import RecordKind, SessionState, TransitionKind, TurnCause
from app.schemas.timeline_work import LimitWait
from app.services import nudge_clock
from app.services.container import ServiceContainer
from app.services.nudge_clock import ClockWait, clock_wait
from app.services.session_record_service import SessionRecordService
from tests.services.usage_halts.support import HALTS, RECEIVED_AT, _record

START = 0
END = 30
"""When each test's turn began and ended, in minutes."""

AT_ONCE = None

BY_HAND = "halted: before the third badge"


def _at(minutes: float) -> datetime:
    return RECEIVED_AT + timedelta(minutes=minutes)


def _line(resets: str) -> str:
    """The line the workflow's loop prints at a usage limit."""
    return (
        f"halted: P3 — the account's usage limit, {resets}:"
        " You've hit your weekly limit"
    )


def _resets(minutes: float) -> str:
    return _line(f"resets {_at(minutes).isoformat(timespec='minutes')}")


UNREAD = _line("no reset time read")


@pytest.fixture
def run(
    session: DbSession,
    container: ServiceContainer,
    project_session: models.Session,
    monkeypatch: pytest.MonkeyPatch,
) -> "Ended":
    return Ended(session, container, project_session, monkeypatch)


class Ended:
    """A work item's Session whose turns end as a test has them."""

    def __init__(
        self,
        db: DbSession,
        container: ServiceContainer,
        session: models.Session,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        self._db = db
        self._session = session
        self._monkeypatch = monkeypatch
        self._records = SessionRecordService(
            db, container.session_stream_service(), container.session_uses()
        )
        self._turns = 0

    def ends(
        self,
        result: str,
        *,
        cause: TurnCause = TurnCause.BRIEF,
        start: float = START,
        end: float = END,
    ) -> None:
        """Its next turn, sent for `cause`, from `start` to `end`, ended on
        `result`."""
        self._turns += 1
        turn = Turn(
            session_id=self._session.id,
            seq=self._turns,
            message="Rename the badges",
            started_at=_at(start),
            ended_at=_at(end),
            cause_code=cause,
        )
        self._db.add(turn)
        self._db.flush()
        self._records.append(
            self._session.id,
            RecordKind.RESULT,
            payload={"outcome": "success", "isError": False, "result": result},
            turn_id=turn.id,
            raw_offset=self._turns,
            controller_session="claude-1",
        )
        self._session.state_code = SessionState.IDLE
        self._session.nudge_owed_at = turn.ended_at
        self._db.flush()

    def waits(self, now: float) -> ClockWait | None:
        """What its nudge waits for by the clock at `now`."""
        at = _at(now)

        class Clock(datetime):
            @classmethod
            def now(cls, tz: Any = None) -> Any:
                return at

        self._monkeypatch.setattr(nudge_clock, "datetime", Clock)
        return clock_wait(self._db, self._session, HALTS)

    def goes_at(self) -> float | None:
        """The minute its nudge may go at, from its turn's end on; None where
        it waits for nothing by the clock then."""
        if (wait := self.waits(END)) is None:
            return AT_ONCE
        minute = (wait.at - RECEIVED_AT).total_seconds() / 60
        for due in (minute, minute + 1):
            assert self.waits(due - 0.01) == wait
            if self.waits(due) is None:
                return due
        raise AssertionError("it waits past the minute after its time")


def _switched(
    db: DbSession, project: Project, person: User, kind: TransitionKind, minutes: float
) -> None:
    db.add(
        ProjectTransition(
            project_id=project.id,
            kind_code=kind,
            at=_at(minutes),
            by_user_id=person.id,
        )
    )
    db.flush()


def _halted(db: DbSession, start: float, end: float) -> None:
    """The five-hour halt holding from `start` until `end`."""
    _record(db, week=0.1, five_hour=0.8, received_at=_at(start))
    _record(db, week=0.1, five_hour=0.1, received_at=_at(end))


class TestAfterAWorkersTurn:
    @pytest.mark.parametrize(
        ("line", "goes_at"),
        [
            (_resets(90), 91),
            (_resets(31), 32),
            # Inside its minute as the turn ends.
            (_resets(30), 31),
            (_resets(29.5).replace("T09:29+", "T09:29:30+"), 30.5),
            # It came between the loop's halt and the turn's end.
            (_resets(29), AT_ONCE),
            (_resets(10), AT_ONCE),
            (_resets(-10), AT_ONCE),
            (UNREAD, 90),
            (_line("resets 11am"), 90),
            (_line("resets 2026-10-08T11:00"), 90),
            (_line("resets 2026-13-40T11:00+00:00"), 90),
            (BY_HAND, AT_ONCE),
        ],
        ids=[
            "a reset ahead",
            "a minute ahead",
            "at the turn's end",
            "half a minute before it",
            "a minute before it",
            "during the turn",
            "before the turn",
            "no reset time read",
            "no ISO time",
            "no offset",
            "no such day",
            "no limit",
        ],
    )
    def test_it_goes_a_minute_after_the_reset_named_or_an_hour_after_the_end(
        self, run: Ended, line: str, goes_at: float | None
    ) -> None:
        run.ends(line)

        assert run.goes_at() == goes_at

    def test_the_wait_names_the_reset_or_the_next_try(self, run: Ended) -> None:
        run.ends(_resets(90))
        assert run.waits(END) == ClockWait(_at(90), LimitWait.RESET)

        run.ends(UNREAD)
        assert run.waits(END) == ClockWait(_at(90), LimitWait.RETRY)

    @pytest.mark.parametrize("line", [_resets(90), UNREAD, BY_HAND])
    def test_a_halt_that_held_as_the_turn_ended_decides_whatever_the_line_names(
        self, session: DbSession, run: Ended, line: str
    ) -> None:
        """D379: its lift decides, also where it came before the clock's
        time."""
        _halted(session, 20, 40)
        run.ends(line)

        assert run.waits(END) is None
        assert run.waits(41) is None

    @pytest.mark.parametrize(("start", "end"), [(10, 20), (40, 50)])
    def test_a_halt_at_another_moment_leaves_it_to_the_clock(
        self, session: DbSession, run: Ended, start: float, end: float
    ) -> None:
        _halted(session, start, end)
        run.ends(_resets(90))

        assert run.goes_at() == 91

    def test_a_pause_as_the_turn_ended_is_no_such_halt(
        self, session: DbSession, run: Ended, project: Project, person: User
    ) -> None:
        _switched(session, project, person, TransitionKind.PAUSED, 20)
        run.ends(_resets(90))

        assert run.goes_at() == 91


class TestAfterItsNudgesTurn:
    """No run is woken in a loop."""

    @pytest.mark.parametrize(
        ("line", "goes_at", "limit"),
        [
            (_resets(-1), 90, LimitWait.RETRY),
            (_resets(START), 90, LimitWait.RETRY),
            (_resets(10), AT_ONCE, None),
            (_resets(90), 91, LimitWait.RESET),
            (UNREAD, 90, LimitWait.RETRY),
            (BY_HAND, 90, None),
        ],
        ids=[
            "the reset it waited for",
            "one as it began",
            "one during it",
            "one ahead",
            "no reset time read",
            "no limit",
        ],
    )
    def test_it_waits_an_hour_where_the_line_gives_nothing_new_to_wait_for(
        self,
        run: Ended,
        line: str,
        goes_at: float | None,
        limit: LimitWait | None,
    ) -> None:
        run.ends(line, start=-40, end=-20)
        run.ends(line, cause=TurnCause.NUDGE)

        assert run.goes_at() == goes_at
        wait = run.waits(END)
        assert (None if wait is None else wait.limit) == limit

    @pytest.mark.parametrize("line", [_resets(-1), BY_HAND])
    @pytest.mark.parametrize("held", ["halt", "pause"])
    def test_a_halt_or_a_pause_that_held_during_it_and_lifted_is_a_new_one(
        self,
        session: DbSession,
        run: Ended,
        project: Project,
        person: User,
        line: str,
        held: str,
    ) -> None:
        """D379: "even if the halt lifted before the turn ended"."""
        if held == "halt":
            _halted(session, 10, 20)
        else:
            _switched(session, project, person, TransitionKind.PAUSED, 10)
            _switched(session, project, person, TransitionKind.RESUMED, 20)
        run.ends(line, cause=TurnCause.NUDGE)

        assert run.goes_at() is AT_ONCE

    @pytest.mark.parametrize("held", ["halt", "pause"])
    def test_one_that_lifted_before_it_began_is_none(
        self,
        session: DbSession,
        run: Ended,
        project: Project,
        person: User,
        held: str,
    ) -> None:
        if held == "halt":
            _halted(session, -20, -10)
        else:
            _switched(session, project, person, TransitionKind.PAUSED, -20)
            _switched(session, project, person, TransitionKind.RESUMED, -10)
        run.ends(BY_HAND, cause=TurnCause.NUDGE)

        assert run.goes_at() == 90

    def test_a_persons_resume_begins_anew(self, run: Ended) -> None:
        """A turn no nudge sent has had none yet."""
        run.ends(_resets(-1), cause=TurnCause.RESUME)

        assert run.goes_at() is AT_ONCE
