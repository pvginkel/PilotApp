"""A work item's Stop (F67.1; review A1; V04), the chat's (F44), Finish's and
Archive's (F5.1, F128.1; V11), a job held before its brief withdrawn by its
trigger item's Undo (F14.1; V29), and a usage halt's hard stop (F135.6; DB
269)."""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from flask import Flask
from sqlalchemy import text
from sqlalchemy.orm import Session as DbSession

from app import models
from app.database import scoped_session
from app.engine.bus import EngineEvent, ProjectChanged, WorkMoved
from app.exceptions import InvalidOperationException, RecordNotFoundException
from app.models import Environment, Item, Project, User
from app.models.reference import RecordKind, SessionState, WorkTrigger
from app.schemas.timeline_work import StopCause
from app.services.container import ServiceContainer
from app.services.controller_outage import ControllerOutage
from app.services.relay_service import STOPPED_UNSENT
from app.services.session_start_held import START_JOB
from app.services.session_start_service import SessionStartService
from app.services.session_start_stops import HARD_STOP_KEY
from app.services.supervisor import LoopHandle
from app.services.timeline_status import work_status
from app.utils.after_commit import clear_after_commit_callbacks
from tests.services.session_start.support import (
    _chat,
    _committed,
    _committed_env,
    _committed_project,
    _committed_work,
    _env,
    _held,
    _job,
    _moves,
    _read,
    _Recording,
    _records,
    _release,
    _row,
    _run,
    _sends,
    _server,
    _services,
    _start,
    _start_work,
    _turns,
    _usage,
)
from tests.services.session_start.support_runs import (
    HARD_HALTS,
    _callbacks,
    _chat_in_flight,
    _halted_end,
    _hard_stop,
    _nudge,
    _pilot_id,
    _running,
)
from tests.support.environments import claim_stop
from tests.support.estimates import ESTIMATES
from tests.support.fake_controller import raw_turn
from tests.support.leases import send_leases
from tests.support.locks import in_thread, lock_waits
from tests.support.supervisor import Supervise, wait_until

pytestmark = pytest.mark.usefixtures("store")


class TestWithdraw:
    """A job held before its brief, withdrawn by its trigger item's Undo:
    stopped by no one with no Turn, so the gate never starts it, its line
    told (F14.1; V29)."""

    def test_it_is_stopped_by_no_one_with_no_turn_and_never_released(
        self,
        container: ServiceContainer,
        session: DbSession,
        starts: SessionStartService,
        project: Project,
        engine_events: list[EngineEvent],
    ) -> None:
        job = models.Session(
            project_id=project.id,
            kind_code="job",
            cwd="/work/PilotProjects",
            token_hash="9" * 64,
            state_code=SessionState.HELD,
        )
        session.add(job)
        session.flush()
        container.record_service().place_work(
            project, job, "Deciding what is next", trigger=WorkTrigger.ITEM_DONE
        )
        at = datetime.now(UTC)
        engine_events.clear()

        starts.withdraw(session, job, at)
        _release(starts)

        job = _read(session, job.id)
        assert (
            job.state_code,
            job.stopped_at,
            job.stopped_by_user_id,
            job.turns,
            job.current_line,
        ) == (SessionState.STOPPED, at, None, 0, None)
        assert _turns(session, job.id) == []
        assert set(_moves(engine_events)) == {
            WorkMoved(project.id, job.id),
            ProjectChanged(project.id),
        }


class TestStop:
    """A work item's Stop (F67.1; review A1; V04)."""

    def test_a_running_work_item_is_stopped_its_turn_left_to_its_relay(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
        engine_events: list[EngineEvent],
    ) -> None:
        run = _running(starts, session, project)
        env_id = _env(session, run.id)
        engine_events.clear()
        before = datetime.now(UTC)

        stopped = starts.stop(session, run.id, person)

        assert stopped.state_code == SessionState.STOPPED
        assert stopped.stopped_by_user_id == person.id
        assert stopped.stopped_at is not None and stopped.stopped_at >= before
        assert stopped.current_line is None
        (brief,) = _turns(session, run.id)
        assert brief.ended_at is None and stopped.turn_ended_at is None
        # Its relay records the interrupt's `result`: no record of the stop.
        assert (1, {"type": STOPPED_UNSENT}) not in _server(session, run.id)
        # The interrupt runs once the stop commits.
        assert "_InterruptStart" in _callbacks()
        name = stopped.controller_session
        assert name is not None and fake.session(env_id, name).status == "busy"
        # Nothing else runs there: Pilot's environment's timer is armed.
        send_leases(starts._container)
        assert _row(session, env_id).stop_due_at is not None
        clear_after_commit_callbacks()

    def test_it_moves_the_item_and_its_state(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
        engine_events: list[EngineEvent],
    ) -> None:
        run = _running(starts, session, project)
        engine_events.clear()

        with scoped_session(container) as db:
            starts.stop(db, run.id, person)

        assert _moves(engine_events) == [
            WorkMoved(project.id, run.id),
            ProjectChanged(project.id),
        ]

    def test_a_starting_work_item_is_stopped_and_its_loop_sends_nothing(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        work = _start_work(starts, session, project)

        starts.stop(session, work.id, person)
        assert "_InterruptStart" not in _callbacks()
        clear_after_commit_callbacks()
        _run(starts, _read(session, work.id))

        run = _read(session, work.id)
        assert (run.state_code, run.environment_id) == (SessionState.STOPPED, None)
        (brief,) = _turns(session, run.id)
        assert brief.ended_at == run.stopped_at == run.turn_ended_at
        assert fake.calls == []
        # C13: the unsent Turn's last record says that it was stopped.
        last = _records(session, run.id)[-1]
        assert (last.turn, last.record.kind_code, last.record.payload) == (
            1,
            RecordKind.SERVER,
            {"type": STOPPED_UNSENT},
        )

    def test_a_held_work_item_is_stopped_and_nothing_of_it_starts_afterwards(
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
        controller_outage.probe_answered()
        _release(starts)
        _run(starts, _read(session, work.id))

        run = _read(session, work.id)
        assert run.state_code == SessionState.STOPPED
        (brief,) = _turns(session, run.id)
        assert brief.ended_at is not None
        assert fake.calls == []
        # Nothing of its start: the stop's record alone.
        assert _server(session, run.id) == [(1, {"type": STOPPED_UNSENT})]

    def test_a_held_work_item_stopped_has_the_environment_pilot_created_stopped(
        self,
        container: ServiceContainer,
        fake: _Recording,
        supervise: Supervise,
        session: DbSession,
        project: Project,
        person: User,
        controller_outage: ControllerOutage,
    ) -> None:
        # Review r1, F1: its create's row committed, its settle unanswered and
        # its bring-up come to a running pod meanwhile; no time to stand idle.
        starts, environments, _, _ = _services(
            container, supervise, stop_after=timedelta(0)
        )
        fake.during_provision = fake.outage
        run = _start(starts, session, project)
        _run(starts, run)
        assert _read(session, run.id).state_code == SessionState.HELD
        env_id = _env(session, run.id)
        assert _row(session, env_id).started_pod_at is None
        fake.outage(on=False)
        controller_outage.probe_answered()

        starts.stop(session, run.id, person)
        clear_after_commit_callbacks()
        send_leases(container)
        claim_stop(container, environments, supervise).run(session)

        assert fake.environment(env_id).status == "stopped"
        row = _row(session, env_id)
        assert (row.server_started_at, row.stop_due_at) == (None, None)

    def test_a_stop_while_its_session_is_created_sends_nothing(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        work = _start_work(starts, session, project)
        client = container.controller_sessions()
        create = client.create_headless_session

        def stopped_meanwhile(*args: Any) -> Any:
            created = create(*args)
            starts.stop(session, work.id, person)
            session.flush()
            return created

        monkeypatch.setattr(client, "create_headless_session", stopped_meanwhile)

        _run(starts, _read(session, work.id))
        clear_after_commit_callbacks()

        run = _read(session, work.id)
        assert (run.state_code, run.controller_session) == (SessionState.STOPPED, None)
        env_id = _env(session, run.id)
        (created,) = fake.sessions(env_id)
        assert _sends(fake, env_id, created.name) == 0

    def test_an_idle_work_item_owed_its_nudge_is_stopped_and_owed_it_no_more(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        """W8: a run halted at its turn's end, stopped as Stop and take over
        stops it, not done (D097)."""
        halted = _halted_end(starts, fake, session, project)
        (turn,) = _turns(session, halted.id)
        ended_at = turn.ended_at
        records = len(_records(session, halted.id))
        before = datetime.now(UTC)

        stopped = starts.stop(session, halted.id, person)

        assert (
            stopped.state_code,
            stopped.stopped_by_user_id,
            stopped.nudge_owed_at,
            stopped.turn_ended_at,
        ) == (SessionState.STOPPED, person.id, None, ended_at)
        assert stopped.stopped_at is not None and stopped.stopped_at >= before
        (turn,) = _turns(session, halted.id)
        assert turn.ended_at == ended_at
        # Its turn had ended: nothing to interrupt, nothing more recorded.
        assert "_InterruptStart" not in _callbacks()
        assert len(_records(session, halted.id)) == records
        assert session.get_one(Item, halted.id).done_at is None
        clear_after_commit_callbacks()

        # The halt lifted, nothing carries it on.
        _usage(session, week=0.5, five_hour=0.1)
        _nudge(starts)

        assert _read(session, halted.id).state_code == SessionState.STOPPED
        assert len(_turns(session, halted.id)) == 1

    def test_an_idle_work_items_stop_moves_the_item_and_its_state(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
        engine_events: list[EngineEvent],
    ) -> None:
        halted = _halted_end(starts, fake, session, project)
        engine_events.clear()

        with scoped_session(container) as db:
            starts.stop(db, halted.id, person)

        assert _moves(engine_events) == [
            WorkMoved(project.id, halted.id),
            ProjectChanged(project.id),
        ]

    @pytest.mark.parametrize(
        ("state", "refusal"),
        [
            # Idle with no nudge owed: its run went to its end.
            (SessionState.IDLE, "its turn has ended"),
            (SessionState.STOPPED, "it is stopped already"),
            (SessionState.FAILED, "it has failed"),
            (SessionState.ENDED, "its session has ended"),
        ],
    )
    def test_a_work_item_neither_running_starting_nor_held_is_refused(
        self,
        starts: SessionStartService,
        session: DbSession,
        project: Project,
        person: User,
        state: SessionState,
        refusal: str,
    ) -> None:
        run = _start(starts, session, project)
        run.state_code = state
        session.flush()

        with pytest.raises(InvalidOperationException, match=refusal):
            starts.stop(session, run.id, person)

        assert _read(session, run.id).stopped_at is None

    def test_a_session_with_no_work_item_is_refused(
        self,
        starts: SessionStartService,
        session: DbSession,
        project: Project,
        environment: Environment,
        person: User,
    ) -> None:
        chat = _chat(session, project, environment, SessionState.RUNNING)

        with pytest.raises(InvalidOperationException, match="it is no work item"):
            starts.stop(session, chat.id, person)

    def test_a_job_pilots_own_work_is_refused(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        session: DbSession,
        project: Project,
        environment: Environment,
        person: User,
    ) -> None:
        """F26.3: Pilot's own work has no Stop."""
        job = _job(container, session, project, environment, SessionState.RUNNING)

        with pytest.raises(InvalidOperationException) as raised:
            starts.stop(session, job.id, person)

        assert raised.value.message == (
            "Cannot stop Setting up the project because it is Pilot's own work"
        )
        assert _read(session, job.id).state_code is SessionState.RUNNING

    def test_an_unknown_session_is_not_found(
        self, starts: SessionStartService, session: DbSession, person: User
    ) -> None:
        with pytest.raises(RecordNotFoundException):
            starts.stop(session, uuid.uuid4(), person)


class TestStopChat:
    """The chat's Stop (F44): its Session stopped as a work item's Stop stops
    one, refused in the chat's words when there is nothing to stop."""

    def test_a_running_chat_is_stopped_its_turn_left_to_its_relay(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        run = _chat_in_flight(container, session, project, person, SessionState.RUNNING)

        stopped = starts.stop_chat(session, run.id, person, "stop Pilot in Camp")

        assert (
            stopped.state_code,
            stopped.stopped_by_user_id,
            stopped.current_line,
            stopped.turn_ended_at,
        ) == (SessionState.STOPPED, person.id, None, None)
        (turn,) = _turns(session, run.id)
        assert turn.ended_at is None
        # The interrupt runs once the stop commits.
        assert "_InterruptStart" in _callbacks()
        clear_after_commit_callbacks()

    def test_a_starting_chat_ends_its_turn_unsent_and_moves_the_project(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        session: DbSession,
        project: Project,
        person: User,
        engine_events: list[EngineEvent],
    ) -> None:
        run = _chat_in_flight(
            container, session, project, person, SessionState.STARTING
        )
        engine_events.clear()

        with scoped_session(container) as db:
            starts.stop_chat(db, run.id, person, "stop Pilot in Camp")

        run = _read(session, run.id)
        (turn,) = _turns(session, run.id)
        assert run.state_code == SessionState.STOPPED
        assert turn.ended_at == run.stopped_at == run.turn_ended_at
        # C13: after the person's message, the record of its stop.
        assert [
            (stored.turn, stored.record.kind_code, stored.record.payload)
            for stored in _records(session, run.id)
        ][-1] == (1, RecordKind.SERVER, {"type": STOPPED_UNSENT})
        assert _records(session, run.id)[0].record.kind_code == RecordKind.SEND
        # A chat's Session has no work item; its state's move is the project's.
        assert _moves(engine_events) == [ProjectChanged(project.id)]

    @pytest.mark.parametrize(
        ("state", "refusal"),
        [
            (SessionState.IDLE, "it is not answering"),
            (SessionState.STOPPED, "it was stopped already"),
            (SessionState.ENDED, "its session has ended"),
            (SessionState.FAILED, "its session failed to start"),
        ],
    )
    def test_a_chat_neither_running_starting_nor_held_is_refused(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        session: DbSession,
        project: Project,
        person: User,
        state: SessionState,
        refusal: str,
    ) -> None:
        run = _chat_in_flight(container, session, project, person, state)

        with pytest.raises(InvalidOperationException) as raised:
            starts.stop_chat(session, run.id, person, "stop Pilot in Camp")

        assert raised.value.message == f"Cannot stop Pilot in Camp because {refusal}"
        assert _read(session, run.id).stopped_at is None


class TestStopProject:
    """Finish's and Archive's stop (F5.1, F128.1; V11)."""

    def test_every_session_running_starting_or_held_is_stopped(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        environment: Environment,
        person: User,
        controller_outage: ControllerOutage,
    ) -> None:
        running = _running(starts, session, project)
        starting = _start(starts, session, project)
        chat = _chat(session, project, environment, SessionState.STARTING)
        controller_outage.call_unanswered()
        held = _start(starts, session, project)
        controller_outage.probe_answered()
        idle = _start(starts, session, project)
        idle.state_code = SessionState.IDLE
        other = Project(created_by_user_id=person.id)
        session.add(other)
        session.flush()
        elsewhere = _start(starts, session, other)
        at = datetime.now(UTC)

        starts.stop_project(session, project, person, at)

        for stopped in (running.id, starting.id, chat.id, held.id):
            run = _read(session, stopped)
            assert (run.state_code, run.stopped_at, run.stopped_by_user_id) == (
                SessionState.STOPPED,
                at,
                person.id,
            )
        # A start under way or held: its Turn ended unsent, so recorded.
        for unsent in (starting.id, chat.id, held.id):
            assert _server(session, unsent)[-1] == (1, {"type": STOPPED_UNSENT})
        assert (1, {"type": STOPPED_UNSENT}) not in _server(session, running.id)
        assert _read(session, idle.id).state_code == SessionState.IDLE
        assert _read(session, elsewhere.id).state_code == SessionState.STARTING
        # No controller call in the transaction: the interrupt follows its commit.
        assert "_InterruptStart" in _callbacks()
        clear_after_commit_callbacks()


class TestHardStop:
    """A usage halt's hard stop: every running work item stopped as Stop
    stops one, by Pilot, the conversation kept, its nudge owed (F135.6; DB
    269; V14)."""

    def test_a_running_work_item_is_stopped_by_pilot_its_nudge_owed(
        self,
        hard_starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        engine_events: list[EngineEvent],
    ) -> None:
        run = _running(hard_starts, session, project)
        env_id = _env(session, run.id)
        name, conversation = run.controller_session, run.conversation_id
        _usage(session, week=0.95, five_hour=0.1)
        engine_events.clear()
        before = datetime.now(UTC)

        _hard_stop(hard_starts)

        stopped = _read(session, run.id)
        assert stopped.state_code == SessionState.STOPPED
        assert stopped.stopped_by_user_id == _pilot_id(session)
        assert stopped.stopped_at is not None and stopped.stopped_at >= before
        assert stopped.nudge_owed_at == stopped.stopped_at
        assert stopped.current_line is None
        # The conversation kept: its controller session, its turn left to the
        # relay the interrupt ends.
        assert (stopped.controller_session, stopped.conversation_id) == (
            name,
            conversation,
        )
        (brief,) = _turns(session, run.id)
        assert brief.ended_at is None
        assert name is not None and fake.session(env_id, name).status == "busy"
        send_leases(hard_starts._container)
        assert _row(session, env_id).stop_due_at is not None
        assert _moves(engine_events) == [
            WorkMoved(project.id, run.id),
            ProjectChanged(project.id),
        ]

    def test_only_the_running_work_items_are_stopped(
        self,
        container: ServiceContainer,
        hard_starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        environment: Environment,
    ) -> None:
        """A chat's and a job's go on (F135); a work item starting or held
        has sent no turn, and the gate holds it from here."""
        running = _running(hard_starts, session, project)
        starting = _start_work(hard_starts, session, project)
        chat = _chat(session, project, environment, SessionState.RUNNING)
        job = _job(container, session, project, environment, SessionState.RUNNING)
        _usage(session, week=0.95, five_hour=0.1)
        held = _held(hard_starts, session, project)

        _hard_stop(hard_starts)

        assert {
            run_id: _read(session, run_id).state_code
            for run_id in (running.id, starting.id, chat.id, job.id, held.id)
        } == {
            running.id: SessionState.STOPPED,
            starting.id: SessionState.STARTING,
            chat.id: SessionState.RUNNING,
            job.id: SessionState.RUNNING,
            held.id: SessionState.HELD,
        }
        assert [
            run_id
            for run_id in (starting.id, chat.id, job.id, held.id)
            if _read(session, run_id).nudge_owed_at is not None
        ] == []

    @pytest.mark.parametrize(
        ("week", "five_hour"),
        [(0.5, 0.1), (0.5, 0.8)],
        ids=["no halt", "the cooperative stop's"],
    )
    def test_no_hard_stop_halt_holding_stops_nothing(
        self,
        hard_starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        week: float,
        five_hour: float,
    ) -> None:
        """Read again under the Session's lock: a halt lifted, or an
        overrule made, since the loop was asked for stops nothing."""
        run = _running(hard_starts, session, project)
        _usage(session, week=week, five_hour=five_hour)

        _hard_stop(hard_starts)

        after = _read(session, run.id)
        assert (after.state_code, after.nudge_owed_at) == (SessionState.RUNNING, None)

    def test_the_week_halts_cooperative_stop_stops_nothing(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        run = _running(starts, session, project)
        _usage(session, week=0.95, five_hour=0.8)

        _hard_stop(starts)

        assert _read(session, run.id).state_code == SessionState.RUNNING

    def test_its_line_is_told_again_at_each_release_and_a_persons_stop_is_not(
        self,
        hard_starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
        engine_events: list[EngineEvent],
    ) -> None:
        """The halt its line names is read at display (decision 66): a
        halt's turn, which asks for the release, may move it."""
        halted = _running(hard_starts, session, project)
        by_a_person = _running(hard_starts, session, project)
        hard_starts.stop(session, by_a_person.id, person)
        clear_after_commit_callbacks()
        _usage(session, week=0.95, five_hour=0.1)
        _hard_stop(hard_starts)
        _usage(session, week=0.5, five_hour=0.8)
        heard = len(engine_events)

        _release(hard_starts)

        assert _moves(engine_events[heard:]) == [WorkMoved(project.id, halted.id)]
        status = work_status(
            session,
            [halted.id],
            unreachable=False,
            halts=hard_starts._halts,
            slots=hard_starts._slots,
            estimates=ESTIMATES,
            uses=hard_starts._uses(),
        )[halted.id]
        assert status.stopped_cause == StopCause.FIVE_HOUR_HALT

    def test_a_loop_told_to_stop_stops_no_more(
        self,
        hard_starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        run = _running(hard_starts, session, project)
        _usage(session, week=0.95, five_hour=0.1)
        handle = LoopHandle(f"{START_JOB}:{HARD_STOP_KEY}")
        handle._request_stop()

        hard_starts.stop_halted(handle)

        assert _read(session, run.id).state_code == SessionState.RUNNING


class TestHardStopLoop:
    """The hard stop's loop, from its ask to the turn its interrupt ends,
    on a database of its own (F135.6, F67.1)."""

    def test_a_running_work_item_ends_its_turn_interrupted_stopped_by_pilot(
        self,
        committed_app: Flask,
        committed_fake: _Recording,
        supervise: Supervise,
    ) -> None:
        container = committed_app.container
        starts, _, _, coordinator = _services(container, supervise, halts=HARD_HALTS)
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
        committed_fake.play(env_id, name, raw_turn("turn_text")[:3])
        with scoped_session(container) as db:
            _usage(db, week=0.95, five_hour=0.1)

        starts.hard_stop()

        def interrupted() -> bool:
            with scoped_session(container) as db:
                return all(turn.ended_at for turn in _turns(db, work_id))

        wait_until(interrupted, "the stopped turn ended")
        result = committed_fake.session(env_id, name).result
        assert result is not None and result["interrupted"]
        run = _committed(container, work_id)
        assert run.state_code == SessionState.STOPPED
        assert run.nudge_owed_at is not None
        assert run.controller_session == name
        with scoped_session(container) as db:
            assert run.stopped_by_user_id == _pilot_id(db)
            assert db.get_one(Item, work_id).done_at is None

    @pytest.mark.parametrize("met", ["its turn's end", "its lock let go"])
    def test_it_takes_the_projects_row_before_the_sessions(
        self,
        committed_app: Flask,
        committed_fake: _Recording,
        supervise: Supervise,
        met: str,
    ) -> None:
        """P-356: the hard stop meeting a transaction that holds the
        project's row for update and then takes the Session's, as a worker's
        turn end, a take-over, or Pilot's stop or Finish does, waits on the
        row before it locks the Session. Both commit: a run the other left
        idle is not stopped."""
        container = committed_app.container
        starts, _, _, coordinator = _services(container, supervise, halts=HARD_HALTS)
        project_id = _committed_project(container)
        coordinator.fire_startup()
        work_id = _committed_work(starts, container, project_id)
        wait_until(
            lambda: _committed(container, work_id).state_code == SessionState.RUNNING,
            "the brief sent",
        )
        with scoped_session(container) as db:
            _usage(db, week=0.95, five_hour=0.1)

        holder = container.session_maker()()
        try:
            holder.execute(
                text("SELECT id FROM projects WHERE id = :id FOR UPDATE"),
                {"id": project_id},
            )
            stopping = in_thread(lambda: _hard_stop(starts))
            wait_until(lambda: lock_waits(container) == 1, "the hard stop waiting")
            run = holder.get(models.Session, work_id, with_for_update={"nowait": True})
            assert run is not None
            if met == "its turn's end":
                run.state_code = SessionState.IDLE
                holder.commit()
            else:
                holder.rollback()
        finally:
            holder.close()
        stopping.result()

        after = _committed(container, work_id)
        if met == "its turn's end":
            assert (after.state_code, after.nudge_owed_at) == (SessionState.IDLE, None)
        else:
            assert after.state_code == SessionState.STOPPED
            assert after.nudge_owed_at == after.stopped_at
