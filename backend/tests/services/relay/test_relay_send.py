"""The send (design 2 §9; D004; F40.1's records). The send's tests run on the test's session."""

import json
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession
from werkzeug.wrappers import Request, Response

from app import models
from app.engine.bus import EngineEvent, ProjectChanged
from app.exceptions import InvalidOperationException, RecordNotFoundException
from app.models import Item, Project, Turn, User
from app.models.reference import (
    ProjectState,
    RecordKind,
    SessionState,
    TurnCause,
    WorkTrigger,
)
from app.services.container import ServiceContainer
from app.services.controller_client import ControllerClient
from app.services.fake_controller_records import FakeControllerProblem
from app.services.pilot_server import token_hash
from app.services.relay_send import SEND_FAILED, SESSION_GONE, STORE_REPLACED, Words
from app.services.relay_service import RelayService
from app.utils.after_commit import (
    clear_after_commit_callbacks,
    run_after_commit_callbacks,
)
from tests.services.relay.support import (
    ENV,
    MCP_URL,
    _agent_session,
    _environment_row,
    _records,
    _relay,
    _relay_service,
    _row,
    _send,
    _token,
    _turn_of,
)
from tests.support.fake_controller import ServedFakeController, client_of, raw_turn
from tests.support.supervisor import Supervise

pytestmark = pytest.mark.usefixtures("store")


class TestSend:
    def test_a_send_answered_202_writes_the_turn_and_runs_the_session(
        self,
        session: DbSession,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        idle: models.Session,
        person: User,
    ) -> None:
        before = datetime.now(UTC)

        turn = _send(relays, session, idle, "Rename the badge", author=person)

        assert fake_controller.calls[-1] == (
            f"POST /environments/{ENV}/sessions/headless/{controller_session}/messages"
        )
        assert fake_controller.session(ENV, controller_session).status == "busy"
        assert (turn.seq, turn.author_user_id, turn.message) == (
            1,
            person.id,
            "Rename the badge",
        )
        assert turn.started_at >= before
        assert (turn.ended_at, turn.error) == (None, None)
        [send] = _records(session, idle.id)
        assert (send.record.kind_code, send.turn, send.author, send.words) == (
            RecordKind.SEND,
            1,
            "ada",
            "Rename the badge",
        )
        assert idle.state_code == SessionState.RUNNING
        assert (idle.turn_started_at, idle.turn_ended_at) == (turn.started_at, None)
        assert idle.turns == 1
        assert idle.current_line == {
            "state": "thinking",
            "since": turn.started_at.isoformat(),
        }
        assert _row(session).stop_due_at is None

    def test_a_persons_send_record_shows_their_words_alone(
        self,
        session: DbSession,
        relays: RelayService,
        idle: models.Session,
        person: User,
    ) -> None:
        """What was sent may hold the server's text before the words (DB
        assertions 219, 251)."""
        words = '<quoted_block id="a/D1">Which?</quoted_block id="a/D1"> Blue.'

        turn = relays.send(
            session,
            idle.id,
            f"The chat's brief.\n\n{words}",
            TurnCause.PERSON,
            words=Words(person.id, words),
        )
        clear_after_commit_callbacks()

        assert (turn.author_user_id, turn.message, turn.words) == (
            person.id,
            f"The chat's brief.\n\n{words}",
            words,
        )
        assert turn.cause_code is TurnCause.PERSON
        [send] = _records(session, idle.id)
        assert (send.record.kind_code, send.author, send.words) == (
            RecordKind.SEND,
            "ada",
            words,
        )

    def test_a_persons_turn_keeps_the_quote_their_words_carry(
        self,
        session: DbSession,
        relays: RelayService,
        idle: models.Session,
        person: User,
        item: Item,
    ) -> None:
        words = f'<quoted_item id="{item.id}">Badge</quoted_item id="{item.id}"> Blue.'

        turn = relays.send(
            session,
            idle.id,
            words,
            TurnCause.PERSON,
            words=Words(person.id, words, quote_item_id=item.id),
        )
        clear_after_commit_callbacks()

        assert (turn.quote_item_id, turn.quote_block_id) == (item.id, None)

    def test_the_servers_own_turn_has_no_send_record(
        self, session: DbSession, relays: RelayService, idle: models.Session
    ) -> None:
        turn = _send(relays, session, idle, "continue")

        assert turn.author_user_id is None
        assert _records(session, idle.id) == []
        assert idle.state_code == SessionState.RUNNING

    @pytest.mark.parametrize(
        ("failure", "answer"),
        [
            ("unreachable", "502 worker-unreachable"),
            ("stopped", "409 conflict"),
        ],
    )
    def test_a_send_that_fails_before_the_202_writes_the_failed_turn(
        self,
        session: DbSession,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        idle: models.Session,
        person: User,
        failure: str,
        answer: str,
    ) -> None:
        match failure:
            case "unreachable":
                fake_controller.unreachable(ENV)
            case "stopped":
                fake_controller.set_status(ENV, "stopped")
        due = _row(session).stop_due_at

        turn = _send(relays, session, idle, "Rename the badge", author=person)

        assert turn.error is not None and answer in turn.error
        assert turn.error.startswith("Cannot read session ")
        assert turn.ended_at is not None
        assert [
            (stored.record.kind_code, stored.turn, stored.record.payload)
            for stored in _records(session, idle.id)
        ] == [
            (RecordKind.SEND, 1, None),
            (RecordKind.SERVER, 1, {"type": SEND_FAILED, "reason": turn.error}),
        ]
        assert idle.state_code == SessionState.IDLE
        assert (idle.turn_started_at, idle.turn_ended_at) == (
            turn.started_at,
            turn.ended_at,
        )
        assert idle.turns == 1
        assert _row(session).stop_due_at == due

    @pytest.mark.parametrize(
        ("kind", "moved"), [("conversation", True), ("chat", False), ("work", False)]
    )
    def test_a_conversations_failed_send_moves_its_title_on_the_timeline(
        self,
        session: DbSession,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        project: Project,
        idle: models.Session,
        person: User,
        engine_events: list[EngineEvent],
        kind: str,
        moved: bool,
    ) -> None:
        """A conversation's title reads every Turn's words, a failed send's
        among them (DB 641): the open timelines read it again."""
        idle.kind_code = kind
        session.flush()
        fake_controller.unreachable(ENV)

        turn = relays.send(
            session,
            idle.id,
            "Book the hall",
            TurnCause.PERSON,
            words=Words(person.id, "Book the hall"),
        )
        run_after_commit_callbacks()

        assert turn.error is not None
        assert (ProjectChanged(project.id) in engine_events) is moved

    def test_a_send_while_the_controller_has_a_turn_is_refused_and_writes_nothing(
        self,
        session: DbSession,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        idle: models.Session,
        person: User,
    ) -> None:
        fake_controller.busy(ENV, controller_session)

        with pytest.raises(InvalidOperationException, match="a turn is in flight"):
            relays.send(
                session,
                idle.id,
                "Rename the badge",
                TurnCause.PERSON,
                words=Words(person.id, "Rename the badge"),
            )

        assert (
            session.scalars(select(Turn).where(Turn.session_id == idle.id)).all() == []
        )
        assert _records(session, idle.id) == []
        assert idle.state_code == SessionState.IDLE

    def test_a_send_refused_as_busy_with_no_turn_in_flight_starts_no_relay(
        self,
        session: DbSession,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        idle: models.Session,
        person: User,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        # Refinement D2: the record has no Turn in flight, so no relay is
        # missing; `test_a_send_refused_as_busy_starts_the_missing_relay` has
        # the case with one.
        asked: list[str] = []
        monkeypatch.setattr(
            relays._supervisor,
            "start_loop",
            lambda job, run, key=None, **_: asked.append(f"{job}:{key}") or True,
        )
        fake_controller.busy(ENV, controller_session)

        with pytest.raises(InvalidOperationException, match="a turn is in flight"):
            relays.send(
                session,
                idle.id,
                "Rename the badge",
                TurnCause.PERSON,
                words=Words(person.id, "Rename the badge"),
            )

        assert asked == []
        assert _records(session, idle.id) == []

    def test_a_send_to_a_controller_session_that_is_gone_re_creates_it_and_sends_nothing(
        self,
        session: DbSession,
        relays: RelayService,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        controller_session: str,
        idle: models.Session,
        person: User,
    ) -> None:
        """The Turn waits in flight for the relay, which sends it once the new
        session's token's hash commits (V17)."""
        idle.conversation_id = "conversation-1"
        idle.agent, idle.model = "worker", "claude-example-1"
        # The reaper took the idle session (§9.6).
        controller_client.end_session(ENV, controller_session)
        before = len(fake_controller.calls)

        turn = _send(relays, session, idle, "Rename the badge", author=person)

        [created] = fake_controller.sessions(ENV)
        # The controller gives the freed name back (F59.2).
        assert created.name == controller_session
        assert created.session_id == "conversation-1"
        assert created.status == "idle"
        assert fake_controller.calls[before:] == [
            f"GET /environments/{ENV}/sessions/{controller_session}",
            f"POST /environments/{ENV}/sessions/headless",
        ]
        assert idle.controller_session == created.name
        assert (turn.seq, turn.error, turn.ended_at) == (1, None, None)
        [gone, sent] = _records(session, idle.id)
        assert (gone.record.kind_code, gone.turn) == (RecordKind.SERVER, None)
        assert gone.record.payload["type"] == SESSION_GONE
        assert "404 not-found" in gone.record.payload["reason"]
        assert (sent.record.kind_code, sent.turn) == (RecordKind.SEND, 1)
        assert idle.state_code == SessionState.RUNNING

    def test_a_resume_creates_with_the_sessions_options(
        self,
        session: DbSession,
        creating: tuple[RelayService, "_Creating"],
        project: Project,
    ) -> None:
        relays, fake = creating
        run = _agent_session(session, project, "claude-gone")
        run.conversation_id = "conversation-1"
        run.agent, run.model, run.reasoning_effort = "worker", "model-1", "high"

        turn = _send(relays, session, run, "Rename the badge")

        assert turn.error is None
        assert fake.create_bodies == [
            {
                "cwd": "/work/Example",
                "resume": "conversation-1",
                "agent": "worker",
                "model": "model-1",
                "reasoningEffort": "high",
            }
        ]

    def test_a_resume_hands_the_new_session_pilots_server_with_a_token_of_its_own(
        self,
        session: DbSession,
        container: ServiceContainer,
        supervise: Supervise,
        creating: tuple[RelayService, "_Creating"],
        project: Project,
    ) -> None:
        _, fake = creating
        relays = _relay_service(container, supervise, mcp_url=MCP_URL)[0]
        run = _agent_session(session, project, "claude-gone")
        run.conversation_id = "conversation-1"
        before = run.token_hash

        turn = _send(relays, session, run, "Rename the badge")

        assert turn.error is None
        (body,) = fake.create_bodies
        assert body["resume"] == "conversation-1"
        (entry,) = body["mcpConfig"]
        assert json.loads(entry)["mcpServers"]["pilot"]["url"] == MCP_URL
        assert "strictMcpConfig" not in body
        assert run.token_hash == token_hash(_token(body)) != before
        [gone] = [
            stored.record.payload
            for stored in _records(session, run.id)
            if stored.record.kind_code == RecordKind.SERVER
        ]
        assert _token(body) not in json.dumps(gone)

    @pytest.mark.parametrize(
        ("kind", "endpoint"),
        [("work", MCP_URL), ("chat", f"{MCP_URL}/store"), ("job", f"{MCP_URL}/store")],
    )
    def test_a_re_create_hands_the_server_of_the_sessions_kinds_surface(
        self,
        session: DbSession,
        container: ServiceContainer,
        supervise: Supervise,
        creating: tuple[RelayService, "_Creating"],
        project: Project,
        kind: str,
        endpoint: str,
    ) -> None:
        _, fake = creating
        relays = _relay_service(container, supervise, mcp_url=MCP_URL)[0]
        run = _agent_session(session, project, "claude-gone")
        run.kind_code = kind
        session.flush()
        if kind == "job":
            container.record_service().place_work(
                project, run, "Placing the next steps", trigger=WorkTrigger.ITEM_DONE
            )

        _send(relays, session, run, "Rename the badge")

        (body,) = fake.create_bodies
        (entry,) = body["mcpConfig"]
        assert json.loads(entry)["mcpServers"]["pilot"]["url"] == endpoint
        assert body["env"][-1] == f"PILOT_MCP_URL={endpoint}"

    def test_a_chats_re_create_keeps_its_box_and_its_project(
        self,
        session: DbSession,
        container: ServiceContainer,
        supervise: Supervise,
        creating: tuple[RelayService, "_Creating"],
        project: Project,
    ) -> None:
        """The re-create is scoped as the chat's first create (V27)."""
        _, fake = creating
        relays = _relay_service(container, supervise, mcp_url=MCP_URL)[0]
        project.state_code, project.slug = ProjectState.OPEN, "soup-club"
        run = _agent_session(session, project, "claude-gone")
        run.kind_code, run.cwd = "chat", "/work/PilotProjects"
        session.flush()
        fake.put_file(ENV, "/work/PilotProjects/CLAUDE.md", b"# Pilot\n")
        fake.put_file(ENV, "/work/Projects/soup-club/plan.json", b"{}")

        turn = _send(relays, session, run, "Rename the badge")

        assert turn.error is None
        (body,) = fake.create_bodies
        assert body["cwd"] == "/work/PilotProjects"
        assert (body["sandboxReadOnlyCwd"], body["sandboxWritableDirs"]) == (
            True,
            ["/work/Projects/soup-club"],
        )
        project_entry, session_entry, token_entry, url_entry = body["env"]
        assert project_entry == "PILOT_PROJECT=/work/Projects/soup-club"
        assert session_entry == f"PILOT_SESSION={run.id}"
        assert token_entry.startswith("PILOT_TOKEN=")
        assert url_entry == f"PILOT_MCP_URL={MCP_URL}/store"
        (created,) = fake.sessions(ENV)
        assert created.box is not None

    @pytest.mark.parametrize(
        ("trigger", "five_minutes"),
        [
            (WorkTrigger.SETUP, True),
            (WorkTrigger.WORKER_TURN_ENDED, True),
            (WorkTrigger.ITEM_DONE, True),
            (WorkTrigger.WAIT_FIRED, False),
        ],
    )
    def test_a_jobs_re_create_keeps_its_prompt_cache(
        self,
        session: DbSession,
        container: ServiceContainer,
        creating: tuple[RelayService, "_Creating"],
        project: Project,
        trigger: WorkTrigger,
        five_minutes: bool,
    ) -> None:
        """A job of a trigger but a wait's is re-created on the 5-minute
        prompt cache, as it was first created (P-191)."""
        relays, fake = creating
        project.state_code, project.slug = ProjectState.OPEN, "soup-club"
        run = _agent_session(session, project, "claude-gone")
        run.kind_code, run.cwd = "job", "/work/PilotProjects"
        session.flush()
        container.record_service().place_work(
            project, run, "Placing the next steps", trigger=trigger
        )
        fake.put_file(ENV, "/work/PilotProjects/CLAUDE.md", b"# Pilot\n")
        fake.put_file(ENV, "/work/Projects/soup-club/plan.json", b"{}")

        turn = _send(relays, session, run, "continue")

        assert turn.error is None
        (body,) = fake.create_bodies
        assert body["env"][:2] == [
            "PILOT_PROJECT=/work/Projects/soup-club",
            f"PILOT_SESSION={run.id}",
        ]
        assert ("CLAUDE_CODE_PROMPT_CACHE_TTL=5m" in body["env"]) is five_minutes

    def test_a_finished_projects_chat_re_created_still_reads_only(
        self,
        session: DbSession,
        container: ServiceContainer,
        supervise: Supervise,
        creating: tuple[RelayService, "_Creating"],
        project: Project,
    ) -> None:
        """No folder to write and no surface, mid-conversation as at its first
        create (F5.5; the B1 ruling; V27)."""
        _, fake = creating
        relays = _relay_service(container, supervise, mcp_url=MCP_URL)[0]
        project.state_code, project.slug = ProjectState.FINISHED, "soup-club"
        run = _agent_session(session, project, "claude-gone")
        run.kind_code, run.cwd = "chat", "/work/PilotProjects"
        session.flush()
        fake.put_file(ENV, "/work/PilotProjects/CLAUDE.md", b"# Pilot\n")

        turn = _send(relays, session, run, "What was settled?")

        assert turn.error is None
        (body,) = fake.create_bodies
        assert (body["cwd"], body["sandboxReadOnlyCwd"]) == (
            "/work/PilotProjects",
            True,
        )
        assert "sandboxWritableDirs" not in body
        assert "mcpConfig" not in body
        assert body["env"] == [
            "PILOT_PROJECT=/work/Projects/soup-club",
            f"PILOT_SESSION={run.id}",
        ]
        assert run.token_hash not in (None, "")

    def test_a_resume_the_controller_refuses_fails_the_turn_and_writes_nothing_else(
        self,
        session: DbSession,
        creating: tuple[RelayService, "_Creating"],
        project: Project,
    ) -> None:
        relays, fake = creating
        run = _agent_session(session, project, "claude-gone")
        fake.refuse_creates = True

        turn = _send(relays, session, run, "Rename the badge")

        assert turn.error is not None and "502 worker-unreachable" in turn.error
        assert turn.error.startswith("Cannot create a headless session in environment")
        assert [
            stored.record.payload["type"] for stored in _records(session, run.id)
        ] == [SEND_FAILED]
        assert run.controller_session == "claude-gone"
        assert fake.sessions(ENV) == []

    def test_turns_are_numbered_in_their_session(
        self,
        session: DbSession,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        idle: models.Session,
    ) -> None:
        first = _send(relays, session, idle, "One")
        fake_controller.unreachable(ENV)
        second = _send(relays, session, idle, "Two")
        fake_controller.unreachable(ENV, on=False)

        assert (first.seq, second.seq) == (1, 2)
        assert second.error is not None
        assert idle.turns == 2
        assert idle.state_code == SessionState.RUNNING

        # The relay still finds the first, which the failed one follows.
        _turn_of(fake_controller, controller_session, raw_turn("turn_text"))
        _relay(relays, idle)

        assert first.ended_at is not None
        assert _records(session, idle.id)[-1].turn == 1

    def test_a_session_moved_by_the_stores_create_resumes_its_conversation_there(
        self,
        session: DbSession,
        relays: RelayService,
        fake_controller: ServedFakeController,
        project: Project,
        person: User,
    ) -> None:
        """Its controller session cleared at the switch, which moved it to
        the new store (DB 647): its conversation re-created there, and the
        Turn left in flight to the relay."""
        _environment_row(session)
        fake_controller.add_environment(ENV, status="running")
        project.state_code, project.slug = ProjectState.OPEN, "soup-club"
        run = _agent_session(session, project, None, SessionState.STOPPED)
        run.kind_code, run.cwd = "chat", "/work/PilotProjects"
        run.conversation_id = "conversation-1"
        session.flush()
        fake_controller.put_file(ENV, "/work/PilotProjects/CLAUDE.md", b"# Pilot\n")
        fake_controller.put_file(ENV, "/work/Projects/soup-club/plan.json", b"{}")
        before = len(fake_controller.calls)

        turn = _send(relays, session, run, "Rename the badge", author=person)

        [created] = fake_controller.sessions(ENV)
        assert created.session_id == "conversation-1"
        assert fake_controller.calls[before:] == [
            f"POST /environments/{ENV}/sessions/headless"
        ]
        assert run.controller_session == created.name
        assert (turn.seq, turn.error, turn.ended_at) == (1, None, None)
        [gone, sent] = _records(session, run.id)
        assert (gone.record.kind_code, gone.turn) == (RecordKind.SERVER, None)
        assert gone.record.payload == {"type": SESSION_GONE, "reason": STORE_REPLACED}
        assert (sent.record.kind_code, sent.turn) == (RecordKind.SEND, 1)

    def test_a_session_with_no_controller_session_nor_conversation_is_refused(
        self,
        session: DbSession,
        relays: RelayService,
        fake_controller: ServedFakeController,
        project: Project,
    ) -> None:
        _environment_row(session)
        run = _agent_session(session, project, None, SessionState.STARTING)

        with pytest.raises(InvalidOperationException):
            relays.send(session, run.id, "Rename the badge", TurnCause.BRIEF)

        assert (
            session.scalars(select(Turn).where(Turn.session_id == run.id)).all() == []
        )
        assert fake_controller.calls == []

    def test_an_unknown_session_is_refused(
        self, session: DbSession, relays: RelayService
    ) -> None:
        with pytest.raises(RecordNotFoundException):
            relays.send(session, uuid.uuid4(), "Rename the badge", TurnCause.BRIEF)


class _Creating(ServedFakeController):
    """The fake, keeping each headless create's body, and refusing every create
    with `502 worker-unreachable` while `refuse_creates` is set."""

    def __init__(self, keepalive_seconds: float) -> None:
        super().__init__(keepalive_seconds)
        self.create_bodies: list[dict[str, Any]] = []
        self.refuse_creates = False

    def _create_session(self, request: Request, env_id: str) -> Response:
        if self.refuse_creates:
            raise FakeControllerProblem(
                502, "worker-unreachable", f"the worker of {env_id} does not answer"
            )
        self.create_bodies.append(request.get_json(silent=True) or {})
        return super()._create_session(request, env_id)


@pytest.fixture
def creating(
    session: DbSession, container: ServiceContainer, supervise: Supervise
) -> Iterator[tuple[RelayService, _Creating]]:
    """The relays on `_Creating`, with the environment running and its row."""
    fake = _Creating(keepalive_seconds=0.2)
    client_of(container, fake)
    fake.add_environment(ENV, status="running")
    _environment_row(session)
    try:
        yield _relay_service(container, supervise)[0], fake
    finally:
        fake.close()
