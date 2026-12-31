"""The send of a turn already written (design 2 §9; D004). The send's tests run on the test's session."""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy.orm import Session as DbSession
from werkzeug.wrappers import Request, Response

from app import models
from app.exceptions import RecordNotFoundException
from app.models import Project, Turn, User
from app.models.reference import RecordKind, SessionState, TurnCause
from app.services.container import ServiceContainer
from app.services.controller_session_shapes import HeadlessCreateRequest
from app.services.relay_send import SEND_FAILED, SESSION_GONE, STARTING
from app.services.relay_service import RelayService
from app.services.supervisor import LoopHandle
from app.utils import after_commit as after_commit_module
from app.utils.after_commit import clear_after_commit_callbacks
from tests.services.relay.support import (
    CAMP,
    ENV,
    STOP_AFTER,
    _agent_session,
    _carrying_on,
    _environment_row,
    _headless,
    _records,
    _relay,
    _relay_service,
    _row,
    _send,
    _SendWatched,
    _turn_of,
)
from tests.support.fake_controller import (
    ControllerClient,
    ServedFakeController,
    client_of,
    raw_turn,
)
from tests.support.supervisor import Supervise

pytestmark = pytest.mark.usefixtures("store")


class TestSendTurn:
    def _brief(self, db: DbSession, run: models.Session) -> Turn:
        """The first Turn, written before the environment was up."""
        turn = Turn(
            session_id=run.id,
            seq=1,
            message="The brief",
            started_at=datetime.now(UTC) - timedelta(minutes=5),
            cause_code=TurnCause.BRIEF,
        )
        db.add(turn)
        db.flush()
        return turn

    def test_a_turn_written_before_its_send_is_sent(
        self,
        session: DbSession,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        project: Project,
    ) -> None:
        _environment_row(session, due=datetime.now(UTC) + STOP_AFTER)
        run = _agent_session(
            session, project, controller_session, SessionState.STARTING
        )
        starting = {"state": "starting", "since": "2026-01-01T12:00:00+00:00"}
        run.current_line = starting | {"text": "Creating the session…"}
        brief = self._brief(session, run)
        before = datetime.now(UTC)

        sent = relays.send_turn(session, brief.id)
        clear_after_commit_callbacks()

        assert sent is brief
        assert brief.started_at >= before
        assert (brief.ended_at, brief.error) == (None, None)
        assert fake_controller.session(ENV, controller_session).status == "busy"
        assert run.state_code == SessionState.RUNNING
        assert run.turn_started_at == brief.started_at
        assert run.turns == 1
        assert run.current_line == starting | {"text": "Creating the session…"}
        assert _records(session, run.id) == []
        assert _row(session).stop_due_at is None

    def test_a_persons_turn_is_sent_with_no_send_record_of_its_own(
        self,
        session: DbSession,
        relays: RelayService,
        controller_session: str,
        project: Project,
        person: User,
    ) -> None:
        """A chat's start writes its first Turn's `send` record with the Turn
        (V06)."""
        _environment_row(session)
        run = _agent_session(
            session, project, controller_session, SessionState.STARTING
        )
        brief = self._brief(session, run)
        brief.author_user_id, brief.words = person.id, "The brief"
        brief.cause_code = TurnCause.PERSON
        session.flush()

        relays.send_turn(session, brief.id)
        clear_after_commit_callbacks()

        assert (brief.error, run.state_code) == (None, SessionState.RUNNING)
        assert _records(session, run.id) == []

    def test_one_whose_send_fails_has_its_error(
        self,
        session: DbSession,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        project: Project,
    ) -> None:
        _environment_row(session)
        run = _agent_session(
            session, project, controller_session, SessionState.STARTING
        )
        brief = self._brief(session, run)
        fake_controller.unreachable(ENV)

        relays.send_turn(session, brief.id)

        assert brief.error is not None and "502 worker-unreachable" in brief.error
        assert brief.ended_at is not None
        [failed] = _records(session, run.id)
        assert (failed.record.kind_code, failed.turn) == (RecordKind.SERVER, 1)
        assert failed.record.payload == {"type": SEND_FAILED, "reason": brief.error}
        # What follows is the session start's: the Session is left as it was.
        assert run.state_code == SessionState.STARTING

    def test_a_turn_the_controller_has_already_is_not_sent_again(
        self,
        session: DbSession,
        relays: RelayService,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        controller_session: str,
        project: Project,
    ) -> None:
        _environment_row(session)
        run = _agent_session(
            session, project, controller_session, SessionState.STARTING
        )
        brief = self._brief(session, run)
        # The brief went out before a cut that lost its commit (§8.2).
        controller_client.sessions.send_message(ENV, controller_session, brief.message)
        before = len(fake_controller.calls)

        relays.send_turn(session, brief.id)
        clear_after_commit_callbacks()

        assert fake_controller.calls[before:] == [
            f"GET /environments/{ENV}/sessions/{controller_session}"
        ]
        assert (brief.ended_at, brief.error) == (None, None)
        assert run.state_code == SessionState.RUNNING

    def test_a_turn_a_session_created_anew_under_the_old_name_has_is_not_sent_again(
        self,
        session: DbSession,
        relays: RelayService,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        controller_session: str,
        idle: models.Session,
    ) -> None:
        """The turns the gone session ended count for none of the new one's,
        which took the freed name back (§8.2, §9.6)."""
        for message in ("One", "Two"):
            _send(relays, session, idle, message)
            _turn_of(fake_controller, controller_session, raw_turn("turn_text"))
            _relay(relays, idle)
        controller_client.sessions.end_session(ENV, controller_session)
        _send(relays, session, idle, "Three")
        assert idle.controller_session == controller_session
        # The new session's first turn went out and ended before the relay
        # read it: its result's turn, 1, is below the gone session's last.
        fake_controller.busy(ENV, controller_session)
        fake_controller.finish(ENV, controller_session)
        before = len(fake_controller.calls)

        _relay(relays, idle)

        assert not any(
            call.endswith("/messages") for call in fake_controller.calls[before:]
        )
        assert (idle.state_code, idle.turns) == (SessionState.IDLE, 3)
        results = [
            stored.record.payload["turn"]
            for stored in _records(session, idle.id)
            if stored.record.kind_code == RecordKind.RESULT
        ]
        assert results == [1, 2, 1]

    def test_a_turn_a_fresh_start_under_the_old_name_has_is_not_sent_again(
        self,
        session: DbSession,
        container: ServiceContainer,
        supervise: Supervise,
        project: Project,
    ) -> None:
        """A Resume with no conversation to continue starts the Session fresh
        (`SessionStartService._fresh`), with a `starting` record and no
        `session-gone`: the turns the old session ended under the name the
        new one took back count for none of the new one's (§8.2, §9.6)."""
        fake = _SendWatched(keepalive_seconds=0.2)
        try:
            client = client_of(container, fake)
            relays, _ = _relay_service(container, supervise)
            name = _headless(fake, client)
            _environment_row(session)
            run = _agent_session(session, project, name)
            # Its turns failed to spawn: it recorded no line, and has no
            # conversation to continue.
            for message in ("One", "Two"):
                _send(relays, session, run, message)
                fake.finish(ENV, name, "spawn-failure", "claude did not start")
                _relay(relays, run)
            assert run.conversation_id is None
            client.sessions.end_session(ENV, name)
            # The fresh start: its phase, its create given the freed name, and
            # the Resume's Turn sent.
            container.session_record_service().append(
                run.id,
                RecordKind.SERVER,
                payload={"type": STARTING, "text": "Creating the session…"},
            )
            created = client.sessions.create_headless_session(
                ENV, HeadlessCreateRequest()
            )
            assert created.name == name
            run.token_hash = uuid.uuid4().hex
            run.state_code = SessionState.STARTING
            turn = Turn(
                session_id=run.id,
                seq=3,
                message="Two",
                started_at=datetime.now(UTC),
                cause_code=TurnCause.RESUME,
            )
            session.add(turn)
            session.flush()
            relays.send_turn(session, turn.id)
            clear_after_commit_callbacks()
            # The new session's first turn ended before the relay read it: its
            # result's turn, 1, is below the old session's last.
            fake.finish(ENV, name)
            handle = LoopHandle(f"relay:{run.id}")
            # A second send would leave the turn in flight: the run stops there.
            fake.on_send = lambda to: handle._request_stop()
            before = len(fake.calls)

            relays.relay(run.id, handle)

            assert not any(call.endswith("/messages") for call in fake.calls[before:])
            assert (run.state_code, run.turns) == (SessionState.IDLE, 3)
            results = [
                stored.record.payload["turn"]
                for stored in _records(session, run.id)
                if stored.record.kind_code == RecordKind.RESULT
            ]
            assert results == [1, 2, 1]
        finally:
            fake.close()

    def test_a_turn_whose_name_another_conversation_holds_is_not_sent_there(
        self,
        session: DbSession,
        container: ServiceContainer,
        supervise: Supervise,
        project: Project,
    ) -> None:
        """The environment restarted before the relay's run sent a Turn written
        before its send, and another conversation's create took the freed
        name, idle at turn 0: the run's check takes the Session's controller
        session as gone and resumes it, and sends that session nothing (§8.2,
        §9.6; F59.2)."""
        fake = _SendWatched(keepalive_seconds=0.2)
        try:
            client = client_of(container, fake)
            relays, _ = _relay_service(container, supervise)
            name = _headless(fake, client)
            _environment_row(session)
            run = _agent_session(session, project, name)
            _send(relays, session, run, "One")
            _turn_of(fake, name, raw_turn("turn_text"))
            _relay(relays, run)
            assert run.conversation_id == CAMP
            # A Turn written before its send, as the follow-up turn is (F79).
            turn = Turn(
                session_id=run.id,
                seq=2,
                message="Two",
                started_at=datetime.now(UTC),
                cause_code=TurnCause.FOLLOW_UP,
            )
            session.add(turn)
            run.state_code = SessionState.RUNNING
            run.turns, run.turn_started_at, run.turn_ended_at = 2, turn.started_at, None
            session.flush()
            fake.restart(ENV)
            fake.set_status(ENV, "running")
            assert _carrying_on(client, "conversation-of-a-job") == name
            handle = LoopHandle(f"relay:{run.id}")
            sent: list[str] = []

            def sent_to(to: str) -> None:
                # The run stops at its send, its stream closed as it opens.
                sent.append(to)
                handle._request_stop()

            fake.on_send = sent_to

            relays.relay(run.id, handle)

            held = fake.session(ENV, name)
            assert (held.session_id, held.status, held.turn) == (
                "conversation-of-a-job",
                "idle",
                0,
            )
            assert run.controller_session not in (None, name)
            assert sent == [run.controller_session]
            assert turn.ended_at is not None
            [gone] = [
                stored.record.payload
                for stored in _records(session, run.id)
                if stored.record.kind_code == RecordKind.SERVER
            ]
            assert gone["type"] == SESSION_GONE
            assert gone["reason"].endswith(
                f"session {name} holds conversation conversation-of-a-job, not {CAMP}"
            )
        finally:
            fake.close()

    def test_a_send_another_process_made_first_is_taken_as_sent(
        self,
        session: DbSession,
        container: ServiceContainer,
        supervise: Supervise,
        project: Project,
    ) -> None:
        fake = _Racing(keepalive_seconds=0.2)
        try:
            client = client_of(container, fake)
            relays, _ = _relay_service(container, supervise)
            name = _headless(fake, client)
            _environment_row(session)
            run = _agent_session(session, project, name, SessionState.STARTING)
            brief = self._brief(session, run)

            relays.send_turn(session, brief.id)
            clear_after_commit_callbacks()

            path = f"/environments/{ENV}/sessions"
            assert fake.calls[-3:] == [
                f"GET {path}/{name}",
                f"POST {path}/headless/{name}/messages",
                f"GET {path}/{name}",
            ]
            assert (brief.ended_at, brief.error) == (None, None)
            assert run.state_code == SessionState.RUNNING
            assert _records(session, run.id) == []
        finally:
            fake.close()

    def test_a_turn_another_process_made_running_is_left_as_it_is(
        self,
        session: DbSession,
        relays: RelayService,
        controller_client: ControllerClient,
        controller_session: str,
        project: Project,
    ) -> None:
        _environment_row(session)
        run = _agent_session(
            session, project, controller_session, SessionState.STARTING
        )
        brief = self._brief(session, run)
        controller_client.sessions.send_message(ENV, controller_session, brief.message)
        # Another process's send of it committed, and its relay wrote a line.
        working = {
            "state": "working",
            "since": "2026-01-01T12:00:00+00:00",
            "step": {"tool": "Bash", "input": {"command": "ls"}},
        }
        run.state_code = SessionState.RUNNING
        run.current_line = working
        started = brief.started_at
        session.flush()

        relays.send_turn(session, brief.id)
        clear_after_commit_callbacks()

        assert run.current_line == working
        assert brief.started_at == started
        assert run.turn_started_at is None

    def test_a_turn_a_stop_ended_while_its_send_went_out_is_in_flight_again(
        self,
        session: DbSession,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        project: Project,
        person: User,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        _environment_row(session)
        run = _agent_session(
            session, project, controller_session, SessionState.STARTING
        )
        brief = self._brief(session, run)
        deliver = relays._deliver_once

        def stopped_meanwhile(*args: Any) -> None:
            deliver(*args)
            run.state_code = SessionState.STOPPED
            run.stopped_by_user_id = person.id
            brief.ended_at = datetime.now(UTC)
            session.flush()

        monkeypatch.setattr(relays, "_deliver_once", stopped_meanwhile)

        relays.send_turn(session, brief.id)

        # The controller has it: its relay records it, and the interrupt ends it.
        assert {
            type(callback).__name__ for callback in after_commit_module._callbacks.get()
        } >= {"_RelayStart", "_InterruptStart"}
        clear_after_commit_callbacks()
        assert fake_controller.session(ENV, controller_session).status == "busy"
        assert (brief.ended_at, brief.error) == (None, None)
        assert (run.state_code, run.turn_ended_at) == (SessionState.STOPPED, None)

    def test_a_turn_another_process_relayed_to_its_end_under_a_stop_stays_ended(
        self,
        session: DbSession,
        relays: RelayService,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        controller_session: str,
        project: Project,
    ) -> None:
        _environment_row(session)
        run = _agent_session(session, project, controller_session, SessionState.STOPPED)
        brief = self._brief(session, run)
        controller_client.sessions.send_message(ENV, controller_session, brief.message)
        _turn_of(fake_controller, controller_session, raw_turn("turn_text"))
        run.state_code = SessionState.RUNNING
        _relay(relays, run)
        run.state_code = SessionState.STOPPED
        session.flush()
        ended = brief.ended_at

        relays.send_turn(session, brief.id)

        assert after_commit_module._callbacks.get() == ()
        assert brief.ended_at == ended is not None

    def test_an_unknown_turn_is_refused(
        self, session: DbSession, relays: RelayService
    ) -> None:
        with pytest.raises(RecordNotFoundException):
            relays.send_turn(session, 999_999)


class _Racing(ServedFakeController):
    """The fake, where another process's send lands right after the first
    status snapshot it answers."""

    def __init__(self, keepalive_seconds: float) -> None:
        super().__init__(keepalive_seconds)
        self._raced = False

    def _get_session(self, request: Request, env_id: str, name: str) -> Response:
        response = super()._get_session(request, env_id, name)
        if not self._raced:
            self._raced = True
            self.busy(env_id, name)
        return response
