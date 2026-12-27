"""While a Store Update is unlifted the gate holds a job's and a Chat's start
(design 5 D3; F144.2; DB 282); the store's update's stops (design 5 D4;
F144.3; DB 279, 280); a person's Stop and take over of the Works that make a
document Pilot's (F28.9, F26.3; DB 294)."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.database import scoped_session
from app.engine.bus import EngineEvent, ProjectChanged, WorkMoved
from app.models import (
    Conversation,
    Document,
    Environment,
    Project,
    StoreUpdate,
    User,
    Work,
)
from app.models.reference import SessionState, StoreUpdateAct, TransitionKind
from app.schemas.timeline_work import HeldReason
from app.services.container import ServiceContainer
from app.services.controller_outage import ControllerOutage
from app.services.session_start_held import START_JOB
from app.services.session_start_resume import NUDGE_KEY
from app.services.session_start_service import SessionStartService
from app.services.start_gate import Held
from app.services.store_update_service import stopped_by
from app.utils.after_commit import clear_after_commit_callbacks
from tests.services.session_start.support import (
    _chat,
    _job,
    _moves,
    _read,
    _Recording,
    _release,
    _services,
    _start,
    _turns,
    _usage,
)
from tests.services.session_start.support_runs import (
    REFINEMENT,
    REFINEMENT_TEXT,
    _brain,
    _callbacks,
    _chat_in_flight,
    _clarifying,
    _debrief_notices,
    _ended_run,
    _fired_job,
    _halted_end,
    _held_reason,
    _nudge,
    _nudges_asked,
    _pass,
    _pilot_id,
    _read_at_its_end,
    _released,
    _running,
    _stopped_item,
    _transition,
    _walled_job,
)
from tests.support.debriefs import give_debrief
from tests.support.environments import ELSEWHERE, store_elsewhere
from tests.support.store_updates import hold, lift
from tests.support.supervisor import Supervise
from tests.support.working_on import AT, Camp

pytestmark = pytest.mark.usefixtures("store")


def _owed_job(
    container: ServiceContainer,
    db: DbSession,
    project: Project,
    environment: Environment,
) -> models.Session:
    """A job whose turn ended well while its project was paused, since
    resumed: `idle` on its conversation, its nudge owed (F141.3)."""
    job = _job(container, db, project, environment, SessionState.IDLE)
    job.conversation_id = "conv-job"
    ended = datetime.now(UTC)
    _turns(db, job.id)[0].ended_at = ended
    job.turn_ended_at = job.nudge_owed_at = ended
    db.flush()
    clear_after_commit_callbacks()
    return job


class TestUnderTheStoresUpdate:
    """While a Store Update is unlifted the gate holds a job's and a Chat's
    start, on every path a start passes, and never a work item's (design 5
    D3; F144.2; DB 282)."""

    def test_a_chats_start_is_held_for_it_and_goes_on_once_it_is_lifted(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        update = hold(session)

        chat = _brain(starts, session, project)

        assert chat.state_code == SessionState.HELD
        assert starts.held(session, chat) == Held(HeldReason.STORE_UPDATE)
        clear_after_commit_callbacks()
        _release(starts)
        assert _read(session, chat.id).state_code == SessionState.HELD

        lift(session, update)
        _release(starts)

        assert _read(session, chat.id).state_code == SessionState.STARTING
        assert fake.calls == []

    def test_a_held_jobs_release_keeps_it_held_its_line_saying_why_until_the_lift(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        environment: Environment,
        controller_outage: ControllerOutage,
    ) -> None:
        job = _job(container, session, project, environment, SessionState.HELD)
        update = hold(session)

        _release(starts)

        assert _read(session, job.id).state_code == SessionState.HELD
        assert _held_reason(session, starts, job) is HeldReason.STORE_UPDATE
        lift(session, update)
        _release(starts)
        assert _read(session, job.id).state_code == SessionState.STARTING

    def test_it_comes_after_the_pause_and_before_the_outage(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
        environment: Environment,
        controller_outage: ControllerOutage,
    ) -> None:
        job = _fired_job(container, session, project, environment)
        _transition(session, project, person, TransitionKind.PAUSED)
        controller_outage.call_unanswered()
        update = hold(session)

        assert starts.held(session, job) == Held(HeldReason.PAUSED)
        assert _held_reason(session, starts, job) is HeldReason.PAUSED
        _transition(session, project, person, TransitionKind.RESUMED)
        assert starts.held(session, job) == Held(HeldReason.STORE_UPDATE)
        assert _held_reason(session, starts, job) is HeldReason.STORE_UPDATE
        lift(session, update)
        assert starts.held(session, job) == Held(HeldReason.CONTROLLER_UNREACHABLE)

    def test_the_setup_goes_through_the_pause_and_not_through_it(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
        environment: Environment,
    ) -> None:
        setup = _job(container, session, project, environment, SessionState.HELD)
        _transition(session, project, person, TransitionKind.PAUSED)
        hold(session)

        assert starts.held(session, setup) == Held(HeldReason.STORE_UPDATE)

    def test_a_jobs_nudge_at_the_quota_wall_waits_for_the_lift(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        session: DbSession,
        project: Project,
        environment: Environment,
    ) -> None:
        job = _walled_job(container, session, project, environment, week=1.0)
        update = hold(session)
        _usage(session, week=0.5, five_hour=0.1)

        _nudge(starts)

        run = _read(session, job.id)
        assert run.state_code == SessionState.FAILED
        assert run.nudge_owed_at is not None
        lift(session, update)
        _nudge(starts)
        run = _read(session, job.id)
        assert (run.state_code, run.nudge_owed_at) == (SessionState.STARTING, None)

    def test_a_jobs_owed_nudge_waits_for_the_lift_its_line_and_its_tick_saying_so(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        session: DbSession,
        project: Project,
        environment: Environment,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        job = _owed_job(container, session, project, environment)
        update = hold(session)
        asked = _nudges_asked(starts, monkeypatch)

        starts.run_nudge_timer(session)
        _nudge(starts)

        assert asked == []
        run = _read(session, job.id)
        assert (run.state_code, run.nudge_owed_at) == (
            SessionState.IDLE,
            job.turn_ended_at,
        )
        # The timeline's read of an idle Session whose nudge is owed.
        assert _held_reason(session, starts, job) is HeldReason.STORE_UPDATE
        lift(session, update)
        assert _held_reason(session, starts, job) is None
        starts.run_nudge_timer(session)
        assert asked == [f"{START_JOB}:{NUDGE_KEY}"]
        _nudge(starts)
        run = _read(session, job.id)
        assert (run.state_code, run.nudge_owed_at) == (SessionState.STARTING, None)

    def test_a_work_items_start_and_resume_go_on(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        stopped = _stopped_item(starts, fake, session, project, person)
        hold(session)

        started = _start(starts, session, project)
        resumed = starts.resume(session, stopped.id)

        assert started.state_code == SessionState.STARTING
        assert resumed.state_code == SessionState.STARTING

    def test_a_work_items_nudge_goes_on(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        halted = _halted_end(starts, fake, session, project)
        hold(session)
        _usage(session, week=0.5, five_hour=0.1)

        _nudge(starts)

        run = _read(session, halted.id)
        assert (run.state_code, run.nudge_owed_at) == (SessionState.STARTING, None)

    def test_a_runs_continuation_and_its_clarification_run_go_on(
        self,
        container: ServiceContainer,
        continues: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        run = _ended_run(session, container, fake, project)
        refinement = _read_at_its_end(
            session, container, fake, project, run, REFINEMENT, REFINEMENT_TEXT
        )
        asking = _pass(session, container, project, run, (refinement, "D1", "Which?"))
        hold(session)

        container.clarification_service().pass_ended(asking)

        clarifying = _clarifying(session, asking)
        assert clarifying.state_code == SessionState.STARTING
        clarifying.state_code = SessionState.IDLE
        session.flush()
        container.record_service().answer(
            session.get_one(Document, refinement.id), "D1", person, "The lake"
        )
        assert _released(session, refinement).state_code == SessionState.STARTING


class TestStopForUpdate:
    """The store's update's stops: every job's, Chat's and Conversation's
    Session running or starting, by Pilot, as a Stop stops one, a held one
    left held and a Chat and a Conversation left open (design 5 D4; F144.3;
    DB 279, 280)."""

    def test_it_names_the_running_and_starting_jobs_and_chats_in_created_at_order(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        session: DbSession,
        project: Project,
        environment: Environment,
    ) -> None:
        running_chat = _chat(session, project, environment, SessionState.RUNNING)
        starting_job = _job(
            container, session, project, environment, SessionState.STARTING
        )
        for state in (
            SessionState.HELD,
            SessionState.IDLE,
            SessionState.STOPPED,
            SessionState.FAILED,
        ):
            _job(container, session, project, environment, state)
        _running(starts, session, project)
        # One transaction's rows share its `now()`: the later one's made later.
        running_chat.created_at = datetime.now(UTC) - timedelta(minutes=2)
        starting_job.created_at = datetime.now(UTC) - timedelta(minutes=1)
        session.flush()

        assert starts.stoppable_for_update(session) == [
            running_chat.id,
            starting_job.id,
        ]

    def test_a_running_chat_is_stopped_by_pilot_its_turn_left_to_its_relay(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        run = _chat_in_flight(container, session, project, person, SessionState.RUNNING)
        before = datetime.now(UTC)

        starts.stop_for_update(session, run.id)

        stopped = _read(session, run.id)
        assert (
            stopped.state_code,
            stopped.stopped_by_user_id,
            stopped.current_line,
            stopped.turn_ended_at,
        ) == (SessionState.STOPPED, _pilot_id(session), None, None)
        assert stopped.stopped_at is not None and stopped.stopped_at >= before
        (turn,) = _turns(session, run.id)
        assert turn.ended_at is None
        # The interrupt runs once the stop commits; the chat stays open.
        assert "_InterruptStart" in _callbacks()
        assert session.get_one(models.Chat, run.id).closed_at is None
        clear_after_commit_callbacks()

    @pytest.mark.parametrize("state", [SessionState.RUNNING, SessionState.STARTING])
    def test_a_conversation_running_or_starting_is_named_and_stopped_by_pilot_and_stays_open(
        self,
        starts: SessionStartService,
        session: DbSession,
        project: Project,
        environment: Environment,
        state: SessionState,
    ) -> None:
        """DB 335."""
        run = _chat(session, project, environment, state)
        run.kind_code = "conversation"
        session.flush()
        session.add(
            Conversation(
                id=run.id,
                project_id=project.id,
                session_kind_code="conversation",
                caller_environment_id=environment.id,
            )
        )
        held = _chat(session, project, environment, SessionState.HELD)
        held.kind_code = "conversation"
        session.flush()

        assert starts.stoppable_for_update(session) == [run.id]
        starts.stop_for_update(session, run.id)
        starts.stop_for_update(session, held.id)

        stopped = _read(session, run.id)
        assert (stopped.state_code, stopped.stopped_by_user_id) == (
            SessionState.STOPPED,
            _pilot_id(session),
        )
        assert ("_InterruptStart" in _callbacks()) == (state is SessionState.RUNNING)
        assert session.get_one(Conversation, run.id).closed_at is None
        assert _read(session, held.id).state_code == SessionState.HELD
        clear_after_commit_callbacks()

    def test_a_starting_job_ends_its_turn_unsent(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        session: DbSession,
        project: Project,
        environment: Environment,
        engine_events: list[EngineEvent],
    ) -> None:
        job = _job(container, session, project, environment, SessionState.STARTING)
        engine_events.clear()

        with scoped_session(container) as db:
            starts.stop_for_update(db, job.id)

        stopped = _read(session, job.id)
        (brief,) = _turns(session, job.id)
        assert (stopped.state_code, stopped.stopped_by_user_id) == (
            SessionState.STOPPED,
            _pilot_id(session),
        )
        assert brief.ended_at == stopped.stopped_at == stopped.turn_ended_at
        assert stopped.nudge_owed_at is None
        moves = _moves(engine_events)
        assert len(moves) == 2
        assert WorkMoved(project.id, job.id) in moves
        assert ProjectChanged(project.id) in moves

    @pytest.mark.parametrize(
        "state", [SessionState.HELD, SessionState.IDLE, SessionState.STOPPED]
    )
    def test_a_job_neither_running_nor_starting_is_left_as_it_is(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        session: DbSession,
        project: Project,
        environment: Environment,
        state: SessionState,
    ) -> None:
        """Read under its lock: a held job goes on at the lift, and one that
        ended or was stopped since it was named is not stopped again."""
        job = _job(container, session, project, environment, state)

        starts.stop_for_update(session, job.id)

        after = _read(session, job.id)
        assert (after.state_code, after.stopped_by_user_id) == (state, None)

    def test_a_running_work_item_is_never_stopped_by_it(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        run = _running(starts, session, project)

        starts.stop_for_update(session, run.id)

        after = _read(session, run.id)
        assert (after.state_code, after.stopped_at) == (SessionState.RUNNING, None)

    @pytest.mark.parametrize("where", ELSEWHERE)
    @pytest.mark.parametrize("kind", ["job", "chat", "conversation"])
    @pytest.mark.parametrize("state", [SessionState.RUNNING, SessionState.STARTING])
    def test_one_in_a_store_the_record_does_not_name_is_named_and_stopped(
        self,
        container: ServiceContainer,
        supervise: Supervise,
        fake: _Recording,
        session: DbSession,
        project: Project,
        where: str,
        kind: str,
        state: SessionState,
    ) -> None:
        """The store is every Environment that is or was it (DB decision
        96): the hand-made one, and one the record named and lost; a work
        item, in an environment of its own, is not."""
        store = session.get_one(Environment, store_elsewhere(container, session, where))
        starts = _services(container, supervise)[0]
        if kind == "job":
            run = _job(container, session, project, store, state)
        else:
            run = _chat(session, project, store, state)
        if kind == "conversation":
            run.kind_code = "conversation"
            session.flush()
            session.add(
                Conversation(
                    id=run.id,
                    project_id=project.id,
                    session_kind_code="conversation",
                    caller_environment_id=store.id,
                )
            )
        work = _running(starts, session, project)

        assert starts.stoppable_for_update(session) == [run.id]
        starts.stop_for_update(session, run.id)
        starts.stop_for_update(session, work.id)

        stopped = _read(session, run.id)
        assert (stopped.state_code, stopped.stopped_by_user_id) == (
            SessionState.STOPPED,
            _pilot_id(session),
        )
        assert _read(session, work.id).state_code == SessionState.RUNNING
        clear_after_commit_callbacks()


@pytest.mark.usefixtures("person")
class TestTakeOver:
    """A person's Stop and take over of the Works that make a document
    Pilot's, a job's among them (F28.9, F26.3; DB 294)."""

    @pytest.fixture
    def camp(self, container: ServiceContainer, session: DbSession) -> Camp:
        return Camp(container, session)

    def _pass(self, camp: Camp, state: SessionState) -> models.Session:
        run = camp.worker()
        camp.registered(run, "# Where?\n\n```question id=Q1\n```\n")
        camp.ended(run)
        return camp.job_after(run, state)

    def test_a_running_job_is_stopped_by_the_person_its_turn_left_to_its_relay(
        self, starts: SessionStartService, camp: Camp, person: User
    ) -> None:
        job = self._pass(camp, SessionState.RUNNING)
        before = datetime.now(UTC)

        starts.take_over(camp.session, [job.id], person)

        assert job.state_code == SessionState.STOPPED
        assert job.stopped_by_user_id == person.id
        assert job.stopped_at is not None and job.stopped_at >= before
        assert "_InterruptStart" in _callbacks()

    def test_a_job_queued_at_the_gate_is_stopped_before_its_brief(
        self, starts: SessionStartService, camp: Camp, person: User
    ) -> None:
        job = self._pass(camp, SessionState.HELD)

        starts.take_over(camp.session, [job.id], person)

        assert (job.state_code, job.stopped_by_user_id) == (
            SessionState.STOPPED,
            person.id,
        )
        assert "_InterruptStart" not in _callbacks()

    def test_a_work_item_idle_on_its_nudge_is_stopped_its_nudge_owed_no_more(
        self, starts: SessionStartService, camp: Camp, person: User
    ) -> None:
        run = camp.worker(SessionState.IDLE)
        run.nudge_owed_at = run.turn_ended_at = AT
        camp.session.flush()

        starts.take_over(camp.session, [run.id], person)

        assert (run.state_code, run.stopped_by_user_id, run.nudge_owed_at) == (
            SessionState.STOPPED,
            person.id,
            None,
        )
        assert run.turn_ended_at == AT

    def test_one_the_hard_stop_stopped_is_the_persons_stop_its_nudge_owed_no_more(
        self, starts: SessionStartService, camp: Camp, person: User
    ) -> None:
        run = camp.worker()
        camp.stopped(run, by=camp.pilot())
        run.nudge_owed_at = AT
        camp.session.flush()
        before = datetime.now(UTC)

        starts.take_over(camp.session, [run.id], person)

        assert (run.state_code, run.stopped_by_user_id, run.nudge_owed_at) == (
            SessionState.STOPPED,
            person.id,
            None,
        )
        assert run.stopped_at is not None and run.stopped_at >= before

    def test_a_job_the_unlifted_update_stopped_is_one_its_lift_retries_no_more(
        self, starts: SessionStartService, camp: Camp, person: User
    ) -> None:
        update = StoreUpdate(act_code=StoreUpdateAct.RESET, made_at=AT)
        camp.session.add(update)
        job = self._pass(camp, SessionState.RUNNING)
        camp.stopped(job, by=camp.pilot())
        job.stopped_at = datetime.now(UTC)
        camp.session.flush()
        stopped_for_it = select(models.Session.id).where(
            stopped_by(update), models.Session.id == job.id
        )
        assert camp.session.scalar(stopped_for_it) == job.id

        starts.take_over(camp.session, [job.id], person)

        assert (job.state_code, job.stopped_by_user_id) == (
            SessionState.STOPPED,
            person.id,
        )
        assert camp.session.scalar(stopped_for_it) is None

    def test_one_failed_at_the_quota_wall_stays_failed_its_nudge_owed_no_more(
        self, starts: SessionStartService, camp: Camp, person: User
    ) -> None:
        job = self._pass(camp, SessionState.FAILED)
        job.nudge_owed_at = AT
        camp.session.flush()

        starts.take_over(camp.session, [job.id], person)

        assert (job.state_code, job.stopped_by_user_id, job.nudge_owed_at) == (
            SessionState.FAILED,
            None,
            None,
        )

    @pytest.mark.parametrize(
        "found", ["running", "held", "walled", "stopped for the store's update"]
    )
    def test_a_pass_taken_over_has_the_debriefs_notice_of_its_run_placed_then(
        self, starts: SessionStartService, camp: Camp, person: User, found: str
    ) -> None:
        """Whatever state the pass is found in: nothing of the server's runs
        it again, the lift's retry included (F26.12; DB 609, 281)."""
        run = camp.worker()
        camp.registered(run, "# Where?\n\n```question id=Q1\n```\n")
        give_debrief(camp.session, run)
        camp.ended(run)
        if found == "stopped for the store's update":
            camp.session.add(StoreUpdate(act_code=StoreUpdateAct.RESET, made_at=AT))
            job = camp.job_after(run)
            camp.stopped(job, by=camp.pilot())
            job.stopped_at = datetime.now(UTC)
        elif found == "walled":
            job = camp.job_after(run, SessionState.FAILED)
            job.nudge_owed_at = AT
        else:
            job = camp.job_after(
                run,
                SessionState.RUNNING if found == "running" else SessionState.HELD,
            )
        camp.session.flush()
        assert _debrief_notices(camp.session, camp.project) == []

        starts.take_over(camp.session, [job.id], person)

        [notice] = _debrief_notices(camp.session, camp.project)
        assert camp.session.get_one(Work, run.id).debrief_notice_id == notice.id
        assert notice.seq == camp.line(job).seq + 1

    def test_a_take_over_of_no_pass_places_no_debriefs_notice(
        self, starts: SessionStartService, camp: Camp, person: User
    ) -> None:
        """A run's own continuation holds the document: its debrief's notice
        waits for the pass after its turn."""
        run = camp.worker()
        give_debrief(camp.session, run)

        starts.take_over(camp.session, [run.id], person)

        assert run.state_code == SessionState.STOPPED
        assert _debrief_notices(camp.session, camp.project) == []

    def test_one_no_longer_in_flight_under_its_lock_is_left_as_it_is(
        self, starts: SessionStartService, camp: Camp, person: User
    ) -> None:
        ended = camp.worker()
        camp.ended(ended)
        stopped = camp.worker()
        camp.stopped(stopped)

        starts.take_over(camp.session, [ended.id, stopped.id], person)

        assert (ended.state_code, ended.stopped_at) == (SessionState.IDLE, None)
        assert (stopped.stopped_at, stopped.stopped_by_user_id) == (AT, None)

    def test_it_moves_each_item_and_its_state(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        camp: Camp,
        person: User,
        engine_events: list[EngineEvent],
    ) -> None:
        job = self._pass(camp, SessionState.FAILED)
        job.nudge_owed_at = AT
        run = camp.worker()
        engine_events.clear()

        with scoped_session(container) as db:
            starts.take_over(db, [job.id, run.id], person)

        moves = _moves(engine_events)
        assert WorkMoved(camp.project.id, job.id) in moves
        assert WorkMoved(camp.project.id, run.id) in moves
        assert ProjectChanged(camp.project.id) in moves
