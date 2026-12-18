"""The relay of a Session stopped under its turn and its interrupt (F67.1), and of a chat closed while its turn ran (F130.1)."""

from datetime import UTC, datetime
from typing import Any, Literal

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.core_exceptions import ExternalServiceException
from app.engine.bus import EngineEvent, ProjectChanged, WorkMoved
from app.models import Chat, DocumentVersion, Project, Turn, User
from app.models.reference import (
    ChatKind,
    CloseCause,
    RecordKind,
    SessionState,
    TurnCause,
    VersionCause,
)
from app.services.chat_close_service import CLOSED
from app.services.container import ServiceContainer
from app.services.controller_client import ControllerClient
from app.services.fake_controller_state import FinishOutcome
from app.services.relay_send import SESSION_GONE
from app.services.relay_service import CONTINUE, ENVIRONMENT_STOPPED, RelayService
from app.services.supervisor import LoopHandle
from tests.services.relay.support import (
    CAMP,
    ENV,
    NOTES,
    _carrying_on,
    _claude,
    _closed_for_good,
    _item_done,
    _jobs_after,
    _moves,
    _read_requested,
    _recorded,
    _records,
    _relay,
    _row,
    _send,
    _sends,
    _servers,
    _stopped,
    _turn_of,
)
from tests.support.fake_controller import ServedFakeController, raw_turn

pytestmark = pytest.mark.usefixtures("store")


class TestStoppedUnderTheTurn:
    """A Session stopped under its turn keeps its relay to the turn's end
    (F67.1; V04)."""

    @pytest.mark.parametrize("outcome", ["interrupted", "success", "error"])
    def test_its_turn_is_relayed_to_its_end_and_it_stays_stopped(
        self,
        session: DbSession,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        project: Project,
        work_item: models.Session,
        person: User,
        engine_events: list[EngineEvent],
        outcome: FinishOutcome,
    ) -> None:
        lines = raw_turn("turn_tool")
        turn = _send(relays, session, work_item)
        at = _stopped(work_item, person)
        offsets = _turn_of(fake_controller, controller_session, lines, outcome)
        engine_events.clear()

        _relay(relays, work_item)

        assert _claude(session, work_item.id) == _recorded(lines, offsets)
        last = _records(session, work_item.id)[-1]
        assert (last.record.kind_code, last.turn) == (RecordKind.RESULT, 1)
        assert turn.ended_at is not None
        assert work_item.turn_ended_at == turn.ended_at
        assert work_item.state_code == SessionState.STOPPED
        assert (work_item.stopped_at, work_item.stopped_by_user_id) == (at, person.id)
        # Its lines move no line: a stopped item shows its stop, and the
        # turn's end alone moves it.
        assert work_item.current_line is None
        assert _moves(engine_events) == [WorkMoved(project.id, work_item.id)]
        assert _item_done(session, work_item) == (None, None, None)
        assert ProjectChanged(project.id) not in engine_events

    def test_its_turns_end_lets_its_documents_go_told_to_the_browsers(
        self,
        session: DbSession,
        container: ServiceContainer,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        project: Project,
        work_item: models.Session,
        person: User,
        engine_events: list[EngineEvent],
    ) -> None:
        """Pilot's dots go from the open screens at the turn's end, though
        the stopped Session moves no state (F35)."""
        draft = container.document_service().bear_draft(project, "# Badges\n")
        _send(relays, session, work_item)
        container.ingest_service().ingest(
            f"draft-{project.number}/project.md",
            b"# Badge colours\n",
            None,
            _row(session),
            work_item,
        )
        _stopped(work_item, person)
        _turn_of(
            fake_controller, controller_session, raw_turn("turn_tool"), "interrupted"
        )
        engine_events.clear()

        _relay(relays, work_item)

        assert draft.writing_session_id is None
        assert work_item.state_code == SessionState.STOPPED
        assert ProjectChanged(project.id) in engine_events

    def test_an_interrupted_turn_with_no_stop_is_stopped_by_no_one(
        self,
        session: DbSession,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        work_item: models.Session,
        person: User,
    ) -> None:
        work_item.stopped_by_user_id = person.id
        turn = _send(relays, session, work_item)
        _turn_of(
            fake_controller, controller_session, raw_turn("turn_text"), "interrupted"
        )

        _relay(relays, work_item)

        assert work_item.state_code == SessionState.STOPPED
        assert (work_item.stopped_at, work_item.stopped_by_user_id) == (
            turn.ended_at,
            None,
        )

    @pytest.mark.parametrize("closed", [True, False], ids=["closed", "open"])
    def test_a_run_closed_for_good_has_its_documents_read_once_its_turn_ends(
        self,
        session: DbSession,
        container: ServiceContainer,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        project: Project,
        work_item: models.Session,
        person: User,
        closed: bool,
    ) -> None:
        """DB 349: a stopped run reads nothing; closed for good, its documents
        are read at the end of its stopped turn, and no job follows."""
        container.document_service().register(project, work_item, NOTES)
        _send(relays, session, work_item)
        _stopped(work_item, person)
        if closed:
            _closed_for_good(container, project, work_item, person)
        _turn_of(
            fake_controller, controller_session, raw_turn("turn_text"), "interrupted"
        )

        _relay(relays, work_item)

        assert _read_requested(relays, work_item) is closed
        assert _jobs_after(session, work_item.id) == []

    def test_a_closed_runs_turn_the_controller_never_got_ends_and_is_read(
        self,
        session: DbSession,
        container: ServiceContainer,
        relays: RelayService,
        project: Project,
        work_item: models.Session,
        person: User,
    ) -> None:
        container.document_service().register(project, work_item, NOTES)
        session.add(
            Turn(
                session_id=work_item.id,
                seq=1,
                message=CONTINUE,
                started_at=datetime.now(UTC),
                cause_code=TurnCause.RESUME,
            )
        )
        session.flush()
        _stopped(work_item, person)
        _closed_for_good(container, project, work_item, person)

        _relay(relays, work_item)

        assert work_item.turn_ended_at is not None
        assert _read_requested(relays, work_item)

    def test_a_turn_the_controller_never_got_ends_unsent(
        self,
        session: DbSession,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        work_item: models.Session,
    ) -> None:
        # A resume's "continue", written before its send, then a Stop.
        turn = Turn(
            session_id=work_item.id,
            seq=1,
            message=CONTINUE,
            started_at=datetime.now(UTC),
            cause_code=TurnCause.RESUME,
        )
        session.add(turn)
        session.flush()
        _stopped(work_item)
        _row(session).stop_due_at = None

        _relay(relays, work_item)

        assert _sends(fake_controller, controller_session) == 0
        assert fake_controller.session(ENV, controller_session).status == "idle"
        assert turn.ended_at is not None and turn.error is None
        assert work_item.turn_ended_at == turn.ended_at
        assert _records(session, work_item.id) == []
        assert work_item.state_code == SessionState.STOPPED
        assert _row(session).stop_due_at is not None

    def test_a_controller_session_gone_ends_its_turn_and_resumes_nothing(
        self,
        session: DbSession,
        relays: RelayService,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        controller_session: str,
        work_item: models.Session,
    ) -> None:
        turn = _send(relays, session, work_item)
        _stopped(work_item)
        fake_controller.restart(ENV)
        fake_controller.set_status(ENV, "running")
        before = len(fake_controller.calls)

        _relay(relays, work_item)

        assert not any("POST" in call for call in fake_controller.calls[before:])
        [gone] = [
            stored
            for stored in _records(session, work_item.id)
            if stored.record.kind_code == RecordKind.SERVER
        ]
        assert gone.turn is None and gone.record.payload["type"] == SESSION_GONE
        assert turn.ended_at is not None
        assert work_item.controller_session == controller_session
        assert work_item.state_code == SessionState.STOPPED

    def test_a_name_another_conversation_holds_ends_its_turn_with_none_of_its_stream(
        self,
        session: DbSession,
        relays: RelayService,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        controller_session: str,
        idle: models.Session,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Its environment restarted under the stopped turn, and another
        conversation's session took the name, busy with a turn of its own: the
        stopped turn ends as its controller session's gone, and nothing of the
        other's stream is the Session's (F59.2)."""
        _send(relays, session, idle, "One")
        _turn_of(fake_controller, controller_session, raw_turn("turn_text"))
        _relay(relays, idle)
        turn = _send(relays, session, idle, "Two")
        _stopped(idle)
        fake_controller.restart(ENV)
        fake_controller.set_status(ENV, "running")
        _carrying_on(controller_client, "conversation-of-a-job")
        fake_controller.busy(ENV, controller_session)
        fake_controller.play(ENV, controller_session, raw_turn("turn_tool"))
        recorded = _claude(session, idle.id)
        relay_turn = relays._relay_turn

        def its_turn_ends(*args: Any) -> bool:
            # Were the other session's stream opened, its turn ends there: the
            # run comes back either way.
            fake_controller.finish(ENV, controller_session)
            return relay_turn(*args)

        monkeypatch.setattr(relays, "_relay_turn", its_turn_ends)

        _relay(relays, idle)

        assert _claude(session, idle.id) == recorded
        records = _records(session, idle.id)
        assert [s.turn for s in records if s.record.kind_code == RecordKind.RESULT] == [
            1
        ]
        [gone] = [s for s in records if s.record.kind_code == RecordKind.SERVER]
        assert gone.turn is None and gone.record.payload["type"] == SESSION_GONE
        assert (turn.ended_at is not None, turn.error) == (True, None)
        assert idle.state_code == SessionState.STOPPED
        held = fake_controller.session(ENV, controller_session)
        assert (held.session_id, held.status) == ("conversation-of-a-job", "busy")

    def test_a_turn_ended_with_no_result_lets_go_of_the_documents_it_was_writing(
        self,
        session: DbSession,
        container: ServiceContainer,
        relays: RelayService,
        fake_controller: ServedFakeController,
        project: Project,
        work_item: models.Session,
    ) -> None:
        documents = container.document_service()
        draft = documents.bear_draft(project, "# Badges\n")
        _send(relays, session, work_item)
        container.ingest_service().ingest(
            f"draft-{project.number}/project.md",
            b"# Badge colours\n",
            None,
            _row(session),
            work_item,
        )
        _stopped(work_item)
        fake_controller.restart(ENV)
        fake_controller.set_status(ENV, "running")

        _relay(relays, work_item)

        assert draft.writing_session_id is None
        versions = session.scalars(
            select(DocumentVersion.cause_code)
            .where(DocumentVersion.document_id == draft.id)
            .order_by(DocumentVersion.number)
        ).all()
        assert versions == [VersionCause.BORN, VersionCause.TURN]


def _closed_chat(db: DbSession, run: models.Session) -> None:
    """`run` a chat's Session, the chat closed by Finish under its turn."""
    run.kind_code = "chat"
    db.flush()
    db.add(
        Chat(
            id=run.id,
            project_id=run.project_id,
            session_kind_code="chat",
            kind_code=ChatKind.PROJECT,
            closed_at=datetime.now(UTC),
            close_cause_code=CloseCause.FINISHED,
        )
    )
    db.flush()


class TestAClosedChatsLastTurn:
    """A chat closed while its turn ran has the close's record after the
    turn's end, however it ends (F130.1; the B2 ruling; V28)."""

    def test_a_turn_whose_controller_session_is_gone_ends_before_the_close(
        self,
        session: DbSession,
        relays: RelayService,
        fake_controller: ServedFakeController,
        idle: models.Session,
    ) -> None:
        _send(relays, session, idle)
        _stopped(idle)
        _closed_chat(session, idle)
        fake_controller.restart(ENV)
        fake_controller.set_status(ENV, "running")

        _relay(relays, idle)

        assert [payload["type"] for _, payload in _servers(session, idle)] == [
            SESSION_GONE,
            CLOSED,
        ]
        assert _records(session, idle.id)[-1].record.payload == {
            "type": CLOSED,
            "cause": "finished",
        }

    def test_a_turn_its_environment_stopped_under_ends_before_the_close(
        self,
        session: DbSession,
        relays: RelayService,
        fake_controller: ServedFakeController,
        idle: models.Session,
    ) -> None:
        _send(relays, session, idle)
        _stopped(idle)
        _closed_chat(session, idle)
        fake_controller.set_status(ENV, "stopped")

        _relay(relays, idle)

        assert [payload["type"] for _, payload in _servers(session, idle)] == [
            ENVIRONMENT_STOPPED,
            CLOSED,
        ]

    def test_a_turn_ending_with_its_result_ends_before_the_close(
        self,
        session: DbSession,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        idle: models.Session,
    ) -> None:
        _send(relays, session, idle)
        _stopped(idle)
        _closed_chat(session, idle)
        _turn_of(
            fake_controller, controller_session, raw_turn("turn_text"), "interrupted"
        )

        _relay(relays, idle)

        records = _records(session, idle.id)
        assert records[-2].record.kind_code == RecordKind.RESULT
        assert records[-1].record.payload == {"type": CLOSED, "cause": "finished"}


class TestInterrupt:
    """The interrupt of a Session stopped under its turn (F67.1, F141.3)."""

    def _interrupt(self, relays: RelayService, run: models.Session) -> None:
        relays.interrupt(run.id, LoopHandle(f"interrupt:{run.id}"))

    def test_it_ends_the_turn_where_it_is(
        self,
        session: DbSession,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        work_item: models.Session,
    ) -> None:
        _send(relays, session, work_item)
        _stopped(work_item)
        session.flush()

        self._interrupt(relays, work_item)

        headless = fake_controller.session(ENV, controller_session)
        assert headless.status == "idle"
        assert headless.result is not None and headless.result["interrupted"]

    @pytest.mark.parametrize("state", [SessionState.RUNNING, SessionState.IDLE])
    def test_a_session_not_stopped_is_left_alone(
        self,
        session: DbSession,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        work_item: models.Session,
        state: SessionState,
    ) -> None:
        _send(relays, session, work_item)
        work_item.state_code = state
        session.flush()
        before = len(fake_controller.calls)

        self._interrupt(relays, work_item)

        assert fake_controller.calls[before:] == []

    def test_a_stopped_session_with_no_turn_in_flight_is_left_alone(
        self,
        session: DbSession,
        relays: RelayService,
        fake_controller: ServedFakeController,
        work_item: models.Session,
    ) -> None:
        _stopped(work_item)
        session.flush()
        before = len(fake_controller.calls)

        self._interrupt(relays, work_item)

        assert fake_controller.calls[before:] == []

    @pytest.mark.parametrize("answer", ["none", "ingress"])
    def test_a_controller_that_does_not_answer_leaves_the_turn_to_run_out(
        self,
        session: DbSession,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        work_item: models.Session,
        answer: Literal["none", "ingress"],
    ) -> None:
        _send(relays, session, work_item)
        _stopped(work_item)
        session.flush()
        fake_controller.outage(answer=answer)

        self._interrupt(relays, work_item)

        fake_controller.outage(on=False)
        assert fake_controller.session(ENV, controller_session).status == "busy"

    def test_a_controller_session_gone_has_no_turn_to_interrupt(
        self,
        session: DbSession,
        relays: RelayService,
        fake_controller: ServedFakeController,
        work_item: models.Session,
    ) -> None:
        _send(relays, session, work_item)
        _stopped(work_item)
        session.flush()
        fake_controller.restart(ENV)
        fake_controller.set_status(ENV, "running")

        self._interrupt(relays, work_item)

        assert fake_controller.calls[-1] == (
            f"GET /environments/{ENV}/sessions/{work_item.controller_session}"
        )

    def test_a_name_another_conversation_holds_gets_no_interrupt(
        self,
        session: DbSession,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_client: ControllerClient,
        controller_session: str,
        work_item: models.Session,
    ) -> None:
        """Its environment restarted under the stopped turn, and another
        session took the name: that session's turn runs on (F59.2)."""
        _send(relays, session, work_item)
        fake_controller.play(ENV, controller_session, raw_turn("turn_text")[:1])
        work_item.conversation_id = CAMP
        _stopped(work_item)
        session.flush()
        fake_controller.restart(ENV)
        fake_controller.set_status(ENV, "running")
        _carrying_on(controller_client, "conversation-of-a-job")
        fake_controller.busy(ENV, controller_session)

        self._interrupt(relays, work_item)

        held = fake_controller.session(ENV, controller_session)
        assert (held.session_id, held.status) == ("conversation-of-a-job", "busy")
        assert fake_controller.calls[-1] == (
            f"GET /environments/{ENV}/sessions/{controller_session}"
        )

    def test_another_failure_raises_for_the_loop_to_run_again(
        self,
        session: DbSession,
        relays: RelayService,
        fake_controller: ServedFakeController,
        work_item: models.Session,
    ) -> None:
        _send(relays, session, work_item)
        _stopped(work_item)
        session.flush()
        fake_controller.unreachable(ENV)

        with pytest.raises(ExternalServiceException, match="worker-unreachable"):
            self._interrupt(relays, work_item)
