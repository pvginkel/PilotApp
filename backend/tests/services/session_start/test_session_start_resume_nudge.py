"""The nudge owed to a work item the hard stop stopped or whose turn ended on a
`halted:` line (F135.3, F141.3; DB 232), and to a work item's or a job's turn
that died at the quota wall (the ruling on the wall; DB 266). Nothing of a
finished or an archived project starts (F5.1, F128.1).
`test_session_start_resume_halted.py` has what a halted run waits for and which
words its nudge carries."""

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from flask import Flask
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.database import scoped_session
from app.engine.bus import EngineEvent, ProjectChanged, WorkMoved
from app.exceptions import InvalidOperationException
from app.models import Environment, Item, Project, UsageReading, User, WindowShare
from app.models.reference import (
    ProjectState,
    SessionState,
    TransitionKind,
    TurnCause,
    UsageWindow,
    WorkTrigger,
)
from app.schemas.timeline_work import HeldReason
from app.services.container import ServiceContainer
from app.services.job_service import NEXT_TITLE
from app.services.relay_service import CONTINUE
from app.services.session_start_held import START_JOB
from app.services.session_start_resume import (
    NUDGE,
    NUDGE_AFTER_A_PAUSE,
    NUDGE_AFTER_A_STOP,
    NUDGE_KEY,
)
from app.services.session_start_service import SessionStartService
from app.services.start_gate import queued
from app.services.supervisor import LoopHandle
from app.services.timeline_status import work_status
from app.services.turn_end_read_service import READ_JOB
from app.utils.after_commit import clear_after_commit_callbacks
from tests.services.session_start.support import (
    BRIEF,
    _committed,
    _committed_env,
    _committed_project,
    _committed_work,
    _env,
    _job,
    _moves,
    _read,
    _Recording,
    _release,
    _run,
    _services,
    _start_work,
    _turns,
    _usage,
)
from tests.services.session_start.support_runs import (
    HALTED,
    _halted_end,
    _hard_stop,
    _jobs_after,
    _named,
    _naming,
    _nudge,
    _nudges_asked,
    _running,
    _transition,
    _turn_ends,
    _walled_end,
    _walled_job,
)
from tests.support.estimates import ESTIMATES
from tests.support.fake_controller import raw_turn
from tests.support.supervisor import Supervise, wait_until

pytestmark = pytest.mark.usefixtures("store")


def _stale(db: DbSession, *, week: float, reset_ago: timedelta) -> None:
    """A stale Usage Reading recorded now, its week's reset `reset_ago`."""
    now = datetime.now(UTC)
    reading = UsageReading(taken_at=now, received_at=now, stale=True)
    db.add(reading)
    db.flush()
    db.add_all(
        [
            WindowShare(
                reading_id=reading.id,
                window_code=UsageWindow.SEVEN_DAY,
                share=week,
                resets_at=now - reset_ago,
            ),
            WindowShare(
                reading_id=reading.id,
                window_code=UsageWindow.FIVE_HOUR,
                share=0.1,
                resets_at=now + timedelta(hours=1),
            ),
        ]
    )
    db.flush()


class TestNudge:
    """The nudge (F135.3, F141.3; DB 232; V04, V07, V23, V25): owed to a work
    item whose turn ended on a `halted:` line, or that the hard stop stopped,
    it carries the run on as a Resume does, a server Turn through the gate,
    once nothing holds it."""

    def test_a_reading_that_lifts_the_halt_lets_it_carry_the_run_on(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        engine_events: list[EngineEvent],
    ) -> None:
        halted = _halted_end(starts, fake, session, project)
        env_id, name = _env(session, halted.id), halted.controller_session
        _nudge(starts)
        assert _read(session, halted.id).nudge_owed_at is not None
        assert len(_turns(session, halted.id)) == 1

        _usage(session, week=0.5, five_hour=0.1)
        engine_events.clear()
        _nudge(starts)

        run = _read(session, halted.id)
        assert (run.state_code, run.nudge_owed_at) == (SessionState.STARTING, None)
        _, nudged = _turns(session, run.id)
        assert nudged.cause_code is TurnCause.NUDGE
        assert (nudged.seq, nudged.message, nudged.author_user_id) == (
            2,
            NUDGE,
            None,
        )
        assert (run.turns, run.turn_started_at, run.turn_ended_at) == (
            2,
            nudged.started_at,
            None,
        )
        assert WorkMoved(project.id, run.id) in _moves(engine_events)
        # Its start loop asked for once its transaction committed: a second
        # ask of it is none.
        assert not starts._supervisor.start_loop(
            START_JOB, lambda handle: None, key=str(run.id)
        )

        _run(starts, run)

        run = _read(session, run.id)
        assert run.state_code == SessionState.RUNNING
        # The same run on its conversation: its controller session, its
        # environment, one item.
        assert (run.controller_session, run.environment_id) == (name, env_id)
        assert fake.sent[-1] == NUDGE
        assert session.get_one(Item, run.id).done_at is None

    def test_the_run_is_done_at_the_nudges_normal_end_its_job_placed_then(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        """The ruling on a normal end: done at its first normal turn end
        without the line, its documents read and the job after its turn
        placed then, not at the halted end (decision 44)."""
        halted = _halted_end(starts, fake, session, project)
        assert _jobs_after(session, halted.id) == []
        _usage(session, week=0.5, five_hour=0.1)
        _nudge(starts)
        clear_after_commit_callbacks()
        _run(starts, _read(session, halted.id))

        _turn_ends(starts, fake, _read(session, halted.id), "success")

        run = _read(session, halted.id)
        _, nudged = _turns(session, run.id)
        assert (run.state_code, run.nudge_owed_at) == (SessionState.IDLE, None)
        item = session.get_one(Item, run.id, populate_existing=True)
        assert (item.done_at, item.done_cause_code) == (nudged.ended_at, "turn_ended")
        [job] = _jobs_after(session, run.id)
        assert session.get_one(Item, job).title == NEXT_TITLE

    def test_a_document_registered_in_the_halted_turn_is_read_at_the_nudges_normal_end(
        self,
        starts: SessionStartService,
        fake: _Recording,
        container: ServiceContainer,
        session: DbSession,
        project: Project,
    ) -> None:
        """V23: the run's documents are read at its first normal turn end,
        one it registered in the turn that halted among them,
        and the job after its turn waits for the read (decision 44; design 3
        D2)."""
        run = _running(starts, session, project)
        _named(fake, run)
        container.document_service().register(project, run, "/work/Example/notes.md")
        _usage(session, week=0.95, five_hour=0.1)
        _turn_ends(starts, fake, run, "success", HALTED)
        halted = _read(session, run.id)
        assert halted.nudge_owed_at is not None
        _usage(session, week=0.5, five_hour=0.1)
        _nudge(starts)
        clear_after_commit_callbacks()
        _run(starts, _read(session, halted.id))

        _turn_ends(starts, fake, _read(session, halted.id), "success")

        item = session.get_one(Item, halted.id, populate_existing=True)
        assert item.done_cause_code == "turn_ended"
        # Its read loop waits for a STARTUP that never fires here, and a
        # second request of it is none; the job after its turn waits for it.
        assert not starts._supervisor.start_loop(
            READ_JOB, lambda handle: None, key=str(halted.id)
        )
        assert _jobs_after(session, halted.id) == []

    def test_the_stale_fallback_lifts_the_halt_a_minute_past_its_reset(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        """F135.8: a stale reading's window counts as reset a minute past its
        `resets_at`, its halt lifted."""
        halted = _halted_end(starts, fake, session, project)
        _stale(session, week=0.95, reset_ago=timedelta(seconds=30))
        _nudge(starts)
        assert _read(session, halted.id).nudge_owed_at is not None

        _stale(session, week=0.95, reset_ago=timedelta(minutes=2))
        _nudge(starts)

        run = _read(session, halted.id)
        assert (run.state_code, run.nudge_owed_at) == (SessionState.STARTING, None)
        assert _turns(session, run.id)[-1].message == NUDGE

    def test_a_halt_and_the_pause_holding_together_hold_it_until_both_lift(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        halted = _halted_end(starts, fake, session, project)
        _transition(session, project, person, TransitionKind.PAUSED)

        _usage(session, week=0.5, five_hour=0.1)
        _nudge(starts)
        assert _read(session, halted.id).nudge_owed_at is not None

        _usage(session, week=0.95, five_hour=0.1)
        _transition(session, project, person, TransitionKind.RESUMED)
        _nudge(starts)
        assert _read(session, halted.id).nudge_owed_at is not None

        _usage(session, week=0.5, five_hour=0.1)
        _nudge(starts)

        run = _read(session, halted.id)
        assert run.nudge_owed_at is None
        # Halted under the halt, before the pause: worded for the quota.
        assert _turns(session, run.id)[-1].message == NUDGE

    def test_one_halted_under_the_pause_is_nudged_at_its_resume_worded_for_it(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        """F141.3: the pause's nudge, its words read from the Project
        Transitions as they stood when its turn ended (decision 53)."""
        run = _running(starts, session, project)
        _named(fake, run)
        _transition(session, project, person, TransitionKind.PAUSED)
        _turn_ends(starts, fake, run, "success", HALTED)
        assert _read(session, run.id).nudge_owed_at is not None
        _nudge(starts)
        assert _read(session, run.id).nudge_owed_at is not None

        _transition(session, project, person, TransitionKind.RESUMED)
        _nudge(starts)

        run = _read(session, run.id)
        assert (run.state_code, run.nudge_owed_at) == (SessionState.STARTING, None)
        assert _turns(session, run.id)[-1].message == NUDGE_AFTER_A_PAUSE

    def test_the_hard_stops_is_worded_for_the_stop_once_its_stopped_turn_ended(
        self,
        hard_starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        run = _running(hard_starts, session, project)
        _named(fake, run)
        _usage(session, week=0.95, five_hour=0.1)
        _hard_stop(hard_starts)
        clear_after_commit_callbacks()
        _usage(session, week=0.5, five_hour=0.1)

        # Its interrupt still on its way: the next run sends it.
        _nudge(hard_starts)
        assert _read(session, run.id).nudge_owed_at is not None

        _turn_ends(hard_starts, fake, run, "interrupted")
        _nudge(hard_starts)

        run = _read(session, run.id)
        assert (run.state_code, run.nudge_owed_at) == (SessionState.STARTING, None)
        assert _turns(session, run.id)[-1].message == NUDGE_AFTER_A_STOP

    def test_a_persons_resume_while_the_hard_stops_is_owed_stands_in_for_it(
        self,
        hard_starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        """One continuation, never two (DB 232): the Resume clears it, held
        by the halt that still holds, and no nudge follows it."""
        run = _running(hard_starts, session, project)
        _named(fake, run)
        _usage(session, week=0.95, five_hour=0.1)
        _hard_stop(hard_starts)
        _turn_ends(hard_starts, fake, run, "interrupted")
        clear_after_commit_callbacks()

        resumed = hard_starts.resume(session, run.id)
        clear_after_commit_callbacks()

        assert (resumed.state_code, resumed.nudge_owed_at) == (SessionState.HELD, None)
        _usage(session, week=0.5, five_hour=0.1)
        _nudge(hard_starts)
        _release(hard_starts)
        run = _read(session, run.id)
        assert run.state_code == SessionState.STARTING
        assert [turn.message for turn in _turns(session, run.id)] == [BRIEF, CONTINUE]

    def test_it_takes_its_slot_through_the_gate_held_while_none_is_free(
        self,
        container: ServiceContainer,
        fake: _Recording,
        supervise: Supervise,
        session: DbSession,
        project: Project,
    ) -> None:
        """F141.5: the nudge passes the gate as every resume Pilot makes; it
        is sent, and no longer owed, once its Turn is written."""
        starts = _services(container, supervise, project_max=1)[0]
        halted = _halted_end(starts, fake, session, project)
        _usage(session, week=0.5, five_hour=0.1)
        _running(starts, session, project)

        _nudge(starts)

        run = _read(session, halted.id)
        assert (run.state_code, run.nudge_owed_at) == (SessionState.HELD, None)
        assert _turns(session, run.id)[-1].message == NUDGE
        status = work_status(
            session,
            [run.id],
            unreachable=False,
            halts=starts._halts,
            slots=starts._slots,
            estimates=ESTIMATES,
            uses=container.session_uses(),
        )[run.id]
        assert status.held_reason == HeldReason.SLOT

    @pytest.mark.parametrize("closed", ["finished", "archived", "item done"])
    def test_none_goes_to_a_work_item_closed_or_a_project_finished_or_archived(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        closed: str,
    ) -> None:
        """Nothing of such a project starts (F5.1, F128.1), and a Finish
        closes the item, which a Reopen leaves done."""
        halted = _halted_end(starts, fake, session, project)
        _usage(session, week=0.5, five_hour=0.1)
        if closed == "finished":
            project.state_code = ProjectState.FINISHED
        elif closed == "archived":
            project.archived = True
        else:
            item = session.get_one(Item, halted.id)
            item.done_at = datetime.now(UTC)
            item.done_cause_code = "finished"
        session.flush()

        _nudge(starts)

        run = _read(session, halted.id)
        assert run.state_code == SessionState.IDLE
        assert len(_turns(session, run.id)) == 1

    def test_its_line_is_told_again_at_each_release(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        engine_events: list[EngineEvent],
    ) -> None:
        """What holds it is read at display (decision 66): a halt's turn,
        which asks for the release, may move it."""
        halted = _halted_end(starts, fake, session, project)
        heard = len(engine_events)

        _release(starts)

        assert _moves(engine_events[heard:]) == [WorkMoved(project.id, halted.id)]

    def test_a_loop_told_to_stop_sends_no_more(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        halted = _halted_end(starts, fake, session, project)
        _usage(session, week=0.5, five_hour=0.1)
        handle = LoopHandle(f"{START_JOB}:{NUDGE_KEY}")
        handle._request_stop()

        starts.nudge(handle)

        assert _read(session, halted.id).nudge_owed_at is not None


class TestNudgeTimer:
    """The nudges' tick (design 2 §8.2) and the reconcile at STARTUP ask for
    their loop: an owed nudge survives a restart, and one a reading's or a
    resume's ask missed goes at the next tick."""

    def test_the_tick_asks_for_the_loop_while_one_owed_is_held_by_nothing(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        asked = _nudges_asked(starts, monkeypatch)
        starts.run_nudge_timer(session)
        assert asked == []
        _halted_end(starts, fake, session, project)
        # The halted end's own ask.
        asked.clear()
        starts.run_nudge_timer(session)
        assert asked == []

        _usage(session, week=0.5, five_hour=0.1)
        starts.run_nudge_timer(session)

        assert asked == [f"{START_JOB}:{NUDGE_KEY}"]

    def test_the_reconcile_asks_for_the_loop(
        self,
        starts: SessionStartService,
        session: DbSession,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        asked = _nudges_asked(starts, monkeypatch)

        starts._reconcile(session)

        assert asked == [f"{START_JOB}:{NUDGE_KEY}"]


class TestNudgeLoop:
    """The nudge from a process's start, on a database of its own: the run
    halted at its turn's end in one process is carried on by the next, and
    done at the nudge's end (DB 232; V04, V23)."""

    def test_an_owed_nudge_goes_after_a_restart_and_the_run_is_done_at_its_end(
        self,
        committed_app: Flask,
        committed_fake: _Recording,
        supervise: Supervise,
    ) -> None:
        container = committed_app.container
        starts, _, _, coordinator = _services(container, supervise)
        project_id = _committed_project(container)
        coordinator.fire_startup()
        work_id = _committed_work(starts, container, project_id)
        wait_until(
            lambda: _committed(container, work_id).state_code == SessionState.RUNNING,
            "the brief sent",
        )
        env_id = _committed_env(container, work_id)
        name = _committed(container, work_id).controller_session
        assert name is not None
        committed_fake.play(env_id, name, _naming("conv-1"))
        with scoped_session(container) as db:
            db.get_one(models.Session, work_id).conversation_id = "conv-1"
            _usage(db, week=0.95, five_hour=0.1)
        committed_fake.finish(env_id, name, result=HALTED)
        wait_until(
            lambda: _committed(container, work_id).nudge_owed_at is not None,
            "the turn ended halted, its nudge owed",
        )
        coordinator.shutdown()
        with scoped_session(container) as db:
            _usage(db, week=0.5, five_hour=0.1)

        starts, _, _, coordinator = _services(container, supervise)
        coordinator.fire_startup()
        wait_until(
            lambda: _committed(container, work_id).state_code == SessionState.RUNNING,
            "the nudge sent",
        )
        assert committed_fake.sent[-1] == NUDGE
        assert _committed(container, work_id).nudge_owed_at is None
        committed_fake.finish(env_id, name)

        def done() -> bool:
            with scoped_session(container) as db:
                return db.get_one(Item, work_id).done_at is not None

        wait_until(done, "the run done at the nudge's end")
        with scoped_session(container) as db:
            assert len(_jobs_after(db, work_id)) == 1


LIMIT = "Weekly limit reached ∙ resets Jan 4, 12am"


class TestQuotaWall:
    """A work item's or a job's turn that died at the quota wall is nudged
    once a reading confirmed the wall — the one at its end or one after it,
    through the first fresh one — and there is quota again, a work item's once
    every halt lifted too; one no reading confirms is the failed end it is; a
    person's Resume stands in for the nudge (the ruling on the wall; F135.3; DB
    232, 266; V04, V24, V25). `test_session_start_resume_wall.py` has the
    stale readings and the drops."""

    def test_a_wall_the_reading_at_its_end_confirms_is_nudged_once_there_is_quota(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        walled = _walled_end(starts, fake, session, project, week=1.0)
        _nudge(starts)
        assert _read(session, walled.id).nudge_owed_at is not None
        assert len(_turns(session, walled.id)) == 1

        _usage(session, week=0.5, five_hour=0.1)
        _nudge(starts)

        run = _read(session, walled.id)
        assert (run.state_code, run.nudge_owed_at, run.error) == (
            SessionState.STARTING,
            None,
            None,
        )
        _, nudged = _turns(session, run.id)
        assert (nudged.message, nudged.author_user_id) == (NUDGE, None)
        assert session.get_one(Item, run.id).done_at is None

    def test_a_wall_the_next_reading_confirms_is_nudged_once_there_is_quota(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        walled = _walled_end(starts, fake, session, project, week=0.5)
        _nudge(starts)
        assert _read(session, walled.id).nudge_owed_at is not None

        _usage(session, week=1.0, five_hour=0.1)
        _nudge(starts)
        assert _read(session, walled.id).nudge_owed_at is not None

        _usage(session, week=0.5, five_hour=0.1)
        _nudge(starts)

        run = _read(session, walled.id)
        assert (run.state_code, run.nudge_owed_at) == (SessionState.STARTING, None)
        assert _turns(session, run.id)[-1].message == NUDGE

    def test_a_wall_no_reading_confirms_is_the_failed_end_it_is(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        engine_events: list[EngineEvent],
    ) -> None:
        """The wall a per-model limit makes, which no reading shows (D071):
        it waits on the person, for a Resume by hand (F125)."""
        walled = _walled_end(starts, fake, session, project, week=0.5)
        _usage(session, week=0.51, five_hour=0.1)
        engine_events.clear()

        _nudge(starts)

        run = _read(session, walled.id)
        assert (run.state_code, run.nudge_owed_at) == (SessionState.FAILED, None)
        assert ProjectChanged(project.id) in _moves(engine_events)
        _usage(session, week=1.0, five_hour=0.1)
        _usage(session, week=0.1, five_hour=0.1)
        _nudge(starts)
        assert len(_turns(session, run.id)) == 1
        assert _read(session, run.id).state_code == SessionState.FAILED

    @pytest.mark.parametrize(
        ("week", "five_hour"),
        [(0.95, 0.1), (0.5, 0.8)],
        ids=["the week's", "the five hours'"],
    )
    def test_a_work_items_waits_for_every_halt_to_lift(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        week: float,
        five_hour: float,
    ) -> None:
        walled = _walled_end(starts, fake, session, project, week=1.0)
        _usage(session, week=week, five_hour=five_hour)
        _nudge(starts)
        assert _read(session, walled.id).nudge_owed_at is not None

        _usage(session, week=0.5, five_hour=0.1)
        _nudge(starts)

        assert _read(session, walled.id).state_code == SessionState.STARTING

    def test_the_stale_fallback_counts_the_window_reset_a_minute_past_its_reset(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        """F135.8; DB 266."""
        walled = _walled_end(starts, fake, session, project, week=1.0)
        _stale(session, week=1.0, reset_ago=timedelta(seconds=30))
        _nudge(starts)
        assert _read(session, walled.id).nudge_owed_at is not None

        _stale(session, week=1.0, reset_ago=timedelta(minutes=2))
        _nudge(starts)

        run = _read(session, walled.id)
        assert (run.state_code, run.nudge_owed_at) == (SessionState.STARTING, None)
        assert _turns(session, run.id)[-1].message == NUDGE

    @pytest.mark.parametrize("week", [1.0, 0.5], ids=["owed", "undecided"])
    def test_a_persons_resume_settles_it_and_no_nudge_follows(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        week: float,
    ) -> None:
        """DB 232: one continuation, never two."""
        walled = _walled_end(starts, fake, session, project, week=week)

        resumed = starts.resume(session, walled.id)

        assert resumed.nudge_owed_at is None
        assert resumed.state_code == (
            SessionState.HELD if week >= 0.9 else SessionState.STARTING
        )
        clear_after_commit_callbacks()
        _usage(session, week=1.0, five_hour=0.1)
        _usage(session, week=0.1, five_hour=0.1)
        _nudge(starts)
        assert [turn.message for turn in _turns(session, walled.id)] == [
            BRIEF,
            CONTINUE,
        ]

    def test_a_jobs_nudge_is_its_continuation_under_a_halt_too(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        session: DbSession,
        project: Project,
        environment: Environment,
    ) -> None:
        """No halt holds a job (F135); its Resume it has none (F26.3)."""
        job = _walled_job(container, session, project, environment, week=1.0)
        _nudge(starts)
        assert _read(session, job.id).state_code == SessionState.FAILED

        _usage(session, week=0.95, five_hour=0.8)
        _nudge(starts)

        run = _read(session, job.id)
        assert (run.state_code, run.nudge_owed_at) == (SessionState.STARTING, None)
        _, nudged = _turns(session, run.id)
        assert (nudged.message, run.controller_session, run.conversation_id) == (
            NUDGE,
            "pilot-job",
            "conv-job",
        )

    def test_a_jobs_nudge_waits_its_turn_behind_its_projects_jobs(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        session: DbSession,
        project: Project,
        environment: Environment,
    ) -> None:
        """F59.2: a job carried on takes its place in its project's queue."""
        job = _walled_job(container, session, project, environment, week=1.0)
        _job(container, session, project, environment, SessionState.RUNNING)
        _usage(session, week=0.5, five_hour=0.1)

        _nudge(starts)

        run = _read(session, job.id)
        assert (run.state_code, run.nudge_owed_at) == (SessionState.HELD, None)
        assert queued(session, [job.id]) == {job.id}

    def test_the_pause_holds_a_jobs_nudge_but_a_setups(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        session: DbSession,
        project: Project,
        environment: Environment,
        person: User,
    ) -> None:
        """The nudge goes as the gate lets the start: a setup through the
        pause, any other job not (F49, F141.3)."""
        setup = _walled_job(container, session, project, environment, week=1.0)
        fired = _walled_job(
            container,
            session,
            project,
            environment,
            week=1.0,
            trigger=WorkTrigger.WAIT_FIRED,
        )
        _transition(session, project, person, TransitionKind.PAUSED)
        _usage(session, week=0.5, five_hour=0.1)

        _nudge(starts)

        assert _read(session, setup.id).state_code == SessionState.STARTING
        assert _read(session, fired.id).state_code == SessionState.FAILED
        assert _read(session, fired.id).nudge_owed_at is not None


class TestQuotaWallTimer:
    """The nudges' tick asks for their loop while a wall's nudge goes, or
    while a wall a reading decided missed is still owed one."""

    def test_the_tick_asks_for_the_loop_once_a_reading_decides_or_lifts_it(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        asked = _nudges_asked(starts, monkeypatch)
        missed = _walled_end(starts, fake, session, project, week=0.5)
        starts.run_nudge_timer(session)
        assert asked == []

        _usage(session, week=0.51, five_hour=0.1)
        starts.run_nudge_timer(session)
        assert asked == [f"{START_JOB}:{NUDGE_KEY}"]

        _nudge(starts)
        assert _read(session, missed.id).nudge_owed_at is None
        asked.clear()
        starts.run_nudge_timer(session)
        assert asked == []


class TestQuotaWallLoop:
    """The wall from a process's start, on a database of its own: the wait
    for the deciding reading holds across a restart (V24)."""

    def test_a_wall_decided_while_no_process_ran_is_nudged_at_the_next_start(
        self,
        committed_app: Flask,
        committed_fake: _Recording,
        supervise: Supervise,
    ) -> None:
        container = committed_app.container
        starts, _, _, coordinator = _services(container, supervise)
        project_id = _committed_project(container)
        coordinator.fire_startup()
        work_id = _committed_work(starts, container, project_id)
        wait_until(
            lambda: _committed(container, work_id).state_code == SessionState.RUNNING,
            "the brief sent",
        )
        env_id = _committed_env(container, work_id)
        name = _committed(container, work_id).controller_session
        assert name is not None
        committed_fake.play(env_id, name, _naming("conv-1"))
        with scoped_session(container) as db:
            db.get_one(models.Session, work_id).conversation_id = "conv-1"
            _usage(db, week=0.5, five_hour=0.1)
        committed_fake.play(env_id, name, raw_turn("turn_wall"))
        committed_fake.finish(env_id, name, "error", LIMIT)
        wait_until(
            lambda: _committed(container, work_id).nudge_owed_at is not None,
            "the turn ended at the wall, its nudge owed",
        )
        coordinator.shutdown()
        with scoped_session(container) as db:
            _usage(db, week=1.0, five_hour=0.1)
            _usage(db, week=0.1, five_hour=0.1)

        starts, _, _, coordinator = _services(container, supervise)
        coordinator.fire_startup()

        wait_until(
            lambda: _committed(container, work_id).state_code == SessionState.RUNNING,
            "the nudge sent",
        )
        assert committed_fake.sent[-1] == NUDGE
        assert _committed(container, work_id).nudge_owed_at is None


class TestStartInAClosedProject:
    """Nothing of a finished or an archived project starts (F5.1, F128.1)."""

    @pytest.mark.parametrize(
        ("standing", "refusal"),
        [
            ({"state_code": ProjectState.FINISHED}, "its project is finished"),
            ({"archived": True}, "its project is archived"),
        ],
    )
    def test_a_work_start_is_refused(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        standing: dict[str, Any],
        refusal: str,
    ) -> None:
        for column, value in standing.items():
            setattr(project, column, value)
        session.flush()

        with pytest.raises(InvalidOperationException, match=refusal):
            _start_work(starts, session, project)

        assert session.scalars(select(Item).where(Item.kind_code == "work")).all() == []
        assert fake.calls == []
