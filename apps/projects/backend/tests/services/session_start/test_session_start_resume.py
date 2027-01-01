"""A work item's Resume (F67.2, F26.7; R15's rule; review A1; V04, V05)."""

import uuid
from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app.agents.controller_shapes import EnvironmentStatus
from app.database import scoped_session
from app.engine.bus import EngineEvent, ProjectChanged, WorkMoved
from app.exceptions import InvalidOperationException, RecordNotFoundException
from app.models import Environment, Item, Project, User
from app.models.reference import ProjectState, SessionState, TurnCause
from app.schemas.timeline_work import HeldReason
from app.services.container import ServiceContainer
from app.services.controller_outage import ControllerOutage
from app.services.controller_problems import ControllerProblem
from app.services.controller_session_shapes import HeadlessCreateRequest
from app.services.relay_send import SESSION_GONE
from app.services.relay_service import CONTINUE
from app.services.session_start_held import START_FAILED
from app.services.session_start_service import SessionStartService
from app.services.timeline_status import work_status
from app.utils.after_commit import clear_after_commit_callbacks
from tests.services.session_start.support import (
    BRIEF,
    CREATE_ENVIRONMENT,
    CREATING,
    CWD,
    PREPARING,
    SLUG,
    STARTING_ENV,
    _calls_on,
    _chat,
    _env,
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
    _verbs,
)
from tests.services.session_start.support_runs import (
    _callbacks,
    _claim,
    _failed_before_its_first_line,
    _named,
    _running,
    _stopped_item,
    _turn_ends,
)
from tests.support.environments import claim_stop
from tests.support.estimates import ESTIMATES
from tests.support.leases import send_leases
from tests.support.supervisor import Supervise

pytestmark = pytest.mark.usefixtures("store")


class TestResume:
    """A work item's Resume (F67.2, F26.7; R15's rule; review A1; V04, V05)."""

    def test_a_stopped_work_item_resumes_with_continue_through_the_start(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        stopped = _stopped_item(starts, fake, session, project, person)
        env_id = _env(session, stopped.id)
        name = stopped.controller_session
        records = len(_records(session, stopped.id))

        run = starts.resume(session, stopped.id)

        assert run.state_code == SessionState.STARTING
        brief, resumed = _turns(session, run.id)
        assert resumed.cause_code is TurnCause.RESUME
        assert (resumed.seq, resumed.message, resumed.author_user_id) == (
            2,
            CONTINUE,
            None,
        )
        assert resumed.ended_at is None
        assert (run.turns, run.turn_started_at, run.turn_ended_at) == (
            2,
            resumed.started_at,
            None,
        )
        # Its controller session takes the turn: no phase of a start.
        assert len(_records(session, run.id)) == records
        assert run.current_line is None
        # The facts of the stop stay (DB s-15).
        assert (run.stopped_at, run.stopped_by_user_id) == (
            stopped.stopped_at,
            person.id,
        )
        assert "_LoopStart" in _callbacks()
        clear_after_commit_callbacks()

        _run(starts, run)

        run = _read(session, run.id)
        assert run.state_code == SessionState.RUNNING
        assert (run.controller_session, run.environment_id) == (name, env_id)
        assert name is not None and fake.session(env_id, name).status == "busy"
        assert _sends(fake, env_id, name) == 2
        # "running N min" counts from the Resume's send.
        assert run.started_at == _turns(session, run.id)[1].started_at
        assert session.scalars(select(Item)).all() == [session.get_one(Item, run.id)]
        assert fake.calls.count(CREATE_ENVIRONMENT) == 1
        # It continues in the tree as the session left it (F131.2).
        assert _verbs(fake, env_id) == []
        assert fake.environment(env_id).resets == 0

    def test_one_stopped_by_its_environment_in_error_starts_it_again_and_continues(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        """D2 (V15): KubeCoder's way out of `error` is a start ("recover it
        with /start"); the tree is not reset."""
        stopped = _stopped_item(starts, fake, session, project, person)
        env_id = _env(session, stopped.id)
        fake.set_status(env_id, "error")

        run = starts.resume(session, stopped.id)
        clear_after_commit_callbacks()
        _run(starts, run)

        run = _read(session, run.id)
        assert run.state_code == SessionState.RUNNING
        assert run.environment_id == env_id
        assert fake.environment(env_id).status == "running"
        assert _verbs(fake, env_id) == ["start"]
        assert fake.environment(env_id).resets == 0
        assert run.conversation_id == "conv-1"
        assert _turns(session, run.id)[1].message == CONTINUE
        assert _row(session, env_id).server_started_at is not None

    def test_a_failed_start_with_no_environment_resumes_with_the_ended_turns_message_in_one_it_creates(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        # A failed start: the controller refused the environment's create.
        fake.capped()
        work = _start_work(starts, session, project)
        _run(starts, _read(session, work.id))
        assert _read(session, work.id).state_code == SessionState.FAILED
        fake.capped(on=False)

        run = starts.resume(session, work.id)
        clear_after_commit_callbacks()

        assert run.error is None
        _, resumed = _turns(session, run.id)
        # Why it was sent, not what it carries.
        assert (resumed.message, resumed.cause_code) == (BRIEF, TurnCause.RESUME)
        _run(starts, run)
        run = _read(session, run.id)
        assert run.state_code == SessionState.RUNNING
        env_id = _env(session, run.id)
        assert fake.created == [env_id]
        assert _server(session, run.id)[-2:] == [(None, PREPARING), (None, CREATING)]
        (created,) = fake.sessions(env_id)
        assert fake.create_bodies == [{"cwd": CWD}]
        assert _sends(fake, env_id, created.name) == 1

    @pytest.mark.parametrize("state", ["running", "error", "stopped"])
    def test_one_with_no_conversation_is_a_fresh_start_in_its_environment_reset(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        state: EnvironmentStatus,
    ) -> None:
        # Review B1: its environment as the failure left it, in error, or
        # stopped by the timer.
        failed = _failed_before_its_first_line(starts, fake, session, project)
        env_id = _env(session, failed.id)
        earlier = failed.token_hash
        if state != "running":
            fake.set_status(env_id, state)
        records = len(_records(session, failed.id))

        run = starts.resume(session, failed.id)
        clear_after_commit_callbacks()

        # Taken back as a take takes one: its claim cleared, its reset still
        # to make, its phase the rename's, and the earlier start's controller
        # session not its own.
        assert run.controller_session is None
        assert _claim(_row(session, env_id)) == (None, None, None)
        assert len(_records(session, run.id)) == records

        _run(starts, run)

        run = _read(session, run.id)
        assert (run.state_code, run.environment_id) == (SessionState.RUNNING, env_id)
        assert _verbs(fake, env_id) == ["rename", "stop", "reset"]
        assert fake.environment(env_id).resets == 1
        # Created anew, the reset having swept the earlier one.
        assert run.controller_session is not None and run.token_hash != earlier
        assert [each.name for each in fake.sessions(env_id)] == [run.controller_session]
        assert fake.create_bodies[-1] == {"cwd": CWD}
        assert [turn.message for turn in _turns(session, run.id)] == [BRIEF, BRIEF]
        assert _server(session, run.id)[-2:] == [(None, PREPARING), (None, CREATING)]
        row = _row(session, env_id)
        assert row.started_pod_at == fake.environment(env_id).pod_started_at
        assert row.started_pod_at is not None

    @pytest.mark.parametrize("leaving", ["deleting", "gone"])
    def test_one_with_no_conversation_lets_its_environment_go_when_it_is_leaving(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        leaving: str,
    ) -> None:
        failed = _failed_before_its_first_line(starts, fake, session, project)
        env_id = _env(session, failed.id)
        if leaving == "gone":
            fake.remove_environment(env_id)
        else:
            fake.set_status(env_id, "deleting")
        _row(session, env_id).last_state = leaving
        session.flush()
        calls = len(_calls_on(fake, env_id))

        run = starts.resume(session, failed.id)
        clear_after_commit_callbacks()

        assert run.environment_id is None
        _run(starts, run)
        run = _read(session, run.id)
        assert run.state_code == SessionState.RUNNING
        # No free one to take: it creates one.
        assert fake.created == [env_id, _env(session, run.id)]
        assert len(_calls_on(fake, env_id)) == calls
        assert _server(session, run.id)[-1] == (None, CREATING)

    def test_one_with_no_conversation_held_and_stopped_leaves_it_under_the_timer(
        self,
        container: ServiceContainer,
        fake: _Recording,
        supervise: Supervise,
        session: DbSession,
        project: Project,
        person: User,
        controller_outage: ControllerOutage,
    ) -> None:
        # V19, D1: its claim cleared at its Resume, its reset never made.
        starts, environments, _, _ = _services(
            container, supervise, stop_after=timedelta(0)
        )
        failed = _failed_before_its_first_line(starts, fake, session, project)
        env_id = _env(session, failed.id)
        controller_outage.call_unanswered()
        run = starts.resume(session, failed.id)
        clear_after_commit_callbacks()
        assert run.state_code == SessionState.HELD
        assert _claim(_row(session, env_id)) == (None, None, None)

        starts.stop(session, run.id, person)
        clear_after_commit_callbacks()
        send_leases(container)
        claim_stop(container, environments, supervise).run(session)

        assert fake.environment(env_id).status == "stopped"
        assert fake.environment(env_id).resets == 0
        assert _claim(_row(session, env_id)) == (None, None, None)

    def test_a_failed_turn_resumes_its_error_cleared(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        run = _running(starts, session, project)
        _named(fake, run)
        _turn_ends(starts, fake, run, "error")
        assert _read(session, run.id).state_code == SessionState.FAILED

        resumed = starts.resume(session, run.id)
        clear_after_commit_callbacks()
        _run(starts, resumed)

        run = _read(session, run.id)
        assert run.state_code == SessionState.RUNNING
        assert [turn.message for turn in _turns(session, run.id)] == [BRIEF, CONTINUE]
        assert (
            work_status(
                session,
                [run.id],
                unreachable=False,
                halts=starts._halts,
                slots=starts._slots,
                estimates=ESTIMATES,
                uses=starts._uses(),
            )[run.id].error
            is None
        )

    def test_while_the_gate_is_closed_it_is_held_and_runs_once_it_opens(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
        controller_outage: ControllerOutage,
    ) -> None:
        stopped = _stopped_item(starts, fake, session, project, person)
        env_id = _env(session, stopped.id)
        name = stopped.controller_session
        assert name is not None
        controller_outage.call_unanswered()

        run = starts.resume(session, stopped.id)

        assert run.state_code == SessionState.HELD
        assert "_HeldWritten" in _callbacks()
        clear_after_commit_callbacks()
        _, resumed = _turns(session, run.id)
        assert (resumed.message, resumed.ended_at) == (CONTINUE, None)
        status = work_status(
            session,
            [run.id],
            unreachable=True,
            halts=starts._halts,
            slots=starts._slots,
            estimates=ESTIMATES,
            uses=starts._uses(),
        )[run.id]
        assert status.held_reason == HeldReason.CONTROLLER_UNREACHABLE
        # Held in the environment it is bound to, its chip as the row stands.
        assert status.environment is not None
        assert (status.environment.id, status.environment.name) == (env_id, SLUG)
        assert _sends(fake, env_id, name) == 1

        controller_outage.probe_answered()
        _release(starts)
        _run(starts, run)

        assert _read(session, run.id).state_code == SessionState.RUNNING
        assert _sends(fake, env_id, name) == 2

    def test_in_a_paused_project_it_is_held(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        stopped = _stopped_item(starts, fake, session, project, person)
        project.paused = True
        session.flush()

        run = starts.resume(session, stopped.id)
        clear_after_commit_callbacks()

        assert run.state_code == SessionState.HELD
        assert work_status(
            session,
            [run.id],
            unreachable=False,
            halts=starts._halts,
            slots=starts._slots,
            estimates=ESTIMATES,
            uses=starts._uses(),
        )[run.id].held_reason == (HeldReason.PAUSED)

    def test_a_controller_session_gone_is_created_anew_with_its_conversation(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        stopped = _stopped_item(starts, fake, session, project, person)
        env_id = _env(session, stopped.id)
        gone, name = stopped.token_hash, stopped.controller_session
        assert name is not None
        sent = _sends(fake, env_id, name)
        fake.restart(env_id)
        fake.set_status(env_id, "running")
        run = starts.resume(session, stopped.id)
        clear_after_commit_callbacks()

        _run(starts, run)

        run = _read(session, run.id)
        assert run.state_code == SessionState.RUNNING
        # The restart freed the gone session's name for the new one.
        assert run.controller_session == name
        assert run.token_hash != gone
        server = _server(session, run.id)
        assert server[-3][1]["type"] == SESSION_GONE
        assert "404 not-found" in server[-3][1]["reason"]
        assert server[-2:] == [(None, STARTING_ENV), (None, CREATING)]
        assert fake.create_bodies[-1] == {"cwd": CWD, "resume": "conv-1"}
        assert _sends(fake, env_id, name) == sent + 1
        assert fake.calls.count(CREATE_ENVIRONMENT) == 1

    def test_a_name_another_conversation_holds_is_a_controller_session_gone(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        """Its environment restarted while it was stopped, and another
        session took its controller session's name: the Resume carries it on
        in a session of its own, and sends the other one nothing (F59.2)."""
        stopped = _stopped_item(starts, fake, session, project, person)
        env_id = _env(session, stopped.id)
        name = stopped.controller_session
        assert name is not None
        fake.restart(env_id)
        fake.set_status(env_id, "running")
        other = starts._client().create_headless_session(
            env_id, HeadlessCreateRequest(resume="conversation-of-a-job")
        )
        assert other.name == name
        sent = _sends(fake, env_id, name)
        run = starts.resume(session, stopped.id)
        clear_after_commit_callbacks()

        _run(starts, run)

        run = _read(session, run.id)
        assert run.state_code == SessionState.RUNNING
        assert run.controller_session not in (None, name)
        server = _server(session, run.id)
        assert server[-3][1]["type"] == SESSION_GONE
        assert server[-3][1]["reason"].endswith(
            f"session {name} holds conversation conversation-of-a-job, not conv-1"
        )
        assert fake.create_bodies[-1] == {"cwd": CWD, "resume": "conv-1"}
        assert run.controller_session is not None
        assert _sends(fake, env_id, run.controller_session) == 1
        held = fake.session(env_id, name)
        assert (held.session_id, held.status) == ("conversation-of-a-job", "idle")
        assert _sends(fake, env_id, name) == sent

    def test_a_controller_session_another_process_created_anew_under_the_name_stands(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Another process's start of the Resume found the controller session
        gone too, and created it anew under the name the restart freed, with a
        token of its own, before this start took the Session's lock: the name
        alone does not tell the two apart, the token does, and this start
        leaves the Session to that one (§8.1, §9.6)."""
        stopped = _stopped_item(starts, fake, session, project, person)
        env_id = _env(session, stopped.id)
        name = stopped.controller_session
        assert name is not None
        fake.restart(env_id)
        fake.set_status(env_id, "running")
        run = starts.resume(session, stopped.id)
        clear_after_commit_callbacks()
        client = container.controller_sessions()
        holding = client.get_session_holding
        written: list[tuple[int | None, Any]] = []

        def another_process_created_it_anew(*args: Any) -> Any:
            try:
                return holding(*args)
            except ControllerProblem:
                # Its start gave the gone session up and recorded the one it
                # created, its Turn still to send.
                created = client.create_headless_session(
                    env_id, HeadlessCreateRequest(resume="conv-1")
                )
                assert created.name == name
                other = _read(session, run.id)
                other.controller_session = created.name
                other.token_hash = "f" * 64
                session.flush()
                written.extend(_server(session, run.id))
                raise

        monkeypatch.setattr(
            client, "get_session_holding", another_process_created_it_anew
        )
        sent = list(fake.sent)

        _run(starts, run)

        run = _read(session, run.id)
        assert (run.state_code, run.controller_session, run.token_hash) == (
            SessionState.STARTING,
            name,
            "f" * 64,
        )
        assert written and _server(session, run.id) == written
        assert [s.name for s in fake.sessions(env_id)] == [name]
        assert fake.sent == sent

    def test_an_environment_stopped_meanwhile_is_started_again(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        stopped = _stopped_item(starts, fake, session, project, person)
        env_id = _env(session, stopped.id)
        fake.set_status(env_id, "stopped")
        run = starts.resume(session, stopped.id)
        clear_after_commit_callbacks()

        _run(starts, run)

        run = _read(session, run.id)
        assert run.state_code == SessionState.RUNNING
        assert fake.environment(env_id).status == "running"
        assert "409 conflict" in _server(session, run.id)[-3][1]["reason"]
        # Started again, never reset (F131.2).
        assert _verbs(fake, env_id) == ["start"]
        assert fake.environment(env_id).resets == 0
        # Pilot's start brought the pod up: its claim (P2).
        assert _row(session, env_id).started_pod_at == (
            fake.environment(env_id).pod_started_at
        )

    def test_an_environment_the_controller_will_not_start_fails_the_item(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        stopped = _stopped_item(starts, fake, session, project, person)
        env_id = _env(session, stopped.id)
        fake.set_status(env_id, "stopped")
        fake.capped(env_id)
        run = starts.resume(session, stopped.id)
        clear_after_commit_callbacks()

        _run(starts, run)

        run = _read(session, run.id)
        assert run.state_code == SessionState.FAILED
        assert run.error is not None and "environment limit" in run.error
        assert _server(session, run.id)[-2:] == [
            (None, STARTING_ENV),
            (None, {"type": START_FAILED, "reason": run.error}),
        ]
        assert fake.calls.count(CREATE_ENVIRONMENT) == 1

    def test_a_resume_meeting_the_outage_is_held_again(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
        controller_outage: ControllerOutage,
    ) -> None:
        stopped = _stopped_item(starts, fake, session, project, person)
        run = starts.resume(session, stopped.id)
        clear_after_commit_callbacks()
        fake.outage(answer="ingress")

        _run(starts, run)

        assert _read(session, run.id).state_code == SessionState.HELD
        assert controller_outage.holds
        _, resumed = _turns(session, run.id)
        assert (resumed.ended_at, resumed.error) == (None, None)

    def test_a_resume_whose_send_fails_fails_the_item(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        stopped = _stopped_item(starts, fake, session, project, person)
        run = starts.resume(session, stopped.id)
        clear_after_commit_callbacks()
        fake.refuse_sends = True

        _run(starts, run)

        run = _read(session, run.id)
        assert run.state_code == SessionState.FAILED
        _, resumed = _turns(session, run.id)
        assert resumed.ended_at is not None and resumed.error is not None
        assert run.error == resumed.error

    def test_a_resume_in_an_environment_pilot_did_not_bring_up_arms_nothing(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        # Someone stopped and started the environment meanwhile: the pod
        # running there is not Pilot's start's, and its claim has ended.
        stopped = _stopped_item(starts, fake, session, project, person)
        env_id = _env(session, stopped.id)
        row = _row(session, env_id)
        row.server_started_at = row.started_pod_at = row.stop_due_at = None
        session.flush()
        run = starts.resume(session, stopped.id)
        clear_after_commit_callbacks()
        fake.refuse_sends = True

        _run(starts, run)

        assert _read(session, run.id).state_code == SessionState.FAILED
        row = _row(session, env_id)
        assert (row.server_started_at, row.stop_due_at) == (None, None)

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
        stopped = _stopped_item(starts, fake, session, project, person)
        engine_events.clear()

        with scoped_session(container) as db:
            starts.resume(db, stopped.id)

        assert _moves(engine_events) == [
            WorkMoved(project.id, stopped.id),
            ProjectChanged(project.id),
        ]

    @pytest.mark.parametrize(
        ("state", "refusal"),
        [
            (SessionState.HELD, "its start waits at the gate"),
            (SessionState.STARTING, "it is starting"),
            (SessionState.RUNNING, "it is running"),
            (SessionState.IDLE, "its turn has ended"),
            (SessionState.ENDED, "its session has ended"),
        ],
    )
    def test_a_work_item_neither_stopped_nor_failed_is_refused(
        self,
        starts: SessionStartService,
        session: DbSession,
        project: Project,
        state: SessionState,
        refusal: str,
    ) -> None:
        run = _start(starts, session, project)
        run.state_code = state
        session.flush()

        with pytest.raises(InvalidOperationException, match=refusal):
            starts.resume(session, run.id)

        assert len(_turns(session, run.id)) == 1

    def test_a_turn_still_ending_under_its_stop_is_refused(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        run = _running(starts, session, project)
        starts.stop(session, run.id, person)
        clear_after_commit_callbacks()

        with pytest.raises(
            InvalidOperationException, match="its stopped turn is still ending"
        ):
            starts.resume(session, run.id)

    @pytest.mark.parametrize(
        ("standing", "refusal"),
        [
            ({"state_code": ProjectState.FINISHED}, "its project is finished"),
            ({"archived": True}, "its project is archived"),
        ],
    )
    def test_a_finished_or_archived_project_refuses_it(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
        standing: dict[str, Any],
        refusal: str,
    ) -> None:
        stopped = _stopped_item(starts, fake, session, project, person)
        for column, value in standing.items():
            setattr(project, column, value)
        session.flush()

        with pytest.raises(InvalidOperationException, match=refusal):
            starts.resume(session, stopped.id)

    def test_a_session_with_no_work_item_is_refused(
        self,
        starts: SessionStartService,
        session: DbSession,
        project: Project,
        environment: Environment,
    ) -> None:
        chat = _chat(session, project, environment, SessionState.STOPPED)

        with pytest.raises(InvalidOperationException, match="it is no work item"):
            starts.resume(session, chat.id)

    @pytest.mark.parametrize("state", [SessionState.STOPPED, SessionState.FAILED])
    def test_a_job_pilots_own_work_is_refused(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        session: DbSession,
        project: Project,
        environment: Environment,
        state: SessionState,
    ) -> None:
        """F26.3: Pilot's own work has no Resume."""
        job = _job(container, session, project, environment, state)

        with pytest.raises(InvalidOperationException) as raised:
            starts.resume(session, job.id)

        assert raised.value.message == (
            "Cannot resume Setting up the project because it is Pilot's own work"
        )
        assert _read(session, job.id).turns == 1

    def test_no_controller_refuses_it(
        self,
        container: ServiceContainer,
        fake: _Recording,
        supervise: Supervise,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        starts = _services(container, supervise)[0]
        stopped = _stopped_item(starts, fake, session, project, person)
        unconfigured = _services(container, supervise, controller_configured=False)[0]

        with pytest.raises(InvalidOperationException, match="no controller"):
            unconfigured.resume(session, stopped.id)

    def test_an_unknown_session_is_not_found(
        self, starts: SessionStartService, session: DbSession
    ) -> None:
        with pytest.raises(RecordNotFoundException):
            starts.resume(session, uuid.uuid4())
