"""Each way out of `held` ends the Session's Hold, at that moment, and writers at
once leave the Session one open Hold (DB 362, 559). A Session at rest that is
owed its nudge is held while a usage halt, its project's pause or a Store
Update withholds the nudge (DB Usage, Hold)."""

from datetime import UTC, datetime

import pytest
from flask import Flask
from sqlalchemy import select, text
from sqlalchemy.orm import Session as DbSession

from app.database import scoped_session
from app.models import Environment, Project, User
from app.models.reference import (
    HoldKind,
    SessionState,
    TransitionKind,
    UserKind,
    WorkTrigger,
)
from app.services.container import ServiceContainer
from app.services.controller_outage import ControllerOutage
from app.services.session_start_service import SessionStartService
from app.utils.after_commit import clear_after_commit_callbacks
from tests.services.session_start.support import (
    _committed,
    _committed_project,
    _committed_work,
    _held,
    _read,
    _Recording,
    _release,
    _services,
    _start,
    _usage,
)
from tests.services.session_start.support_runs import (
    HALTED,
    _brain,
    _halted_end,
    _hard_stop,
    _holds,
    _kinds,
    _named,
    _paused_end,
    _pilot_id,
    _queued_job,
    _running,
    _transition,
    _turn_ends,
    _walled_end,
    _walled_job,
)
from tests.support.locks import in_thread, lock_waits
from tests.support.store_updates import hold, lift
from tests.support.supervisor import Supervise, wait_until

pytestmark = pytest.mark.usefixtures("store")


class TestHoldEnds:
    """Each way out of `held` ends the Session's Hold, at that moment."""

    def test_the_release_that_lets_it_go_ends_it(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        controller_outage: ControllerOutage,
    ) -> None:
        controller_outage.call_unanswered()
        work = _held(starts, session, project)
        controller_outage.probe_answered()
        before = datetime.now(UTC)

        _release(starts)
        clear_after_commit_callbacks()

        assert _read(session, work.id).state_code == SessionState.STARTING
        (ended,) = _holds(session, work.id)
        assert ended.kind_code == HoldKind.OUTAGE
        assert ended.ended_at is not None and ended.ended_at >= before

    def test_a_stop_ends_it_at_the_stop(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
        controller_outage: ControllerOutage,
    ) -> None:
        controller_outage.call_unanswered()
        work = _held(starts, session, project)

        starts.stop(session, work.id, person)
        clear_after_commit_callbacks()

        run = _read(session, work.id)
        (ended,) = _holds(session, work.id)
        assert run.state_code == SessionState.STOPPED
        assert ended.ended_at == run.stopped_at
        # Stopped, the release reads the gate for it no more.
        _release(starts)
        assert _kinds(session, work.id) == [(HoldKind.OUTAGE, False)]

    def test_a_stop_of_a_starting_session_writes_none(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        run = _start(starts, session, project)

        starts.stop(session, run.id, person)
        clear_after_commit_callbacks()

        assert _read(session, run.id).state_code == SessionState.STOPPED
        assert _holds(session, run.id) == []

    def test_pilots_close_of_a_held_work_item_ends_it(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        controller_outage: ControllerOutage,
    ) -> None:
        controller_outage.call_unanswered()
        work = _held(starts, session, project)
        pilot = session.get_one(User, _pilot_id(session))

        starts.close(session, work.id, pilot, reason="Superseded by the new plan")
        clear_after_commit_callbacks()

        run = _read(session, work.id)
        (ended,) = _holds(session, work.id)
        assert run.state_code == SessionState.STOPPED
        assert (ended.kind_code, ended.ended_at) == (HoldKind.OUTAGE, run.stopped_at)

    def test_a_chats_stop_ends_it(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        hold(session)
        chat = _brain(starts, session, project)
        clear_after_commit_callbacks()

        starts.stop_chat(session, chat.id, person, "stop Pilot's answer")
        clear_after_commit_callbacks()

        run = _read(session, chat.id)
        (ended,) = _holds(session, chat.id)
        assert run.state_code == SessionState.STOPPED
        assert (ended.kind_code, ended.ended_at) == (
            HoldKind.STORE_UPDATE,
            run.stopped_at,
        )

    def test_a_projects_stop_ends_each_of_its_held_sessions(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        """A Finish's and an Archive's: the pause that held three Sessions
        leaves three ended Holds."""
        project.paused = True
        session.flush()
        works = [_held(starts, session, project) for _ in range(3)]
        at = datetime.now(UTC)

        starts.stop_project(session, project, person, at)
        clear_after_commit_callbacks()

        for work in works:
            (ended,) = _holds(session, work.id)
            assert (ended.kind_code, ended.ended_at) == (HoldKind.PAUSE, at)

    def test_a_stop_and_take_over_ends_a_held_jobs(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
        controller_outage: ControllerOutage,
    ) -> None:
        controller_outage.call_unanswered()
        job = _queued_job(container, session, project)
        starts.start_brain(session, job, "place the job")
        clear_after_commit_callbacks()
        assert _kinds(session, job.id) == [(HoldKind.OUTAGE, True)]

        starts.take_over(session, [job.id], person)
        clear_after_commit_callbacks()

        run = _read(session, job.id)
        (ended,) = _holds(session, job.id)
        assert (run.state_code, run.stopped_by_user_id) == (
            SessionState.STOPPED,
            person.id,
        )
        assert ended.ended_at == run.stopped_at

    def test_a_withdrawal_ends_it(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        _transition(session, project, person, TransitionKind.PAUSED)
        job = _queued_job(container, session, project)
        starts.start_brain(session, job, "place the job")
        clear_after_commit_callbacks()
        at = datetime.now(UTC)

        starts.withdraw(session, job, at)
        clear_after_commit_callbacks()

        (ended,) = _holds(session, job.id)
        assert _read(session, job.id).state_code == SessionState.STOPPED
        assert (ended.kind_code, ended.ended_at) == (HoldKind.PAUSE, at)


class TestHoldsAtOnce:
    """Each Hold is written under its Session's lock, so writers at once
    leave the Session one open Hold (DB 362, 559). No loop of theirs runs:
    the supervisor never starts."""

    def test_two_releases_at_once_turn_a_hold_once(
        self,
        committed_app: Flask,
        committed_fake: _Recording,
        supervise: Supervise,
    ) -> None:
        container = committed_app.container
        starts, _, _, _ = _services(container, supervise)
        project_id = _committed_project(container)
        with scoped_session(container) as db:
            db.get_one(Project, project_id).paused = True
        work_id = _committed_work(starts, container, project_id)
        with scoped_session(container) as db:
            assert _kinds(db, work_id) == [(HoldKind.PAUSE, True)]
            # The pause's place taken by the outage, which both releases read.
            db.get_one(Project, project_id).paused = False
        container.controller_outage().call_unanswered()
        holder = container.session_maker()()
        try:
            holder.execute(
                text("SELECT id FROM sessions WHERE id = :id FOR UPDATE"),
                {"id": work_id},
            )
            releases = [in_thread(lambda: _release(starts)) for _ in range(2)]
            wait_until(lambda: lock_waits(container) == 2, "both releases waiting")
            holder.rollback()
        finally:
            holder.close()

        for release in releases:
            release.result()
        assert _committed(container, work_id).state_code == SessionState.HELD
        with scoped_session(container) as db:
            pause, outage = _holds(db, work_id)
            assert (pause.kind_code, outage.kind_code) == (
                HoldKind.PAUSE,
                HoldKind.OUTAGE,
            )
            assert (pause.ended_at, outage.ended_at) == (outage.started_at, None)

    def test_a_stop_and_a_release_at_once_leave_it_ended(
        self,
        committed_app: Flask,
        committed_fake: _Recording,
        supervise: Supervise,
    ) -> None:
        container = committed_app.container
        starts, _, _, _ = _services(container, supervise)
        project_id = _committed_project(container)
        container.controller_outage().call_unanswered()
        work_id = _committed_work(starts, container, project_id)

        def stop() -> None:
            with scoped_session(container) as db:
                person = db.scalars(
                    select(User).where(User.kind_code == UserKind.PERSON)
                ).one()
                starts.stop(db, work_id, person)

        holder = container.session_maker()()
        try:
            holder.execute(
                text("SELECT id FROM sessions WHERE id = :id FOR UPDATE"),
                {"id": work_id},
            )
            stopping = in_thread(stop)
            wait_until(lambda: lock_waits(container) == 1, "the Stop waiting")
            releasing = in_thread(lambda: _release(starts))
            wait_until(lambda: lock_waits(container) == 2, "the release waiting")
            holder.rollback()
        finally:
            holder.close()

        stopping.result()
        releasing.result()
        assert _committed(container, work_id).state_code == SessionState.STOPPED
        with scoped_session(container) as db:
            assert _kinds(db, work_id) == [(HoldKind.OUTAGE, False)]


class TestRestHoldOpens:
    """A Session at rest that is owed its nudge is held while a usage halt, its
    project's pause or a Store Update withholds the nudge (DB Usage, Hold)."""

    def test_a_turn_halted_under_the_pause_is_held_by_it_from_its_end(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        run = _paused_end(starts, fake, session, project, person)

        (held,) = _holds(session, run.id)
        assert (held.kind_code, held.ended_at) == (HoldKind.PAUSE, None)
        assert held.started_at == run.nudge_owed_at == run.turn_ended_at

    def test_a_turn_halted_under_a_usage_halt_is_held_by_that_halt(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        run = _halted_end(starts, fake, session, project)

        (held,) = _holds(session, run.id)
        assert (held.kind_code, held.ended_at) == (HoldKind.WEEK_HALT, None)
        assert held.started_at == run.nudge_owed_at

    def test_one_the_hard_stop_stopped_is_held_by_the_halt_from_its_stop(
        self,
        hard_starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        run = _running(hard_starts, session, project)
        _usage(session, week=0.95, five_hour=0.1)

        _hard_stop(hard_starts)
        clear_after_commit_callbacks()

        run = _read(session, run.id)
        (held,) = _holds(session, run.id)
        assert (held.kind_code, held.ended_at) == (HoldKind.WEEK_HALT, None)
        assert held.started_at == run.stopped_at == run.nudge_owed_at

    def test_a_turn_halted_under_a_halt_and_the_pause_is_held_by_the_halt(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        """The first reason in the gate's order."""
        run = _running(starts, session, project)
        _named(fake, run)
        _transition(session, project, person, TransitionKind.PAUSED)
        _usage(session, week=0.95, five_hour=0.8)

        _turn_ends(starts, fake, run, "success", HALTED)
        clear_after_commit_callbacks()

        assert _kinds(session, run.id) == [(HoldKind.WEEK_HALT, True)]

    def test_a_turn_ended_on_the_line_with_nothing_holding_has_none(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        run = _running(starts, session, project)
        _named(fake, run)

        _turn_ends(starts, fake, run, "success", HALTED)
        clear_after_commit_callbacks()

        assert _read(session, run.id).nudge_owed_at is not None
        assert _holds(session, run.id) == []

    @pytest.mark.parametrize("held", [True, False])
    def test_a_turn_ended_well_has_none(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
        held: bool,
    ) -> None:
        """Owed no nudge, under a halt and the pause as with nothing holding
        (D379, D380)."""
        run = _running(starts, session, project)
        _named(fake, run)
        if held:
            _transition(session, project, person, TransitionKind.PAUSED)
            _usage(session, week=0.95, five_hour=0.8)

        _turn_ends(starts, fake, run, "success")
        clear_after_commit_callbacks()

        assert _read(session, run.id).nudge_owed_at is None
        assert _holds(session, run.id) == []

    def test_the_quota_walls_wait_is_none(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        environment: Environment,
    ) -> None:
        """A work item's with no halt holding, and a job's, which no halt
        holds: each waits for quota alone."""
        walled = _walled_end(starts, fake, session, project, week=0.5)
        job = _walled_job(container, session, project, environment, week=0.5)

        _release(starts)
        clear_after_commit_callbacks()

        assert _read(session, walled.id).nudge_owed_at is not None
        assert _holds(session, walled.id) == []
        assert _holds(session, job.id) == []

    def test_a_wall_met_under_a_halt_is_held_by_the_halt(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        walled = _walled_end(starts, fake, session, project, week=1.0)

        (held,) = _holds(session, walled.id)
        assert (held.kind_code, held.ended_at) == (HoldKind.WEEK_HALT, None)
        assert held.started_at == walled.nudge_owed_at

    def test_a_pause_made_over_one_at_the_wall_holds_it(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        """A reason that starts over a Session already at rest: the pause
        asks for the release, which opens its Hold."""
        walled = _walled_end(starts, fake, session, project, week=0.5)
        assert _holds(session, walled.id) == []
        _transition(session, project, person, TransitionKind.PAUSED)
        before = datetime.now(UTC)

        _release(starts)
        clear_after_commit_callbacks()

        (held,) = _holds(session, walled.id)
        assert (held.kind_code, held.ended_at) == (HoldKind.PAUSE, None)
        assert held.started_at >= before

    def test_the_pause_holds_a_job_at_the_wall_but_a_setup(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        session: DbSession,
        project: Project,
        environment: Environment,
        person: User,
    ) -> None:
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

        _release(starts)
        clear_after_commit_callbacks()

        assert _holds(session, setup.id) == []
        assert _kinds(session, fired.id) == [(HoldKind.PAUSE, True)]

    def test_a_store_update_holds_a_job_at_the_wall_until_its_lift(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        environment: Environment,
    ) -> None:
        """A job's alone: the update holds no work item's nudge."""
        job = _walled_job(container, session, project, environment, week=0.5)
        walled = _walled_end(starts, fake, session, project, week=0.5)
        update = hold(session)

        _release(starts)
        clear_after_commit_callbacks()

        assert _kinds(session, job.id) == [(HoldKind.STORE_UPDATE, True)]
        assert _holds(session, walled.id) == []

        lift(session, update)
        _release(starts)
        clear_after_commit_callbacks()

        assert _read(session, job.id).nudge_owed_at is not None
        assert _kinds(session, job.id) == [(HoldKind.STORE_UPDATE, False)]
