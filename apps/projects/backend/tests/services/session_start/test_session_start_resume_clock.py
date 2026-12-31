"""The nudge of a run that a usage limit cut off while no usage halt of
Pilot's held: it goes by the clock, a minute after the reset its `halted:` line
names, or an hour after its turn's end (`nudge_clock`; F135.8; D381). The run
stands meanwhile as one that waits out a halt does: open, in no slot, its
environment kept."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.agents.environment_free import freedom
from app.agents.models import Environment as AgentsEnvironment
from app.models import Hold, Project, User
from app.models.reference import SessionState, TransitionKind, TurnCause
from app.services import nudge_clock
from app.services.container import ServiceContainer
from app.services.relay_service import CONTINUE
from app.services.session_start_held import START_JOB
from app.services.session_start_resume import NUDGE, NUDGE_KEY
from app.services.session_start_service import SessionStartService
from app.utils.after_commit import clear_after_commit_callbacks
from tests.services.session_start.support import (
    _env,
    _read,
    _Recording,
    _run,
    _services,
    _turns,
    _usage,
)
from tests.services.session_start.support_runs import (
    HALTED,
    _done,
    _named,
    _nudge,
    _nudges_asked,
    _running,
    _transition,
    _turn_ends,
)
from tests.support.supervisor import Supervise

pytestmark = pytest.mark.usefixtures("store")

UNREAD = (
    "halted: P3 — the account's usage limit, no reset time read: You've hit your limit"
)


def _names(reset: datetime) -> str:
    """A last message on the line that names a usage limit's `reset`."""
    return (
        "Two of the four badges are renamed.\n\nhalted: P3 — the account's usage"
        f" limit, resets {reset.isoformat()}: You've hit your limit"
    )


def _in(minutes: float) -> datetime:
    return datetime.now(UTC) + timedelta(minutes=minutes)


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> Callable[[datetime], None]:
    """Sets the nudges' clock to a time, the real one until then."""

    def set_to(at: datetime) -> None:
        class Clock(datetime):
            @classmethod
            def now(cls, tz: Any = None) -> Any:
                return at

        monkeypatch.setattr(nudge_clock, "datetime", Clock)

    return set_to


def _cut_off(
    starts: SessionStartService,
    fake: _Recording,
    db: DbSession,
    project: Project,
    result: str,
) -> models.Session:
    """A work item whose turn ended on `result`, its line: open, `idle`, its
    nudge owed."""
    run = _running(starts, db, project)
    _named(fake, run)
    _turn_ends(starts, fake, run, "success", result)
    clear_after_commit_callbacks()
    run = _read(db, run.id)
    assert (run.state_code, run.nudge_owed_at) == (
        SessionState.IDLE,
        _ended_at(db, run),
    )
    return run


def _ended_at(db: DbSession, run: models.Session) -> datetime:
    ended_at = _turns(db, run.id)[-1].ended_at
    assert ended_at is not None
    return ended_at


def _nudged(starts: SessionStartService, db: DbSession, run: models.Session) -> bool:
    """Whether the nudges' loop's run carries it on."""
    _nudge(starts)
    clear_after_commit_callbacks()
    return _read(db, run.id).state_code == SessionState.STARTING


class TestWhenItGoes:
    def test_it_goes_a_minute_after_the_reset_and_not_before(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        clock: Callable[[datetime], None],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """The tick asks for the loop once the minute has passed."""
        reset = _in(90)
        run = _cut_off(starts, fake, session, project, _names(reset))
        asked = _nudges_asked(starts, monkeypatch)

        for at in (reset - timedelta(minutes=80), reset + timedelta(seconds=59)):
            clock(at)
            starts.run_nudge_timer(session)
            assert _nudged(starts, session, run) is False
        assert asked == []

        clock(reset + timedelta(minutes=1))
        starts.run_nudge_timer(session)
        assert asked == [f"{START_JOB}:{NUDGE_KEY}"]
        assert _nudged(starts, session, run) is True

        _, nudged = _turns(session, run.id)
        assert (nudged.message, nudged.cause_code) == (NUDGE, TurnCause.NUDGE)
        assert _read(session, run.id).nudge_owed_at is None

    @pytest.mark.parametrize("since", [1, 45], ids=["a minute", "45 minutes"])
    def test_a_reset_that_came_before_the_turn_ended_holds_it_no_more(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        since: int,
    ) -> None:
        run = _cut_off(starts, fake, session, project, _names(_in(-since)))

        assert _nudged(starts, session, run) is True

    def test_one_with_no_reset_read_goes_an_hour_after_its_turns_end(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        clock: Callable[[datetime], None],
    ) -> None:
        run = _cut_off(starts, fake, session, project, UNREAD)
        hour = _ended_at(session, run) + timedelta(hours=1)

        clock(hour - timedelta(seconds=1))
        assert _nudged(starts, session, run) is False
        clock(hour)
        assert _nudged(starts, session, run) is True

    def test_the_wait_is_read_again_under_the_runs_lock(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        """A nudge that went meanwhile may have ended on a line of its own
        since the loop read what is owed."""
        run = _cut_off(starts, fake, session, project, UNREAD)

        starts._nudge_one(session, run.id)

        assert _read(session, run.id).nudge_owed_at is not None

    def test_a_halt_that_held_as_the_turn_ended_decides_by_its_lift(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        run = _running(starts, session, project)
        _named(fake, run)
        _usage(session, week=0.95, five_hour=0.1)
        _turn_ends(starts, fake, run, "success", _names(_in(90)))
        clear_after_commit_callbacks()
        assert _nudged(starts, session, run) is False

        _usage(session, week=0.5, five_hour=0.1)

        assert _nudged(starts, session, run) is True

    @pytest.mark.parametrize("held", ["halt", "pause"])
    def test_a_halt_or_a_pause_that_begins_meanwhile_holds_it_too(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
        clock: Callable[[datetime], None],
        held: str,
    ) -> None:
        reset = _in(90)
        run = _cut_off(starts, fake, session, project, _names(reset))
        if held == "halt":
            _usage(session, week=0.95, five_hour=0.1)
        else:
            _transition(session, project, person, TransitionKind.PAUSED)
        clock(reset + timedelta(hours=1))
        assert _nudged(starts, session, run) is False

        if held == "halt":
            _usage(session, week=0.5, five_hour=0.1)
        else:
            _transition(session, project, person, TransitionKind.RESUMED)
        # Its lift brings the nudge no sooner than the clock does.
        clock(reset)
        assert _nudged(starts, session, run) is False
        clock(reset + timedelta(hours=1))
        assert _nudged(starts, session, run) is True

    def test_one_in_a_paused_project_waits_for_the_resume_and_the_clock(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
        clock: Callable[[datetime], None],
    ) -> None:
        """The pause that held as the turn ended is no halt of Pilot's, and
        the limit is what stopped the run."""
        reset = _in(90)
        run = _running(starts, session, project)
        _named(fake, run)
        _transition(session, project, person, TransitionKind.PAUSED)
        _turn_ends(starts, fake, run, "success", _names(reset))
        clear_after_commit_callbacks()
        _transition(session, project, person, TransitionKind.RESUMED)
        assert _nudged(starts, session, run) is False

        clock(reset + timedelta(minutes=1))

        assert _nudged(starts, session, run) is True
        assert _turns(session, run.id)[-1].message == NUDGE

    def test_the_wait_holds_across_a_restart(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        supervise: Supervise,
        clock: Callable[[datetime], None],
    ) -> None:
        """A process of its own reads it from the record alone."""
        reset = _in(90)
        run = _cut_off(starts, fake, session, project, _names(reset))

        again = _services(container, supervise)[0]

        assert _nudged(again, session, run) is False
        clock(reset + timedelta(minutes=1))
        assert _nudged(again, session, run) is True


class TestNoLoop:
    """A nudge's own turn that ends on the line again, giving nothing new to
    wait for, is tried again an hour after its end."""

    @pytest.mark.parametrize("line", ["the same reset", "no limit"])
    def test_the_same_stop_is_met_once_an_hour(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        clock: Callable[[datetime], None],
        line: str,
    ) -> None:
        result = _names(_in(-5)) if line == "the same reset" else HALTED
        run = _cut_off(starts, fake, session, project, result)
        assert _nudged(starts, session, run) is True

        for nudges in (1, 2):
            _run(starts, run)
            _turn_ends(starts, fake, _read(session, run.id), "success", result)
            clear_after_commit_callbacks()
            hour = _ended_at(session, run) + timedelta(hours=1)
            clock(hour - timedelta(seconds=1))
            assert _nudged(starts, session, run) is False
            assert len(_turns(session, run.id)) == nudges + 1

            clock(hour)
            assert _nudged(starts, session, run) is True

        assert [turn.cause_code for turn in _turns(session, run.id)] == [
            TurnCause.BRIEF,
            TurnCause.NUDGE,
            TurnCause.NUDGE,
            TurnCause.NUDGE,
        ]


class TestHowItStands:
    def test_it_stays_open_in_no_slot_its_environment_kept_and_no_hold(
        self,
        slotted: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        run = _cut_off(slotted, fake, session, project, _names(_in(90)))

        assert _done(session, run.id)[0] is False
        assert slotted._slots.filled(session, [project.id]) == {}
        env_id = _env(session, run.id)
        assert env_id not in session.scalars(
            select(AgentsEnvironment.id).where(*freedom())
        )
        assert (
            session.scalars(select(Hold).where(Hold.session_id == run.id)).all() == []
        )
        # Its project's one slot goes to another.
        _running(slotted, session, project)

    def test_stop_and_then_resume_starts_it_at_once(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        """The person's way when the limit lifts sooner."""
        run = _cut_off(starts, fake, session, project, _names(_in(90)))
        env_id = _env(session, run.id)

        stopped = starts.stop(session, run.id, person)
        assert (stopped.state_code, stopped.nudge_owed_at) == (
            SessionState.STOPPED,
            None,
        )
        resumed = starts.resume(session, run.id)
        assert resumed.state_code == SessionState.STARTING
        clear_after_commit_callbacks()
        _run(starts, resumed)

        run = _read(session, run.id)
        assert (run.state_code, run.environment_id) == (SessionState.RUNNING, env_id)
        assert _turns(session, run.id)[-1].message == CONTINUE == fake.sent[-1]
