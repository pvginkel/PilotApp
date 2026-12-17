"""The send and the relay (design 2 §9, §9.6; D004; F40.1's records, F40.4's
relay; V03, V06, V13, V15).

The send's tests and the relay's run on the test's session: the relay's run is
called as its loop calls it, once the fake holds the turn. The loop's tests run
it on a database of its own, from the send's commit, as the supervisor does."""

import json
import threading
import time
import uuid
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from queue import Empty
from typing import Any, Literal

import pytest
from dependency_injector import providers
from flask import Flask
from sqlalchemy import select
from sqlalchemy import text as sql
from sqlalchemy.orm import Session as DbSession
from werkzeug.wrappers import Request, Response

from app import extensions, models
from app.app_config import HaltSetting
from app.core_exceptions import ExternalServiceException
from app.database import scoped_session
from app.engine.bus import EngineEvent, ProjectChanged, TreeHashMoved, WorkMoved
from app.engine.documents import DocumentService
from app.engine.paths import TIMELINE, tree_path
from app.engine.record_close import MARKED, TURN_ENDED
from app.exceptions import InvalidOperationException, RecordNotFoundException
from app.models import (
    Block,
    Chat,
    ClaimAssignment,
    ClarificationRun,
    Document,
    DocumentVersion,
    Environment,
    Item,
    Launch,
    Project,
    ProjectTransition,
    TokenCount,
    Turn,
    UsageReading,
    User,
    WindowShare,
    Work,
)
from app.models.reference import (
    ChatKind,
    CloseCause,
    DocumentRole,
    ProjectState,
    RecordKind,
    SessionState,
    TransitionKind,
    TurnCause,
    UsageWindow,
    UserKind,
    VersionCause,
    WorkTrigger,
)
from app.schemas.timeline_work import StopCause
from app.services.brief_service import RESTARTED, create_refused, is_restarted
from app.services.chat_close_service import CLOSED, ChatCloseService
from app.services.container import ServiceContainer
from app.services.controller_client import ControllerClient
from app.services.controller_shapes import (
    ControllerProblem,
    EnvironmentStatus,
    HeadlessCreateRequest,
)
from app.services.environment_service import EnvironmentService
from app.services.fake_controller_records import FakeControllerProblem
from app.services.fake_controller_state import FinishOutcome
from app.services.halt_file_service import HaltFileService
from app.services.job_service import NEXT_TITLE
from app.services.pilot_server import PilotServer, token_hash
from app.services.pilot_store_brain import Brain
from app.services.pilot_work_service import Worker
from app.services.project_chat_use import ProjectChatUse
from app.services.project_uses import project_folder
from app.services.relay_send import (
    SEND_FAILED,
    SESSION_GONE,
    STARTING,
    STORE_REPLACED,
    Words,
)
from app.services.relay_service import (
    CONTINUE,
    ENVIRONMENT_STOPPED,
    PARTIALS_FORWARDED_TOTAL,
    RELAYS_RUNNING,
    RESTARTING,
    RelayService,
    _opening,
)
from app.services.session_record_service import (
    RECORDS_WRITTEN_TOTAL,
    StoredRecord,
    read_records,
)
from app.services.session_start_held import START_JOB
from app.services.session_start_service import SessionStartService
from app.services.session_start_stops import PASS_STOPPED_KEY
from app.services.session_use import SessionUses
from app.services.sse_connection_manager import SSEConnection
from app.services.start_gate import WorkSlots
from app.services.supervisor import LoopHandle, LoopRun
from app.services.token_counts import CACHE_READ, CACHE_WRITE, INPUT, OUTPUT
from app.services.turn_end_read_service import READ_JOB, TurnEndReadService
from app.services.usage_halts import UsageHalts
from app.utils import after_commit as after_commit_module
from app.utils.after_commit import (
    clear_after_commit_callbacks,
    run_after_commit_callbacks,
)
from app.utils.lifecycle_coordinator import LifecycleCoordinator
from tests.support import publications
from tests.support.debriefs import give_debrief
from tests.support.environments import store_environment
from tests.support.fake_controller import ServedFakeController, client_of, raw_turn
from tests.support.locks import in_thread, lock_waits
from tests.support.starts import configured_starts
from tests.support.statements import row_locks, sent
from tests.support.supervisor import (
    WAIT_SECONDS,
    LogWaiter,
    Supervise,
    listening,
    loops_asked,
    metric_value,
    reconciled,
    wait_until,
)
from tests.support.uses import PROBE_KIND

pytestmark = pytest.mark.usefixtures("store")

ENV = "env-a"
NOTES = "/work/Example/notes.md"
MCP_URL = "https://pilot-mcp.example.com/mcp"
SUBJECT = "subject-ada"
STOP_AFTER = timedelta(minutes=30)
SUPERVISOR_LOGGER = "app.services.supervisor"
TOKEN = "the-runs-token"


@pytest.fixture(autouse=True)
def _no_callbacks() -> Iterator[None]:
    clear_after_commit_callbacks()
    yield
    clear_after_commit_callbacks()


def _relay_service(
    container: ServiceContainer,
    supervise: Supervise,
    mcp_url: str | None = None,
    create_refusals_max: int | None = None,
) -> tuple[RelayService, LifecycleCoordinator]:
    """The relays on a supervisor of their own; their re-creates hand Pilot's
    MCP server at `mcp_url`, none when it is None, and an unattended draft's
    chat is sent `create_refusals_max` of Create's refusals, the setting's
    where it is None. The container's start is the one the job after a
    worker's turn starts through, and its turn-end reads the ones a work
    item's run asks for; their loops never run."""
    supervisor, coordinator = supervise(container)
    if create_refusals_max is not None:
        chats = ProjectChatUse(container, create_refusals_max)
        container.session_uses.override(
            providers.Object(
                SessionUses(
                    chats if use.kind == chats.kind else use
                    for use in container.session_uses()
                )
            )
        )
    container.session_start_service.override(
        providers.Object(configured_starts(container, supervise))
    )
    environments = EnvironmentService(
        container=container,
        stop_after_seconds=STOP_AFTER.total_seconds(),
    )
    container.turn_end_read_service.override(
        providers.Object(
            TurnEndReadService(
                container=container,
                supervisor=supervisor,
                session_streams=container.session_stream_service(),
            )
        )
    )
    relays = RelayService(
        container=container,
        supervisor=supervisor,
        session_streams=container.session_stream_service(),
        environment_service=environments,
        work_slots=WorkSlots(work_max=3, project_max=3),
        pilot_server=PilotServer(mcp_url),
        chat_closes=ChatCloseService(
            container=container,
            supervisor=supervisor,
            session_streams=container.session_stream_service(),
            close_after_seconds=3300,
        ),
    )
    return relays, coordinator


@pytest.fixture
def relays(
    container: ServiceContainer,
    controller_client: ControllerClient,
    supervise: Supervise,
) -> RelayService:
    """The relays on the test's session; no loop of theirs ever runs."""
    return _relay_service(container, supervise)[0]


def _headless(fake: ServedFakeController, client: ControllerClient) -> str:
    """A running environment with one idle headless session; its name."""
    fake.add_environment(ENV, status="running")
    return client.create_headless_session(ENV, HeadlessCreateRequest()).name


def _carrying_on(client: ControllerClient, conversation: str) -> str:
    """A headless session created to carry `conversation` on, in the running
    environment; its name."""
    return client.create_headless_session(
        ENV, HeadlessCreateRequest(resume=conversation)
    ).name


@pytest.fixture
def controller_session(
    fake_controller: ServedFakeController, controller_client: ControllerClient
) -> str:
    return _headless(fake_controller, controller_client)


def _environment_row(
    db: DbSession, *, pod: datetime | None = None, due: datetime | None = None
) -> Environment:
    """The environment's row, as Pilot's own start left it, its claim on the pod
    that started at `pod`."""
    row = Environment(
        id=ENV,
        name="Env-A",
        exempt=False,
        last_state="running",
        server_started_at=datetime.now(UTC) - timedelta(hours=1),
        started_pod_at=pod,
        stop_due_at=due,
    )
    db.add(row)
    db.flush()
    return row


def _agent_session(
    db: DbSession,
    project: Project,
    controller_session: str | None,
    state: SessionState = SessionState.IDLE,
) -> models.Session:
    run = models.Session(
        project_id=project.id,
        environment_id=ENV,
        kind_code="work",
        cwd="/work/Example",
        controller_session=controller_session,
        token_hash=uuid.uuid4().hex,
        state_code=state,
    )
    db.add(run)
    db.flush()
    return run


@pytest.fixture
def idle(
    session: DbSession, project: Project, controller_session: str
) -> models.Session:
    """An idle Session on the fake's headless session, in an environment Pilot
    started, whose shutdown is armed."""
    _environment_row(session, due=datetime.now(UTC) + STOP_AFTER)
    return _agent_session(session, project, controller_session)


def _records(db: DbSession, run_id: uuid.UUID) -> list[StoredRecord]:
    return read_records(db, run_id, limit=1000)


def _is_partial(line: str) -> bool:
    try:
        return json.loads(line).get("type") == "stream_event"
    except ValueError:
        return False


def _recorded(lines: list[str], offsets: list[int]) -> list[tuple[int, Any]]:
    """The lines a relay records, each with its offset, as their records hold
    them."""
    return [
        (offset, json.loads(line))
        for offset, line in zip(offsets, lines, strict=True)
        if not _is_partial(line)
    ]


def _claude(db: DbSession, run_id: uuid.UUID) -> list[tuple[int | None, Any]]:
    return [
        (stored.record.raw_offset, stored.record.payload)
        for stored in _records(db, run_id)
        if stored.record.kind_code == RecordKind.CLAUDE
    ]


def _token(body: dict[str, Any]) -> str:
    """The token a headless create's body carries as `PILOT_TOKEN`, the
    server's endpoint as `PILOT_MCP_URL` beside it."""
    token_entry, url_entry = body["env"]
    name, _, token = token_entry.partition("=")
    assert name == "PILOT_TOKEN"
    assert url_entry.partition("=")[0] == "PILOT_MCP_URL"
    return token


class _NoTimer:
    """A hub's timer that never runs."""

    def cancel(self) -> None:
        pass


def _relay(relays: RelayService, run: models.Session) -> None:
    """The relay's run, as its loop calls it."""
    relays.relay(run.id, LoopHandle(f"relay:{run.id}"))


def _send(
    relays: RelayService,
    db: DbSession,
    run: models.Session,
    message: str = "Rename the badge",
    author: User | None = None,
) -> Turn:
    turn = relays.send(
        db,
        run.id,
        message,
        TurnCause.BRIEF if author is None else TurnCause.PERSON,
        words=None if author is None else Words(author.id, message),
    )
    clear_after_commit_callbacks()
    return turn


def _turn_of(
    fake: ServedFakeController,
    name: str,
    lines: list[str],
    outcome: FinishOutcome = "success",
    result: str = "Done.",
) -> list[int]:
    """The fake's turn: `claude` prints `lines`, then it ends as `outcome` says."""
    offsets = fake.play(ENV, name, lines)
    fake.finish(ENV, name, outcome, result)
    return offsets


@pytest.fixture
def connect(container: ServiceContainer) -> Iterator[Any]:
    """Opens a test connection and subscribes a view of the Session on it."""
    manager = container.sse_connection_manager()
    opened: list[SSEConnection] = []

    def open_view(run: models.Session, request_id: str = "req-1") -> SSEConnection:
        connection = manager.on_connect(request_id, SUBJECT)
        opened.append(connection)
        container.session_stream_service().subscribe(
            run.id, request_id, "chat", SUBJECT
        )
        return connection

    yield open_view
    for connection in opened:
        manager.on_disconnect(connection)


def _frames(connection: SSEConnection) -> list[dict[str, Any]]:
    """The `session` events queued on the connection, in order."""
    queued = []
    while True:
        try:
            frame = connection.next_frame(timeout=0)
        except Empty:
            return queued
        assert frame is not None
        queued.append(json.loads(frame.removeprefix("data: "))["payload"])


def _row(db: DbSession) -> Environment:
    return db.scalars(
        select(Environment)
        .where(Environment.id == ENV)
        .execution_options(populate_existing=True)
    ).one()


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
        controller_client.send_message(ENV, controller_session, brief.message)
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
        controller_client.end_session(ENV, controller_session)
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
            client.end_session(ENV, name)
            # The fresh start: its phase, its create given the freed name, and
            # the Resume's Turn sent.
            container.session_record_service().append(
                run.id,
                RecordKind.SERVER,
                payload={"type": STARTING, "text": "Creating the session…"},
            )
            created = client.create_headless_session(ENV, HeadlessCreateRequest())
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
        controller_client.send_message(ENV, controller_session, brief.message)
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
        controller_client.send_message(ENV, controller_session, brief.message)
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


class TestRelay:
    def test_each_line_but_a_stream_event_is_a_claude_record(
        self,
        session: DbSession,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        idle: models.Session,
        person: User,
    ) -> None:
        lines = raw_turn("turn_subagent")
        _send(relays, session, idle, author=person)
        offsets = _turn_of(fake_controller, controller_session, lines)
        claude_before = metric_value(RECORDS_WRITTEN_TOTAL, kind="claude")

        _relay(relays, idle)

        recorded = _records(session, idle.id)
        assert _claude(session, idle.id) == _recorded(lines, offsets)
        assert all(
            stored.record.controller_session == controller_session and stored.turn == 1
            for stored in recorded[1:]
        )
        assert [stored.record.seq for stored in recorded] == list(
            range(1, len(recorded) + 1)
        )
        assert [stored.record.kind_code for stored in recorded] == (
            [RecordKind.SEND]
            + [RecordKind.CLAUDE] * len(_recorded(lines, offsets))
            + [RecordKind.RESULT]
        )
        assert metric_value(RECORDS_WRITTEN_TOTAL, kind="claude") == (
            claude_before + len(_recorded(lines, offsets))
        )
        assert metric_value(RELAYS_RUNNING) == 0

    def test_a_blank_or_non_json_line_is_a_record_of_its_text(
        self,
        session: DbSession,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        idle: models.Session,
    ) -> None:
        _send(relays, session, idle)
        offsets = _turn_of(
            fake_controller,
            controller_session,
            ["", "Error: not a JSON line {", "42", '"a string"'],
        )

        _relay(relays, idle)

        assert _claude(session, idle.id) == [
            (offsets[0], ""),
            (offsets[1], "Error: not a JSON line {"),
            (offsets[2], "42"),
            (offsets[3], '"a string"'),
        ]

    def test_a_line_jsonb_refuses_is_a_record_of_its_text(
        self,
        session: DbSession,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        idle: models.Session,
    ) -> None:
        nul = '{"type": "user", "content": [{"text": "a\\u0000b"}]}'
        nul_key = '{"type": "user", "a\\u0000b": 1}'
        lone = '{"type": "assistant", "text": "cut \\ud83d"}'
        paired = '{"type": "assistant", "text": "whole \\ud83d\\ude00"}'
        _send(relays, session, idle)
        offsets = _turn_of(
            fake_controller, controller_session, [nul, nul_key, lone, paired]
        )

        _relay(relays, idle)

        assert _claude(session, idle.id) == [
            (offsets[0], nul),
            (offsets[1], nul_key),
            (offsets[2], lone),
            (offsets[3], {"type": "assistant", "text": "whole \U0001f600"}),
        ]

    def test_the_main_threads_block_starts_and_text_deltas_reach_a_view(
        self,
        session: DbSession,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        idle: models.Session,
        person: User,
        connect: Any,
    ) -> None:
        lines = raw_turn("turn_subagent")
        connection = connect(idle)
        _send(relays, session, idle, author=person)
        _turn_of(fake_controller, controller_session, lines)
        forwarded_before = metric_value(PARTIALS_FORWARDED_TOTAL)

        _relay(relays, idle)

        frames = _frames(connection)
        partials = [frame["data"] for frame in frames if frame["frame"] == "partial"]
        forwarded = [json.loads(line) for line in (lines[3], lines[18], lines[19])]
        assert partials == forwarded
        assert [p["event"]["type"] for p in partials] == [
            "content_block_start",
            "content_block_start",
            "content_block_delta",
        ]
        assert metric_value(PARTIALS_FORWARDED_TOTAL) == forwarded_before + 3
        seqs = [frame["data"]["seq"] for frame in frames if frame["frame"] == "record"]
        assert seqs == [stored.record.seq for stored in _records(session, idle.id)]
        assert frames[-1]["frame"] == "record"
        assert frames[-1]["data"]["kind"] == "result"
        # Each partial follows the records before its line.
        first = frames.index(
            {"session": str(idle.id), "frame": "partial", "data": partials[0]}
        )
        assert [frame["data"]["seq"] for frame in frames[:first]] == [1, 2, 3]

    def test_a_turns_text_deltas_reach_a_view_joined_ahead_of_the_record_after_them(
        self,
        session: DbSession,
        container: ServiceContainer,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        idle: models.Session,
        person: User,
        connect: Any,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        def delta(text: str) -> dict[str, Any]:
            return {
                "type": "stream_event",
                "parent_tool_use_id": None,
                "event": {
                    "type": "content_block_delta",
                    "index": 0,
                    "delta": {"type": "text_delta", "text": text},
                },
            }

        start = {
            "type": "stream_event",
            "parent_tool_use_id": None,
            "event": {
                "type": "content_block_start",
                "index": 0,
                "content_block": {"type": "text", "text": ""},
            },
        }
        written = {"type": "assistant", "text": "The dome is lighter."}
        lines = [start, delta("The dome "), delta("is "), delta("lighter."), written]
        # The window of the first delta stays open: the clock stands still,
        # and its timer never runs.
        streams = container.session_stream_service()
        monkeypatch.setattr(streams, "_clock", lambda: 0.0)
        monkeypatch.setattr(streams, "_start_timer", lambda seconds, run: _NoTimer())
        connection = connect(idle)
        _send(relays, session, idle, author=person)
        _turn_of(
            fake_controller, controller_session, [json.dumps(line) for line in lines]
        )

        _relay(relays, idle)

        frames = _frames(connection)
        first = frames.index(
            {"session": str(idle.id), "frame": "partial", "data": start}
        )
        assert [
            (frame["frame"], frame["data"].get("payload", frame["data"]))
            for frame in frames[first : first + 4]
        ] == [
            ("partial", start),
            ("partial", delta("The dome ")),
            ("partial", delta("is lighter.")),
            ("record", written),
        ]
        assert frames[-1]["data"]["kind"] == "result"

    @pytest.mark.parametrize(
        ("outcome", "result", "state", "error"),
        [
            ("success", "Done.", SessionState.IDLE, None),
            ("error", "The tests failed.", SessionState.IDLE, "The tests failed."),
            ("error", "", SessionState.IDLE, "The turn ended in an error"),
            ("interrupted", "", SessionState.STOPPED, None),
            (
                "spawn-failure",
                "claude would not start",
                SessionState.IDLE,
                "claude would not start",
            ),
            ("ended", "", SessionState.IDLE, "The turn ended in an error"),
        ],
    )
    def test_the_result_frame_ends_the_turn(
        self,
        session: DbSession,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        idle: models.Session,
        outcome: FinishOutcome,
        result: str,
        state: SessionState,
        error: str | None,
    ) -> None:
        lines = raw_turn("turn_text")
        turn = _send(relays, session, idle)
        offsets = _turn_of(fake_controller, controller_session, lines, outcome, result)
        before = datetime.now(UTC)

        _relay(relays, idle)

        last = _records(session, idle.id)[-1]
        assert last.record.kind_code == RecordKind.RESULT
        assert last.turn == 1
        assert last.record.payload == {
            "turn": 1,
            "result": result,
            "isError": outcome in ("error", "spawn-failure", "ended"),
            "interrupted": outcome == "interrupted",
        }
        # The frame has no offset: it takes the stream's last raw frame's.
        assert last.record.raw_offset == offsets[-1]
        assert last.record.controller_session == controller_session
        assert turn.ended_at is not None and turn.ended_at >= before
        assert turn.error == error
        assert idle.state_code == state
        assert idle.turn_ended_at == turn.ended_at
        assert idle.turns == 1
        assert idle.current_line is None

    def test_a_send_committed_before_the_turns_end_keeps_the_session_running(
        self,
        session: DbSession,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        idle: models.Session,
        person: User,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        lines = raw_turn("turn_text")
        first = _send(relays, session, idle, "One", author=person)
        first_offsets = _turn_of(fake_controller, controller_session, lines)
        sent: list[Turn] = []
        end_turn = relays._end_turn

        def send_first(*args: Any) -> None:
            # The controller's session is idle once its result is out: the
            # next send's `202` and commit come before the relay ends the turn.
            sent.append(_send(relays, session, idle, "Two", author=person))
            end_turn(*args)

        monkeypatch.setattr(relays, "_end_turn", send_first)
        _relay(relays, idle)
        monkeypatch.undo()

        [second] = sent
        assert first.ended_at is not None
        first_ended_at = first.ended_at
        assert second.error is None and second.ended_at is None
        assert idle.state_code == SessionState.RUNNING
        assert idle.current_line == {
            "state": "thinking",
            "since": second.started_at.isoformat(),
        }
        assert (idle.turns, idle.turn_started_at, idle.turn_ended_at) == (
            2,
            second.started_at,
            None,
        )
        assert _row(session).stop_due_at is None

        # The send's run again relays the next turn from the first's end.
        second_offsets = _turn_of(fake_controller, controller_session, lines)
        _relay(relays, idle)

        assert second.ended_at is not None
        # A Turn that ended already keeps its end.
        assert first.ended_at == first_ended_at
        assert idle.state_code == SessionState.IDLE
        results = [
            (stored.turn, stored.record.raw_offset)
            for stored in _records(session, idle.id)
            if stored.record.kind_code == RecordKind.RESULT
        ]
        assert results == [(1, first_offsets[-1]), (2, second_offsets[-1])]
        assert _claude(session, idle.id) == _recorded(
            lines + lines, first_offsets + second_offsets
        )

    def test_an_earlier_turn_whose_result_a_send_discarded_ends_with_the_next(
        self,
        session: DbSession,
        container: ServiceContainer,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        idle: models.Session,
        person: User,
    ) -> None:
        lines = raw_turn("turn_text")
        first = _send(relays, session, idle, "One", author=person)
        first_offsets = _turn_of(fake_controller, controller_session, lines)
        # The first turn's relay dropped after three lines. Before its rerun,
        # the next send's `202` discards the first turn's held result.
        for offset, payload in _recorded(lines, first_offsets)[:3]:
            container.session_record_service().append(
                idle.id,
                RecordKind.CLAUDE,
                payload=payload,
                turn_id=first.id,
                raw_offset=offset,
                controller_session=controller_session,
            )
        clear_after_commit_callbacks()
        second = _send(relays, session, idle, "Two", author=person)
        assert second.error is None
        second_offsets = _turn_of(fake_controller, controller_session, lines)

        _relay(relays, idle)

        assert first.ended_at is not None and first.error is None
        assert second.ended_at is not None
        assert idle.state_code == SessionState.IDLE
        assert idle.current_line is None
        assert (idle.turns, idle.turn_started_at, idle.turn_ended_at) == (
            2,
            second.started_at,
            second.ended_at,
        )
        assert _row(session).stop_due_at is not None
        stored = _records(session, idle.id)
        assert [
            (s.turn, s.record.raw_offset)
            for s in stored
            if s.record.kind_code == RecordKind.RESULT
        ] == [(2, second_offsets[-1])]
        # The raw stream marks no boundary between turns: what the first turn
        # printed after the drop falls in the second.
        turns = [s.turn for s in stored if s.record.kind_code == RecordKind.CLAUDE]
        assert turns == [1] * 3 + [2] * (len(turns) - 3)
        assert _claude(session, idle.id) == _recorded(
            lines + lines, first_offsets + second_offsets
        )

    def test_the_turns_end_cuts_its_documents_versions(
        self,
        session: DbSession,
        container: ServiceContainer,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        project: Project,
        idle: models.Session,
    ) -> None:
        documents = container.document_service()
        draft = documents.bear_draft(project, "# Badges\n")
        _send(relays, session, idle)
        container.ingest_service().ingest(
            f"draft-{project.number}/project.md",
            b"# Badge colours\n",
            None,
            _row(session),
            idle,
        )
        assert draft.writing_session_id == idle.id
        _turn_of(fake_controller, controller_session, raw_turn("turn_text"))

        _relay(relays, idle)

        versions = session.scalars(
            select(DocumentVersion)
            .where(DocumentVersion.document_id == draft.id)
            .order_by(DocumentVersion.number)
        ).all()
        assert [(v.cause_code, v.text, v.session_id) for v in versions] == [
            (VersionCause.BORN, "# Badges\n", None),
            (VersionCause.TURN, "# Badge colours\n", idle.id),
        ]
        assert draft.writing_session_id is None

    def test_the_turns_end_arms_the_shutdown_timer(
        self,
        session: DbSession,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        idle: models.Session,
    ) -> None:
        _send(relays, session, idle)
        assert _row(session).stop_due_at is None
        _turn_of(fake_controller, controller_session, raw_turn("turn_text"))
        before = datetime.now(UTC)

        _relay(relays, idle)

        due = _row(session).stop_due_at
        assert due is not None
        assert before + STOP_AFTER <= due <= datetime.now(UTC) + STOP_AFTER

    def test_not_while_another_session_runs_there(
        self,
        session: DbSession,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        project: Project,
        idle: models.Session,
    ) -> None:
        _agent_session(session, project, "claude-other", SessionState.RUNNING)
        _send(relays, session, idle)
        _turn_of(fake_controller, controller_session, raw_turn("turn_text"))

        _relay(relays, idle)

        assert idle.state_code == SessionState.IDLE
        assert _row(session).stop_due_at is None

    def test_it_opens_at_the_last_recorded_offset_and_records_nothing_twice(
        self,
        session: DbSession,
        container: ServiceContainer,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        idle: models.Session,
        person: User,
    ) -> None:
        lines = raw_turn("turn_tool")
        turn = _send(relays, session, idle, author=person)
        offsets = _turn_of(fake_controller, controller_session, lines)
        # An earlier run of the relay recorded the turn up to its tool call.
        earlier = _recorded(lines, offsets)[:3]
        for offset, payload in earlier:
            container.session_record_service().append(
                idle.id,
                RecordKind.CLAUDE,
                payload=payload,
                turn_id=turn.id,
                raw_offset=offset,
                controller_session=controller_session,
            )
        clear_after_commit_callbacks()

        _relay(relays, idle)

        opened = [call for call in fake_controller.calls if "/response?" in call]
        assert opened == [
            f"GET /environments/{ENV}/sessions/headless/{controller_session}"
            f"/response?format=raw&offset={earlier[-1][0]}"
        ]
        assert _claude(session, idle.id) == _recorded(lines, offsets)

    def test_the_first_line_names_the_sessions_conversation(
        self,
        session: DbSession,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        idle: models.Session,
    ) -> None:
        lines = raw_turn("turn_text")
        _send(relays, session, idle)
        _turn_of(fake_controller, controller_session, lines)

        _relay(relays, idle)

        assert idle.conversation_id == json.loads(lines[0])["session_id"]

    def test_the_first_line_places_the_launch_its_transcripts_publication_brought(
        self,
        session: DbSession,
        container: ServiceContainer,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        idle: models.Session,
    ) -> None:
        """The publication came before the Session's `conversation_id` (DB
        538)."""
        lines = raw_turn("turn_text")
        turn = _send(relays, session, idle)
        started = turn.started_at + timedelta(seconds=3)
        container.publication_service().publish(
            publications.whole(
                session_id=json.loads(lines[0])["session_id"],
                launches=[publications.launch(started_at=started.isoformat())],
            )
        )
        _turn_of(fake_controller, controller_session, lines)

        _relay(relays, idle)

        assert session.execute(select(Launch.session_id, Launch.turn_seq)).all() == [
            (idle.id, turn.seq)
        ]

    def test_a_conversation_the_session_has_is_kept(
        self,
        session: DbSession,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_client: ControllerClient,
        idle: models.Session,
    ) -> None:
        idle.conversation_id = "conversation-1"
        idle.controller_session = _carrying_on(controller_client, "conversation-1")
        _send(relays, session, idle)
        _turn_of(fake_controller, idle.controller_session, raw_turn("turn_text"))

        _relay(relays, idle)

        assert idle.conversation_id == "conversation-1"

    def test_a_session_with_no_turn_in_flight_opens_no_stream(
        self,
        session: DbSession,
        relays: RelayService,
        fake_controller: ServedFakeController,
        idle: models.Session,
    ) -> None:
        _relay(relays, idle)

        assert not any("/response?" in call for call in fake_controller.calls)
        assert _records(session, idle.id) == []


def _spent(db: DbSession, turn: Turn) -> tuple[dict[str, int], Decimal | None]:
    """The Turn's Token Counts by kind, and its cost."""
    counts = db.execute(
        select(TokenCount.token_kind_code, TokenCount.tokens).where(
            TokenCount.turn_id == turn.id
        )
    ).all()
    return dict(counts), turn.cost


def _tokens(
    input_tokens: int, cache_write: int, cache_read: int, output: int
) -> dict[str, int]:
    return {
        INPUT: input_tokens,
        CACHE_WRITE: cache_write,
        CACHE_READ: cache_read,
        OUTPUT: output,
    }


class TestRelayTokens:
    """Each Turn keeps the tokens its run used per kind and the cost it
    reports, from `claude`'s `result` line, written as the line is recorded:
    `modelUsage` summed over every model, sub-agents included, less what the
    conversation reported before the Turn (F135.9; DB 272, 273, 275; V17)."""

    @pytest.mark.parametrize("kind", ["work", "job", "chat"])
    def test_every_session_kinds_turn_keeps_its_result_lines_counts_and_cost(
        self,
        session: DbSession,
        container: ServiceContainer,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        project: Project,
        idle: models.Session,
        kind: str,
    ) -> None:
        idle.kind_code = kind
        session.flush()
        if kind == "job":
            # A job is placed with its Work.
            container.record_service().place_work(
                project, idle, "Setting up", trigger=WorkTrigger.SETUP
            )
        if kind == "chat":
            _project_chat(session, idle)
        turn = _send(relays, session, idle)
        _turn_of(fake_controller, controller_session, raw_turn("turn_text"))

        _relay(relays, idle)

        assert _spent(session, turn) == (_tokens(3, 350, 1200, 11), Decimal("0.0021"))

    def test_a_sub_agents_calls_count_with_the_main_threads(
        self,
        session: DbSession,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        idle: models.Session,
    ) -> None:
        turn = _send(relays, session, idle)
        _turn_of(fake_controller, controller_session, raw_turn("turn_subagent"))

        _relay(relays, idle)

        assert _spent(session, turn) == (
            _tokens(12, 2150, 2400, 49),
            Decimal("0.0043"),
        )

    def test_a_resumed_turn_keeps_its_own_figures(
        self,
        session: DbSession,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        idle: models.Session,
    ) -> None:
        """The second turn's run resumes the conversation, so its `result`
        line reports the conversation's figures so far (V08)."""
        first = _send(relays, session, idle)
        _turn_of(fake_controller, controller_session, raw_turn("turn_text"))
        _relay(relays, idle)
        second = _send(relays, session, idle)
        _turn_of(fake_controller, controller_session, raw_turn("turn_resumed"))

        _relay(relays, idle)

        assert _spent(session, first) == (_tokens(3, 350, 1200, 11), Decimal("0.0021"))
        assert _spent(session, second) == (_tokens(3, 120, 1550, 9), Decimal("0.0008"))

    def test_a_turn_carrying_the_conversation_on_in_a_new_session_keeps_its_own(
        self,
        session: DbSession,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        controller_client: ControllerClient,
        project: Project,
        idle: models.Session,
    ) -> None:
        """A continuation, a wait's later run: the conversation spans its
        Sessions."""
        _send(relays, session, idle)
        _turn_of(fake_controller, controller_session, raw_turn("turn_text"))
        _relay(relays, idle)
        carrying_on = _carrying_on(controller_client, CAMP)
        continuation = _agent_session(session, project, carrying_on)
        continuation.conversation_id = CAMP
        session.flush()
        turn = _send(relays, session, continuation)
        _turn_of(fake_controller, carrying_on, raw_turn("turn_resumed"))

        _relay(relays, continuation)

        assert _spent(session, turn) == (_tokens(3, 120, 1550, 9), Decimal("0.0008"))

    def test_a_runs_last_result_line_stands(
        self,
        session: DbSession,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        idle: models.Session,
    ) -> None:
        """A backgrounded task wakes the run again after a `result` line; each
        line carries the run's figures so far."""
        lines = raw_turn("turn_text")
        earlier = {
            **json.loads(lines[-1]),
            "total_cost_usd": 0.0011,
            "modelUsage": {"claude-example-1": {"inputTokens": 2, "outputTokens": 5}},
        }
        turn = _send(relays, session, idle)
        _turn_of(
            fake_controller,
            controller_session,
            [*lines[:-1], json.dumps(earlier), lines[-1]],
        )

        _relay(relays, idle)

        assert _spent(session, turn) == (_tokens(3, 350, 1200, 11), Decimal("0.0021"))

    def test_a_turn_at_the_wall_spent_nothing(
        self,
        session: DbSession,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        idle: models.Session,
    ) -> None:
        turn = _send(relays, session, idle)
        _turn_of(
            fake_controller, controller_session, raw_turn("turn_wall"), "error", LIMIT
        )

        _relay(relays, idle)

        assert _spent(session, turn) == (_tokens(0, 0, 0, 0), Decimal("0"))

    def test_a_turn_cut_before_claude_printed_its_result_line_keeps_none(
        self,
        session: DbSession,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        idle: models.Session,
    ) -> None:
        lines = [
            line
            for line in raw_turn("turn_text")
            if json.loads(line)["type"] != "result"
        ]
        turn = _send(relays, session, idle)
        _turn_of(fake_controller, controller_session, lines, "interrupted", "")

        _relay(relays, idle)

        assert turn.ended_at is not None
        assert _spent(session, turn) == ({}, None)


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


class _SendWatched(ServedFakeController):
    """The fake, calling `on_send` with the session's name as it answers each
    send, when it is set."""

    def __init__(self, keepalive_seconds: float) -> None:
        super().__init__(keepalive_seconds)
        self.on_send: Callable[[str], None] | None = None

    def _send(self, request: Request, env_id: str, name: str) -> Response:
        if self.on_send is not None:
            self.on_send(name)
        return super()._send(request, env_id, name)


class _GoneOnce(ServedFakeController):
    """The fake, running `after_404` once, as it refuses the read of a session
    it does not have, which a send makes first: another process's action
    then."""

    def __init__(self, keepalive_seconds: float) -> None:
        super().__init__(keepalive_seconds)
        self.after_404: Callable[[], None] | None = None

    def _get_session(self, request: Request, env_id: str, name: str) -> Response:
        try:
            return super()._get_session(request, env_id, name)
        except FakeControllerProblem as problem:
            hook, self.after_404 = self.after_404, None
            if problem.status == 404 and hook is not None:
                hook()
            raise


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


class _Replaying(ServedFakeController):
    """A controller that sends a session's raw file from its start, whatever
    the offset asked: what a relay meets when another process's relay has
    recorded the lines it reads."""

    def _response(self, request: Request, env_id: str, name: str) -> Response:
        environ = dict(request.environ, QUERY_STRING="format=raw&offset=0")
        return super()._response(Request(environ), env_id, name)


def _turn_saying(*kinds: str) -> list[str]:
    """An invented turn of `claude`'s `system` lines, the `assistant` lines of
    `turn_tool` whose content is of one of `kinds` — `text`, `tool_use` —
    with the tool call's result, and its `result` line, its result empty."""
    lines = [json.loads(line) for line in raw_turn("turn_tool")]
    kept = [
        line
        for line in lines
        if line["type"] == "system"
        or (
            line["type"] == "assistant"
            and line["message"]["content"][0]["type"] in kinds
        )
        or (line["type"] == "user" and "tool_use" in kinds)
    ]
    [result] = [line for line in lines if line["type"] == "result"]
    return [json.dumps(line) for line in [*kept, {**result, "result": ""}]]


RESTART_BRIEF = "/dev:run-slice 012\n\nRename the badge."
"""A work item's brief, its stage's command first."""
TURN_CAME_BACK_EMPTY = (
    "The turn after the environment's restart ended with no text and no tool call"
)


@pytest.fixture
def work_item(
    session: DbSession,
    container: ServiceContainer,
    project: Project,
    idle: models.Session,
) -> models.Session:
    """`idle`, placed as a work item on `project`'s timeline."""
    container.record_service().place_work(project, idle, "Renaming the badge")
    clear_after_commit_callbacks()
    return idle


def _claimed_by(
    db: DbSession, container: ServiceContainer, project: Project, run: models.Session
) -> Block:
    """A claimed action of a document another run registered, read at that
    run's end with no pass after it, that the work item `run` is named for:
    while `run` is in flight, its run holds the Block."""
    db.add(Environment(id="writer-env", name="Writer-1", exempt=False))
    db.flush()
    writer = models.Session(
        project_id=project.id,
        environment_id="writer-env",
        kind_code="work",
        conversation_id="conv-writer",
        cwd="/work/Example",
        token_hash=uuid.uuid4().hex,
        state_code=SessionState.IDLE,
    )
    db.add(writer)
    db.flush()
    records = container.record_service()
    records.place_work(project, writer, "Writing the cut-over")
    records.work_done(writer.id, datetime.now(UTC))
    documents = container.document_service()
    item = documents.register(project, writer, "/work/Example/docs/cut-over.md").item
    documents.publish_read(
        db.get_one(Document, item.id),
        "# The cut-over\n\n```action id=A1\nanswer: Pilot does it\nby: agent\n"
        "at: 2026-11-02T09:00:00Z\n```\n",
        writer.id,
    )
    block = db.scalars(select(Block).where(Block.document_id == item.id)).one()
    db.add(ClaimAssignment(work_id=run.id, block_id=block.id))
    db.flush()
    clear_after_commit_callbacks()
    return block


def _item_done(db: DbSession, run: models.Session) -> tuple[Any, ...]:
    item = db.get_one(Item, run.id, populate_existing=True)
    return item.done_at, item.done_cause_code, item.done_by_user_id


def _job_after(db: DbSession, run: models.Session) -> Work:
    """The job placed after the run's turn (design 3 D2)."""
    return db.scalars(select(Work).where(Work.trigger_item_id == run.id)).one()


def _jobs_after(db: DbSession, run_id: uuid.UUID) -> list[str]:
    """The titles of the jobs placed after the run's turn."""
    return list(
        db.scalars(
            select(Item.title)
            .join(Work, Work.id == Item.id)
            .where(Work.trigger_item_id == run_id)
        )
    )


def _moves(events: list[EngineEvent]) -> list[EngineEvent]:
    """What the browsers hear of: the work items' moves and the projects'."""
    return [event for event in events if isinstance(event, WorkMoved | ProjectChanged)]


def _usage(db: DbSession, *, week: float, five_hour: float = 0.1) -> None:
    """A fresh Usage Reading recorded now with these shares."""
    now = datetime.now(UTC)
    reading = UsageReading(taken_at=now, received_at=now, stale=False)
    db.add(reading)
    db.flush()
    db.add_all(
        WindowShare(
            reading_id=reading.id,
            window_code=window,
            share=share,
            resets_at=now + timedelta(days=1),
        )
        for window, share in (
            (UsageWindow.SEVEN_DAY, week),
            (UsageWindow.FIVE_HOUR, five_hour),
        )
    )
    db.flush()


def _no_new_work(container: ServiceContainer, supervise: Supervise) -> None:
    """The container's halt files on halts whose settings are both no new
    work: no file is wanted under them."""
    settings = {
        "week_halt": HaltSetting.NO_NEW_WORK,
        "five_hour_halt": HaltSetting.NO_NEW_WORK,
    }
    halt_files = HaltFileService(
        container=container,
        supervisor=supervise(container)[0],
        usage_halts=UsageHalts(
            week_limit=0.9,
            week_allowance=0.05,
            week_second_limit=0.98,
            five_hour_limit=0.75,
            **settings,
        ),
        work_slots=WorkSlots(work_max=3, project_max=3),
        **settings,
    )
    container.halt_file_service.override(providers.Object(halt_files))


class _Answering(ServedFakeController):
    """The fake, ending each turn as soon as it is sent, as `outcomes` says
    in turn and well once they are spent, keeping each send's message. With
    `restarts` on, the next send's environment restarts under it and is
    running again, its controller session gone, instead."""

    def __init__(self, keepalive_seconds: float) -> None:
        super().__init__(keepalive_seconds)
        self.sent: list[str] = []
        self.outcomes: list[FinishOutcome] = []
        self.restarts = False

    def _send(self, request: Request, env_id: str, name: str) -> Response:
        response = super()._send(request, env_id, name)
        self.sent.append((request.get_json(silent=True) or {})["message"])
        if self.restarts:
            self.restarts = False
            self.restart(env_id)
            self.set_status(env_id, "running")
            return response
        outcome = self.outcomes.pop(0) if self.outcomes else "success"
        self.finish(env_id, name, outcome, "Fixed.")
        return response


@pytest.fixture
def answering(
    session: DbSession, container: ServiceContainer, supervise: Supervise
) -> Iterator[tuple[RelayService, _Answering, str]]:
    """The relays on `_Answering`, with the environment running and its row,
    and an idle headless session in it; its name."""
    fake = _Answering(keepalive_seconds=0.2)
    client = client_of(container, fake)
    name = _headless(fake, client)
    _environment_row(session, due=datetime.now(UTC) + STOP_AFTER)
    try:
        yield _relay_service(container, supervise)[0], fake, name
    finally:
        fake.close()


HELD_SAVE = b"""# Badges

```decision id=D1
options:
  - Red
recommend: Blue
```
"""
"""A save of the draft whose block's `recommend` names no option: held."""


def _held_save(
    container: ServiceContainer, db: DbSession, project: Project, run: models.Session
) -> str:
    """The Session's save of the project's draft, held; its path from the
    tree's root."""
    container.document_service().bear_draft(project, "# Badges\n")
    path = f"draft-{project.number}/project.md"
    answer = container.ingest_service().ingest(path, HELD_SAVE, None, _row(db), run)
    assert answer.held
    return path


def _turns(db: DbSession, run: models.Session) -> list[Turn]:
    return list(
        db.scalars(
            select(Turn)
            .where(Turn.session_id == run.id)
            .order_by(Turn.seq)
            .execution_options(populate_existing=True)
        )
    )


class TestFollowUpTurn:
    """A brain session's turn that ends with a save of its own still held
    gets the server's follow-up turn, one per turn (F79; design 3 §5.1; the D1
    ruling; V08)."""

    @pytest.mark.parametrize("kind", ["chat", "job"])
    def test_a_brain_turn_ending_with_its_save_held_gets_the_follow_up(
        self,
        session: DbSession,
        container: ServiceContainer,
        answering: tuple[RelayService, _Answering, str],
        project: Project,
        kind: str,
    ) -> None:
        relays, fake, name = answering
        run = _agent_session(session, project, name)
        run.kind_code = kind
        if kind == "chat":
            _project_chat(session, run)
        _send(relays, session, run, "Write the palette")
        path = _held_save(container, session, project, run)

        _relay(relays, run)

        first, follow_up = _turns(session, run)
        assert first.ended_at is not None
        assert (follow_up.author_user_id, follow_up.words, follow_up.ended_at) == (
            None,
            None,
            None,
        )
        assert follow_up.message == container.brief_service().follow_up([path])
        assert follow_up.cause_code is TurnCause.FOLLOW_UP
        assert follow_up.message.startswith(f"Your save of `{path}` is held: `{path}:")
        assert (run.state_code, run.turns, run.turn_ended_at) == (
            SessionState.RUNNING,
            2,
            None,
        )
        assert run.current_line is not None
        assert [s.record.kind_code for s in _records(session, run.id)][-1] == (
            RecordKind.RESULT
        )

    def test_the_relays_next_run_sends_it_and_its_own_held_end_gets_none(
        self,
        session: DbSession,
        container: ServiceContainer,
        answering: tuple[RelayService, _Answering, str],
        project: Project,
    ) -> None:
        relays, fake, name = answering
        run = _agent_session(session, project, name)
        _project_chat(session, run)
        _send(relays, session, run, "Write the palette")
        path = _held_save(container, session, project, run)
        _relay(relays, run)
        # The brain saves the draft again in the follow-up turn, held still.
        container.ingest_service().ingest(path, HELD_SAVE, None, _row(session), run)

        _relay(relays, run)

        assert fake.sent[1:] == [container.brief_service().follow_up([path])]
        assert len(_turns(session, run)) == 2
        assert run.state_code is SessionState.IDLE

    def test_a_jobs_work_item_is_done_at_its_follow_ups_end_not_its_first(
        self,
        session: DbSession,
        container: ServiceContainer,
        answering: tuple[RelayService, _Answering, str],
        project: Project,
    ) -> None:
        """The follow-up is the job's second turn (design 3 §5.1): its end,
        held still or not, is the job's, and gets no follow-up of its own."""
        relays, fake, name = answering
        run = _agent_session(session, project, name)
        run.kind_code = "job"
        session.flush()
        container.record_service().place_work(
            project, run, "Setting up the project", trigger=WorkTrigger.SETUP
        )
        _send(relays, session, run, "/plan")
        path = _held_save(container, session, project, run)

        _relay(relays, run)

        assert run.state_code is SessionState.RUNNING
        assert _item_done(session, run) == (None, None, None)

        container.ingest_service().ingest(path, HELD_SAVE, None, _row(session), run)
        _relay(relays, run)

        done_at, cause, by = _item_done(session, run)
        assert (cause, by) == ("turn_ended", None)
        assert done_at == _turns(session, run)[1].ended_at
        assert run.state_code is SessionState.IDLE
        assert len(_turns(session, run)) == 2

    def test_a_jobs_follow_up_keeps_its_place_and_its_end_lets_the_next_job_go_on(
        self,
        session: DbSession,
        container: ServiceContainer,
        answering: tuple[RelayService, _Answering, str],
        project: Project,
    ) -> None:
        """The project's next job goes on once the job's last turn ends, its
        follow-up's (F59.2; design 3 §5.1)."""
        relays, fake, name = answering
        run = _agent_session(session, project, name)
        run.kind_code = "job"
        session.flush()
        container.record_service().place_work(
            project, run, "Setting up the project", trigger=WorkTrigger.SETUP
        )
        _send(relays, session, run, "/plan")
        path = _held_save(container, session, project, run)
        told: list[None] = []
        relays._slots.subscribe(lambda: told.append(None))

        _relay(relays, run)

        assert told == []
        container.ingest_service().ingest(path, HELD_SAVE, None, _row(session), run)
        _relay(relays, run)
        assert told == [None]

    def test_a_jobs_turn_ending_clean_is_its_last(
        self,
        session: DbSession,
        container: ServiceContainer,
        answering: tuple[RelayService, _Answering, str],
        project: Project,
    ) -> None:
        relays, fake, name = answering
        run = _agent_session(session, project, name)
        run.kind_code = "job"
        session.flush()
        container.record_service().place_work(
            project, run, "Setting up the project", trigger=WorkTrigger.SETUP
        )
        _send(relays, session, run, "/plan")

        _relay(relays, run)

        (turn,) = _turns(session, run)
        assert _item_done(session, run) == (turn.ended_at, "turn_ended", None)
        # A job's run is not a worker's: no job follows it.
        assert _jobs_after(session, run.id) == []
        assert run.state_code is SessionState.IDLE

    def test_a_work_items_turn_ending_with_its_save_held_gets_none(
        self,
        session: DbSession,
        container: ServiceContainer,
        answering: tuple[RelayService, _Answering, str],
        project: Project,
    ) -> None:
        relays, fake, name = answering
        run = _agent_session(session, project, name)
        _send(relays, session, run, "Write the palette")
        _held_save(container, session, project, run)

        _relay(relays, run)

        assert len(_turns(session, run)) == 1
        assert run.state_code is SessionState.IDLE

    def test_a_brain_turn_ending_clean_gets_none(
        self,
        session: DbSession,
        container: ServiceContainer,
        answering: tuple[RelayService, _Answering, str],
        project: Project,
    ) -> None:
        relays, fake, name = answering
        run = _agent_session(session, project, name)
        _project_chat(session, run)
        container.document_service().bear_draft(project, "# Badges\n")
        _send(relays, session, run, "Write the palette")
        container.ingest_service().ingest(
            f"draft-{project.number}/project.md",
            b"# Badge colours\n",
            None,
            _row(session),
            run,
        )

        _relay(relays, run)

        assert len(_turns(session, run)) == 1
        assert run.state_code is SessionState.IDLE

    def test_a_brain_session_stopped_under_its_turn_gets_none(
        self,
        session: DbSession,
        container: ServiceContainer,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        project: Project,
        idle: models.Session,
    ) -> None:
        _project_chat(session, idle)
        _send(relays, session, idle)
        _held_save(container, session, project, idle)
        _stopped(idle)
        _turn_of(
            fake_controller, controller_session, raw_turn("turn_text"), "interrupted"
        )

        _relay(relays, idle)

        assert len(_turns(session, idle)) == 1
        assert idle.state_code is SessionState.STOPPED


CREATABLE = """---
title: Camp site
slug: camp-site
---

A site for the summer camp.
"""
"""A draft Create opens."""

NO_SLUG = "# Camp site\n"
"""A draft Create refuses: it names no slug."""

THE_BRIEF = "Find us a camp site."


def _called_chat(
    container: ServiceContainer,
    db: DbSession,
    name: str,
    service_user: User,
    text: str = CREATABLE,
    *,
    unattended: bool = True,
) -> tuple[Project, models.Session]:
    """A draft a call started for ada, unattended unless `unattended` is off,
    `text` its draft, and its definition chat, idle on the fake's headless
    session `name`."""
    draft = container.project_service().create_by_call(
        service_user, None, "ada", unattended=unattended
    )
    _publish_draft(container, db, draft, text)
    return draft, _definition_chat(db, draft, name)


def _definition_chat(db: DbSession, draft: Project, name: str) -> models.Session:
    """A definition chat of `draft`, idle on the fake's headless session
    `name`."""
    run = _agent_session(db, draft, name)
    run.kind_code = "chat"
    # Before the Chat, whose key names the Session's kind.
    db.flush()
    db.add(
        Chat(
            id=run.id,
            project_id=draft.id,
            session_kind_code="chat",
            kind_code=ChatKind.DEFINITION,
        )
    )
    db.flush()
    return run


def _publish_draft(
    container: ServiceContainer, db: DbSession, draft: Project, text: str
) -> None:
    container.document_service().publish(
        db.scalars(
            select(Document).where(
                Document.project_id == draft.id,
                Document.role_code == DocumentRole.DRAFT,
            )
        ).one(),
        text,
    )


def _since_birth(
    db: DbSession, draft: Project
) -> list[tuple[TransitionKind, UserKind]]:
    """The draft's transitions after its birth's, each with its writer's kind."""
    return [
        (kind, by)
        for kind, by in db.execute(
            select(ProjectTransition.kind_code, User.kind_code)
            .join(User, User.id == ProjectTransition.by_user_id)
            .where(
                ProjectTransition.project_id == draft.id,
                ProjectTransition.at > draft.created_at,
            )
            .order_by(ProjectTransition.id)
        )
    ]


def _refused(draft: Project) -> str:
    """The server's turn carrying Create's refusal of the draft `NO_SLUG`."""
    return create_refused(
        f"Cannot create {draft.name or 'the untitled project'}"
        " because the draft names no slug"
    )


@pytest.mark.usefixtures("person")
class TestCreateAtTheTurnEnd:
    """An unattended draft's definition chat's turn end runs Create, Pilot's,
    the project not paused; a refusal goes back to the chat as the server's
    next Turn, three at most, and one more try after the third (F151.2; DB
    342; D1, D2; V09, V11)."""

    def test_a_turn_ending_idle_creates_the_draft_by_pilot_not_paused(
        self,
        session: DbSession,
        answering: tuple[RelayService, _Answering, str],
        container: ServiceContainer,
        service_user: User,
    ) -> None:
        relays, fake, name = answering
        draft, run = _called_chat(container, session, name, service_user)
        _send(relays, session, run, THE_BRIEF, author=service_user)

        _relay(relays, run)

        session.refresh(draft)
        assert _since_birth(session, draft) == [(TransitionKind.OPENED, UserKind.AGENT)]
        assert (draft.state_code, draft.paused, draft.unattended) == (
            ProjectState.OPEN,
            False,
            True,
        )
        chat = session.get_one(Chat, run.id, populate_existing=True)
        assert chat.close_cause_code is CloseCause.CREATED
        assert (len(_turns(session, run)), run.state_code) == (1, SessionState.IDLE)

    def test_a_turn_ended_in_error_counts(
        self,
        session: DbSession,
        answering: tuple[RelayService, _Answering, str],
        container: ServiceContainer,
        service_user: User,
    ) -> None:
        """A chat's errored turn leaves it idle (DB 342: "when a turn of its
        definition chat ends")."""
        relays, fake, name = answering
        draft, run = _called_chat(container, session, name, service_user)
        fake.outcomes = ["error"]
        _send(relays, session, run, THE_BRIEF, author=service_user)

        _relay(relays, run)

        session.refresh(draft)
        assert (draft.state_code, draft.paused) == (ProjectState.OPEN, False)

    def test_an_attended_drafts_turn_end_creates_nothing(
        self,
        session: DbSession,
        answering: tuple[RelayService, _Answering, str],
        container: ServiceContainer,
        service_user: User,
    ) -> None:
        relays, fake, name = answering
        draft, run = _called_chat(
            container, session, name, service_user, unattended=False
        )
        _send(relays, session, run, THE_BRIEF, author=service_user)

        _relay(relays, run)

        session.refresh(draft)
        assert (draft.state_code, _since_birth(session, draft)) == (
            ProjectState.DRAFT,
            [],
        )
        assert (len(_turns(session, run)), run.state_code) == (1, SessionState.IDLE)

    def test_a_refusal_goes_to_the_chat_as_the_servers_next_turn(
        self,
        session: DbSession,
        answering: tuple[RelayService, _Answering, str],
        container: ServiceContainer,
        service_user: User,
    ) -> None:
        relays, fake, name = answering
        draft, run = _called_chat(container, session, name, service_user, NO_SLUG)
        _send(relays, session, run, THE_BRIEF, author=service_user)

        _relay(relays, run)

        brief, refusal = _turns(session, run)
        assert brief.ended_at is not None
        assert (
            refusal.message,
            refusal.cause_code,
            refusal.author_user_id,
            refusal.words,
            refusal.ended_at,
        ) == (_refused(draft), TurnCause.CREATE_REFUSAL, None, None, None)
        assert run.state_code is SessionState.RUNNING
        # It shows in no chat: no `send` record is written for it.
        assert [s.record.kind_code for s in _records(session, run.id)].count(
            RecordKind.SEND
        ) == 1
        session.refresh(draft)
        assert (draft.state_code, _since_birth(session, draft)) == (
            ProjectState.DRAFT,
            [],
        )

    def test_the_draft_mended_in_the_refusals_turn_is_created_at_its_end(
        self,
        session: DbSession,
        answering: tuple[RelayService, _Answering, str],
        container: ServiceContainer,
        service_user: User,
    ) -> None:
        relays, fake, name = answering
        draft, run = _called_chat(container, session, name, service_user, NO_SLUG)
        _send(relays, session, run, THE_BRIEF, author=service_user)
        _relay(relays, run)
        _publish_draft(container, session, draft, CREATABLE)

        _relay(relays, run)

        assert fake.sent[1:] == [_refused(draft)]
        session.refresh(draft)
        assert _since_birth(session, draft) == [(TransitionKind.OPENED, UserKind.AGENT)]
        assert (len(_turns(session, run)), run.state_code) == (2, SessionState.IDLE)

    @pytest.mark.parametrize(
        "outcome", ["success", "error"], ids=["ended-well", "ended-in-error"]
    )
    def test_three_refusals_are_sent_then_one_try_more_and_none_after(
        self,
        session: DbSession,
        answering: tuple[RelayService, _Answering, str],
        container: ServiceContainer,
        service_user: User,
        person: User,
        outcome: FinishOutcome,
    ) -> None:
        """D2's bound, counted from the refusals' Turns (DB decision 77):
        turns ended in error spend it as any other. Once spent, a mended
        draft waits for a member's Create."""
        relays, fake, name = answering
        draft, run = _called_chat(container, session, name, service_user, NO_SLUG)
        fake.outcomes = [outcome] * 4
        _send(relays, session, run, THE_BRIEF, author=service_user)

        for _ in range(4):
            _relay(relays, run)

        assert [turn.cause_code for turn in _turns(session, run)] == [
            TurnCause.PERSON,
            TurnCause.CREATE_REFUSAL,
            TurnCause.CREATE_REFUSAL,
            TurnCause.CREATE_REFUSAL,
        ]
        assert fake.sent[1:] == [_refused(draft)] * 3
        assert run.state_code is SessionState.IDLE
        _publish_draft(container, session, draft, CREATABLE)
        _send(relays, session, run, "Go on.", author=person)
        _relay(relays, run)
        session.refresh(draft)
        assert (draft.state_code, _since_birth(session, draft)) == (
            ProjectState.DRAFT,
            [],
        )
        assert len(_turns(session, run)) == 5

    def test_the_draft_mended_in_the_last_refusals_turn_is_created_at_its_end(
        self,
        session: DbSession,
        answering: tuple[RelayService, _Answering, str],
        container: ServiceContainer,
        service_user: User,
    ) -> None:
        """D2's one try more, at the end of the turn the third refusal
        started."""
        relays, fake, name = answering
        draft, run = _called_chat(container, session, name, service_user, NO_SLUG)
        _send(relays, session, run, THE_BRIEF, author=service_user)
        for _ in range(3):
            _relay(relays, run)
        _publish_draft(container, session, draft, CREATABLE)

        _relay(relays, run)

        assert fake.sent[1:] == [_refused(draft)] * 3
        session.refresh(draft)
        assert _since_birth(session, draft) == [(TransitionKind.OPENED, UserKind.AGENT)]
        assert (len(_turns(session, run)), run.state_code) == (4, SessionState.IDLE)

    def test_a_follow_up_carries_the_last_refusals_turn_on_to_its_try(
        self,
        session: DbSession,
        answering: tuple[RelayService, _Answering, str],
        container: ServiceContainer,
        service_user: User,
    ) -> None:
        """The follow-up's end is the end of the turn it follows up."""
        relays, fake, name = answering
        draft, run = _called_chat(container, session, name, service_user, NO_SLUG)
        _send(relays, session, run, THE_BRIEF, author=service_user)
        for _ in range(3):
            _relay(relays, run)
        path = f"draft-{draft.number}/project.md"
        ingests = container.ingest_service()
        assert ingests.ingest(path, HELD_SAVE, None, _row(session), run).held
        _relay(relays, run)
        assert _turns(session, run)[-1].cause_code is TurnCause.FOLLOW_UP
        ingests.ingest(path, CREATABLE.encode(), None, _row(session), run)

        _relay(relays, run)

        session.refresh(draft)
        assert _since_birth(session, draft) == [(TransitionKind.OPENED, UserKind.AGENT)]

    def test_a_resume_carries_the_last_refusals_turn_on_to_its_try(
        self,
        session: DbSession,
        answering: tuple[RelayService, _Answering, str],
        container: ServiceContainer,
        service_user: User,
    ) -> None:
        """A re-create's turn's end is the end of the turn it carries on."""
        relays, fake, name = answering
        draft, run = _called_chat(container, session, name, service_user, NO_SLUG)
        _send(relays, session, run, THE_BRIEF, author=service_user)
        for _ in range(3):
            _relay(relays, run)
        _publish_draft(container, session, draft, CREATABLE)
        # The re-create boxes the chat to its cwd and its draft's folder.
        for folder in (run.cwd, project_folder(draft)):
            fake.put_file(ENV, f"{folder}/README.md", b"An invented file.\n")
        fake.restarts = True

        _relay(relays, run)

        assert _turns(session, run)[-1].cause_code is TurnCause.CARRY_ON
        session.refresh(draft)
        assert _since_birth(session, draft) == [(TransitionKind.OPENED, UserKind.AGENT)]

    def test_the_bound_is_the_setting(
        self,
        session: DbSession,
        answering: tuple[RelayService, _Answering, str],
        container: ServiceContainer,
        supervise: Supervise,
        service_user: User,
    ) -> None:
        _, fake, name = answering
        relays = _relay_service(container, supervise, create_refusals_max=1)[0]
        draft, run = _called_chat(container, session, name, service_user, NO_SLUG)
        _send(relays, session, run, THE_BRIEF, author=service_user)

        _relay(relays, run)
        _relay(relays, run)

        assert fake.sent[1:] == [_refused(draft)]
        assert (len(_turns(session, run)), run.state_code) == (2, SessionState.IDLE)

    def test_the_drafts_definition_chats_share_the_bound(
        self,
        session: DbSession,
        answering: tuple[RelayService, _Answering, str],
        container: ServiceContainer,
        service_user: User,
        person: User,
    ) -> None:
        """The refusals are counted from the Turns that carried them,
        whichever of the draft's definition chats they went to (DB decision
        77): the draft archived under its first chat's second refusal and
        brought back, its next chat is sent the third, and after that turn's
        try nothing more."""
        relays, fake, name = answering
        draft, first = _called_chat(container, session, name, service_user, NO_SLUG)
        _send(relays, session, first, THE_BRIEF, author=service_user)
        for _ in range(2):
            _relay(relays, first)
        projects = container.project_service()
        for kind in (TransitionKind.ARCHIVED, TransitionKind.BROUGHT_BACK):
            projects.transition_as(person, draft.id, kind)
            clear_after_commit_callbacks()
        second = _definition_chat(
            session,
            draft,
            client_of(container, fake)
            .create_headless_session(ENV, HeadlessCreateRequest())
            .name,
        )
        _send(relays, session, second, "Go on.", author=person)

        for _ in range(2):
            _relay(relays, second)

        assert [turn.cause_code for turn in _turns(session, first)] == [
            TurnCause.PERSON,
            TurnCause.CREATE_REFUSAL,
            TurnCause.CREATE_REFUSAL,
        ]
        assert [turn.cause_code for turn in _turns(session, second)] == [
            TurnCause.PERSON,
            TurnCause.CREATE_REFUSAL,
        ]
        assert fake.sent[-2:] == ["Go on.", _refused(draft)]
        assert second.state_code is SessionState.IDLE
        session.refresh(draft)
        assert (draft.state_code, draft.unattended) == (ProjectState.DRAFT, True)

    def test_a_turn_a_person_stopped_creates_nothing(
        self,
        session: DbSession,
        relays: RelayService,
        container: ServiceContainer,
        fake_controller: ServedFakeController,
        controller_session: str,
        service_user: User,
        person: User,
    ) -> None:
        """F67.1: the chat's "Stopped" waits on the person who stopped it."""
        _environment_row(session, due=datetime.now(UTC) + STOP_AFTER)
        draft, run = _called_chat(container, session, controller_session, service_user)
        _send(relays, session, run, THE_BRIEF, author=service_user)
        _stopped(run, person)
        _turn_of(
            fake_controller, controller_session, raw_turn("turn_text"), "interrupted"
        )

        _relay(relays, run)

        session.refresh(draft)
        assert (draft.state_code, _since_birth(session, draft)) == (
            ProjectState.DRAFT,
            [],
        )
        assert (len(_turns(session, run)), run.state_code) == (
            1,
            SessionState.STOPPED,
        )

    def test_the_follow_ups_end_is_the_one_create_waits_for(
        self,
        session: DbSession,
        answering: tuple[RelayService, _Answering, str],
        container: ServiceContainer,
        service_user: User,
    ) -> None:
        """A later Turn in flight, the server's follow-up for held saves
        among them, is no turn end for Create; its own end is."""
        relays, fake, name = answering
        draft, run = _called_chat(container, session, name, service_user)
        _send(relays, session, run, THE_BRIEF, author=service_user)
        path = f"draft-{draft.number}/project.md"
        assert (
            container.ingest_service()
            .ingest(path, HELD_SAVE, None, _row(session), run)
            .held
        )

        _relay(relays, run)

        assert [turn.cause_code for turn in _turns(session, run)] == [
            TurnCause.PERSON,
            TurnCause.FOLLOW_UP,
        ]
        session.refresh(draft)
        assert draft.state_code is ProjectState.DRAFT
        container.ingest_service().ingest(
            path, CREATABLE.encode(), None, _row(session), run
        )

        _relay(relays, run)

        session.refresh(draft)
        assert _since_birth(session, draft) == [(TransitionKind.OPENED, UserKind.AGENT)]


class _Opened:
    """A listener of the slot's open event, counting its calls."""

    def __init__(self) -> None:
        self.calls = 0

    def __call__(self) -> None:
        self.calls += 1


def _opened(relays: RelayService) -> _Opened:
    """A listener of the relays' slot."""
    opened = _Opened()
    relays._slots.subscribe(opened)
    return opened


class TestRelayWorkItem:
    """A work item's turn's end (decision 44; DB Session State, F125)."""

    @pytest.mark.parametrize("outcome", ["success", "error", "interrupted"])
    def test_its_end_opens_the_slot_once_it_commits(
        self,
        session: DbSession,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        work_item: models.Session,
        outcome: FinishOutcome,
    ) -> None:
        """F143.4: a work item ending opens the gate."""
        _send(relays, session, work_item)
        opened = _opened(relays)
        _turn_of(fake_controller, controller_session, raw_turn("turn_text"), outcome)

        _relay(relays, work_item)

        assert work_item.state_code != SessionState.RUNNING
        assert opened.calls == 1

    @pytest.mark.parametrize(
        ("outcome", "result", "state", "error"),
        [
            ("error", "The tests failed.", SessionState.FAILED, "The tests failed."),
            ("error", "", SessionState.FAILED, "The turn ended in an error"),
            (
                "spawn-failure",
                "claude would not start",
                SessionState.FAILED,
                "claude would not start",
            ),
            ("ended", "", SessionState.FAILED, "The turn ended in an error"),
            ("interrupted", "", SessionState.STOPPED, None),
        ],
    )
    def test_a_turn_that_did_not_end_well_leaves_the_item_open_waiting_on_you(
        self,
        session: DbSession,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        project: Project,
        work_item: models.Session,
        engine_events: list[EngineEvent],
        outcome: FinishOutcome,
        result: str,
        state: SessionState,
        error: str | None,
    ) -> None:
        turn = _send(relays, session, work_item)
        _turn_of(
            fake_controller, controller_session, raw_turn("turn_text"), outcome, result
        )

        _relay(relays, work_item)

        # The badge counts it: the project's screens are read again (R20).
        assert _moves(engine_events)[-2:] == [
            WorkMoved(project.id, work_item.id),
            ProjectChanged(project.id),
        ]

        assert work_item.state_code == state
        assert turn.ended_at is not None
        assert turn.error == error
        # A turn's failure is its Turn's; the Session's error is a create's.
        assert work_item.error is None
        assert work_item.current_line is None
        assert _item_done(session, work_item) == (None, None, None)

    def test_a_turn_that_ended_well_makes_the_item_done(
        self,
        session: DbSession,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        project: Project,
        work_item: models.Session,
        engine_events: list[EngineEvent],
    ) -> None:
        turn = _send(relays, session, work_item)
        _turn_of(fake_controller, controller_session, raw_turn("turn_text"))
        engine_events.clear()

        _relay(relays, work_item)

        assert work_item.state_code == SessionState.IDLE
        assert turn.error is None
        assert _item_done(session, work_item) == (turn.ended_at, "turn_ended", None)
        assert ProjectChanged(project.id) in engine_events

    @pytest.mark.parametrize(
        ("outcome", "read"),
        [("success", True), ("error", False), ("interrupted", False)],
    )
    def test_a_run_that_ended_well_has_its_documents_read_once_it_commits(
        self,
        session: DbSession,
        container: ServiceContainer,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        project: Project,
        work_item: models.Session,
        outcome: FinishOutcome,
        read: bool,
    ) -> None:
        # A stopped or failed run's documents await the end of its Resume's.
        container.document_service().register(project, work_item, NOTES)
        _send(relays, session, work_item)
        _turn_of(fake_controller, controller_session, raw_turn("turn_text"), outcome)

        _relay(relays, work_item)

        # Its read loop waits for a STARTUP that never fires here, and a
        # second request of it is none.
        requested = not relays._supervisor.start_loop(
            READ_JOB, lambda handle: None, key=str(work_item.id)
        )
        assert requested is read
        # The job after its turn waits for the reads (design 3 D2).
        assert _jobs_after(session, work_item.id) == []

    @pytest.mark.parametrize(
        ("outcome", "jobs"),
        [
            ("success", [NEXT_TITLE]),
            ("error", []),
            ("ended", []),
            ("interrupted", []),
        ],
    )
    def test_a_run_that_registered_nothing_has_its_job_at_its_end_if_it_ended_well(
        self,
        session: DbSession,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        project: Project,
        work_item: models.Session,
        outcome: FinishOutcome,
        jobs: list[str],
    ) -> None:
        """Design 3 D2: a run whose turn failed, or was interrupted, waits
        on a person, and gets no job."""
        _send(relays, session, work_item)
        _turn_of(fake_controller, controller_session, raw_turn("turn_text"), outcome)

        _relay(relays, work_item)

        assert _jobs_after(session, work_item.id) == jobs

    def test_each_record_that_moves_its_line_moves_the_item_alone(
        self,
        session: DbSession,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        project: Project,
        work_item: models.Session,
        engine_events: list[EngineEvent],
    ) -> None:
        _send(relays, session, work_item)
        _turn_of(fake_controller, controller_session, raw_turn("turn_tool"))
        engine_events.clear()

        _relay(relays, work_item)

        moved = WorkMoved(project.id, work_item.id)
        # The tool call's block start, its `assistant` line, its result, the
        # text block's start and its `assistant` line move the line; the
        # `system`, `rate_limit_event` and `result` lines and the deltas do
        # not. The turn's end moves its state, and makes it done, placing the
        # job after it.
        assert _moves(engine_events) == [
            *[moved] * 5,
            ProjectChanged(project.id),
            WorkMoved(project.id, _job_after(session, work_item).id),
            moved,
        ]

    def test_a_calls_block_start_names_it_until_its_line_fills_its_input_in(
        self,
        session: DbSession,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        work_item: models.Session,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """P-48 (V16): the line between two tool calls names the one whose
        input streams in."""
        _send(relays, session, work_item)
        _turn_of(fake_controller, controller_session, raw_turn("turn_tool"))
        lines: list[Any] = []
        moved = relays._moved

        def seen(db: DbSession, run: models.Session, **kwargs: Any) -> None:
            lines.append(run.current_line)
            moved(db, run, **kwargs)

        monkeypatch.setattr(relays, "_moved", seen)

        _relay(relays, work_item)

        streaming, called = lines[:2]
        assert (streaming["state"], streaming["step"]) == (
            "working",
            {"tool": "Read", "input": None},
        )
        assert called == {
            "state": "working",
            "since": streaming["since"],
            "step": {"tool": "Read", "input": {"file_path": "/work/Example/README.md"}},
        }

    def test_a_resume_of_its_gone_controller_session_moves_the_item(
        self,
        session: DbSession,
        relays: RelayService,
        fake_controller: ServedFakeController,
        project: Project,
        work_item: models.Session,
        engine_events: list[EngineEvent],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        _send(relays, session, work_item)
        fake_controller.restart(ENV)
        fake_controller.set_status(ENV, "running")
        handle = LoopHandle(f"relay:{work_item.id}")
        resume = relays._resume

        def resume_once(*args: Any) -> None:
            resume(*args)
            handle._request_stop()

        monkeypatch.setattr(relays, "_resume", resume_once)
        engine_events.clear()

        relays.relay(work_item.id, handle)

        # The re-create leaves it idle, and the resume's Turn runs it again
        # on a line moved on: the browsers read the item and the project again
        # (F71).
        assert work_item.state_code == SessionState.RUNNING
        line = work_item.current_line
        assert line is not None and line["state"] == "thinking"
        assert _moves(engine_events) == [
            WorkMoved(project.id, work_item.id),
            ProjectChanged(project.id),
        ]

    def test_a_resume_of_its_gone_controller_session_moves_the_timeline(
        self,
        session: DbSession,
        container: ServiceContainer,
        relays: RelayService,
        fake_controller: ServedFakeController,
        project: Project,
        work_item: models.Session,
        engine_events: list[EngineEvent],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        _send(relays, session, work_item)
        gone = work_item.token_hash
        fake_controller.restart(ENV)
        fake_controller.set_status(ENV, "running")
        handle = LoopHandle(f"relay:{work_item.id}")
        resume = relays._resume

        def resume_once(*args: Any) -> None:
            resume(*args)
            handle._request_stop()

        monkeypatch.setattr(relays, "_resume", resume_once)
        engine_events.clear()

        relays.relay(work_item.id, handle)

        # Its new controller session is the one its row names.
        assert work_item.token_hash != gone
        timeline = container.view_service().timeline(project)
        [row] = json.loads(timeline.text)["items"]
        assert row["session"] == work_item.controller_session
        # The re-create leaves it idle and the resume runs it again, each
        # telling the hash it leaves: the last is the file's as committed.
        assert [
            event
            for event in engine_events
            if isinstance(event, TreeHashMoved)
            and event.path == tree_path(project, TIMELINE)
        ][-1:] == [TreeHashMoved(tree_path(project, TIMELINE), timeline.hash)]
        assert row["state"] == "running"

    @pytest.mark.parametrize(
        ("restart", "kinds", "result", "done"),
        [
            pytest.param(True, (), "", False, id="restart-empty"),
            pytest.param(True, (), "Carrying on.", True, id="restart-result-text"),
            pytest.param(True, ("text",), "", True, id="restart-text"),
            pytest.param(True, ("tool_use",), "", True, id="restart-tool-call"),
            pytest.param(False, (), "", True, id="resume-empty"),
        ],
    )
    def test_the_turn_its_restart_left_it_fails_it_only_when_it_came_back_empty(
        self,
        session: DbSession,
        container: ServiceContainer,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        project: Project,
        work_item: models.Session,
        restart: bool,
        kinds: tuple[str, ...],
        result: str,
        done: bool,
    ) -> None:
        """A person's Resume, "continue", ends as any turn ends (F67.2); the
        restart's turn that said nothing and called nothing fails the item,
        its documents unread until its Resume's run ends (F71)."""
        container.document_service().register(project, work_item, NOTES)
        message = (
            f"{RESTARTED} You registered no documents. Your brief again, whole:"
            f"\n\n{RESTART_BRIEF}"
            if restart
            else CONTINUE
        )
        turn = _send(relays, session, work_item, message)
        _turn_of(
            fake_controller, controller_session, _turn_saying(*kinds), result=result
        )

        _relay(relays, work_item)

        requested = not relays._supervisor.start_loop(
            READ_JOB, lambda handle: None, key=str(work_item.id)
        )
        assert requested is done
        if done:
            assert (work_item.state_code, turn.error) == (SessionState.IDLE, None)
            assert _item_done(session, work_item) == (turn.ended_at, "turn_ended", None)
        else:
            assert (work_item.state_code, turn.error) == (
                SessionState.FAILED,
                TURN_CAME_BACK_EMPTY,
            )
            assert work_item.error is None
            assert _item_done(session, work_item) == (None, None, None)
            assert _jobs_after(session, work_item.id) == []

    def test_a_send_to_a_stopped_item_moves_its_state(
        self,
        container: ServiceContainer,
        relays: RelayService,
        project: Project,
        work_item: models.Session,
        engine_events: list[EngineEvent],
    ) -> None:
        work_item.state_code = SessionState.STOPPED

        with scoped_session(container) as db:
            relays.send(db, work_item.id, CONTINUE, TurnCause.RESUME)

        assert work_item.state_code == SessionState.RUNNING
        assert _moves(engine_events) == [
            WorkMoved(project.id, work_item.id),
            ProjectChanged(project.id),
        ]

    def test_a_send_committed_before_the_turns_end_keeps_the_item_open(
        self,
        session: DbSession,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        work_item: models.Session,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        lines = raw_turn("turn_text")
        _send(relays, session, work_item, "One")
        _turn_of(fake_controller, controller_session, lines)
        sent: list[Turn] = []
        end_turn = relays._end_turn

        def send_first(*args: Any) -> None:
            sent.append(_send(relays, session, work_item, CONTINUE))
            end_turn(*args)

        monkeypatch.setattr(relays, "_end_turn", send_first)
        _relay(relays, work_item)
        monkeypatch.undo()

        assert work_item.state_code == SessionState.RUNNING
        assert _item_done(session, work_item) == (None, None, None)

        # The server's own turn stays inside the one item (F26.7).
        _turn_of(fake_controller, controller_session, lines)
        _relay(relays, work_item)

        [second] = sent
        assert work_item.state_code == SessionState.IDLE
        assert _item_done(session, work_item) == (
            second.ended_at,
            "turn_ended",
            None,
        )
        # The job after its turn is placed at the run's end alone.
        assert session.scalars(select(Item).order_by(Item.seq)).all() == [
            session.get_one(Item, work_item.id),
            session.get_one(Item, _job_after(session, work_item).id),
        ]


class TestRelayHaltedEnd:
    """A work item's turn that ends well while the halt file is wanted for
    it, a cooperative usage halt holding or its project paused, is not done:
    open, `idle`, waiting on nobody, its nudge owed (the ruling on a normal
    end; F135.3, F135.6, F141.3; DB 232; V23)."""

    @pytest.mark.parametrize("cause", ["week", "five-hour", "pause", "both"])
    def test_it_stays_open_its_nudge_owed_and_nothing_of_a_done_end_happens(
        self,
        session: DbSession,
        container: ServiceContainer,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        project: Project,
        work_item: models.Session,
        engine_events: list[EngineEvent],
        cause: str,
    ) -> None:
        container.document_service().register(project, work_item, NOTES)
        _usage(
            session,
            week=0.95 if cause in ("week", "both") else 0.5,
            five_hour=0.8 if cause == "five-hour" else 0.1,
        )
        project.paused = cause in ("pause", "both")
        session.flush()
        turn = _send(relays, session, work_item)
        opened = _opened(relays)
        _turn_of(fake_controller, controller_session, raw_turn("turn_text"))
        engine_events.clear()

        _relay(relays, work_item)

        assert work_item.state_code is SessionState.IDLE
        assert work_item.nudge_owed_at == turn.ended_at is not None
        assert (turn.error, work_item.current_line) == (None, None)
        assert _item_done(session, work_item) == (None, None, None)
        # Its documents await the end of the run, and the job after it too.
        assert relays._supervisor.start_loop(
            READ_JOB, lambda handle: None, key=str(work_item.id)
        )
        assert _jobs_after(session, work_item.id) == []
        # Its slot opens, and its halt file goes (`WorkSlots.left`); its
        # line moves, and no job after it is placed.
        assert opened.calls == 1
        assert _moves(engine_events)[-2:] == [
            WorkMoved(project.id, work_item.id),
            ProjectChanged(project.id),
        ]

    @pytest.mark.parametrize(
        ("outcome", "state"),
        [("error", SessionState.FAILED), ("interrupted", SessionState.STOPPED)],
    )
    def test_a_turn_that_did_not_end_well_owes_no_nudge(
        self,
        session: DbSession,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        project: Project,
        work_item: models.Session,
        outcome: FinishOutcome,
        state: SessionState,
    ) -> None:
        """It waits on a person, as it does today (F125, F67)."""
        _usage(session, week=0.95)
        project.paused = True
        session.flush()
        _send(relays, session, work_item)
        _turn_of(fake_controller, controller_session, raw_turn("turn_text"), outcome)

        _relay(relays, work_item)

        assert (work_item.state_code, work_item.nudge_owed_at) == (state, None)

    def test_under_no_new_work_it_is_done_as_today(
        self,
        session: DbSession,
        container: ServiceContainer,
        relays: RelayService,
        supervise: Supervise,
        fake_controller: ServedFakeController,
        controller_session: str,
        project: Project,
        work_item: models.Session,
    ) -> None:
        """No file is written under no new work: a running work item goes
        on to its end (F135.6)."""
        _no_new_work(container, supervise)
        _usage(session, week=0.95, five_hour=0.8)
        turn = _send(relays, session, work_item)
        _turn_of(fake_controller, controller_session, raw_turn("turn_text"))

        _relay(relays, work_item)

        assert (work_item.state_code, work_item.nudge_owed_at) == (
            SessionState.IDLE,
            None,
        )
        assert _item_done(session, work_item) == (turn.ended_at, "turn_ended", None)
        assert _jobs_after(session, work_item.id) == [NEXT_TITLE]

    @pytest.mark.parametrize("cause", ["halt", "pause"])
    def test_a_jobs_turn_ends_done_as_today_with_no_nudge(
        self,
        session: DbSession,
        container: ServiceContainer,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        project: Project,
        cause: str,
    ) -> None:
        """No halt holds a job (F135); a job's turn under the pause runs to
        its end, done (F141.3)."""
        run, _, _ = _done_run(session, container, project)
        job = _pass_of(session, container, project, run, controller_session)
        if cause == "halt":
            _usage(session, week=0.95, five_hour=0.8)
        else:
            project.paused = True
            session.flush()
        turn = _send(relays, session, job, "/pre-rule")
        _turn_of(fake_controller, controller_session, raw_turn("turn_text"))

        _relay(relays, job)

        assert (job.state_code, job.nudge_owed_at) == (SessionState.IDLE, None)
        assert _item_done(session, job) == (turn.ended_at, "turn_ended", None)

    def test_a_clarification_runs_reply_is_its_halted_turns_final_text_kept_at_its_end(
        self,
        session: DbSession,
        container: ServiceContainer,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        controller_client: ControllerClient,
        project: Project,
    ) -> None:
        """DB 255: written once, at the turn end that carries its final
        text; the nudge's turn, ended with nothing holding, makes the run
        done and replaces it not."""
        run, _, _ = _done_run(session, container, project)
        asking = _pass_of(session, container, project, run, None)
        carrying_on = _carrying_on(controller_client, CAMP)
        clarifying = _agent_session(session, project, carrying_on)
        clarifying.conversation_id = CAMP
        session.flush()
        container.record_service().place_work(
            project, clarifying, "Clarify cut-over.md"
        )
        session.add(ClarificationRun(id=clarifying.id, pass_id=asking.id))
        session.flush()
        _usage(session, week=0.95)
        halted = _send(relays, session, clarifying, "Pilot asks about …")
        _turn_of(fake_controller, carrying_on, raw_turn("turn_text"), result=REPLY)
        _relay(relays, clarifying)
        [clarification] = _clarifications(session, asking)
        assert (clarification.reply, clarification.replied_at) == (
            REPLY,
            halted.ended_at,
        )
        assert _jobs_after(session, clarifying.id) == []

        _usage(session, week=0.5)
        # The nudge's turn, as its send leaves the Session.
        clarifying.nudge_owed_at = None
        session.flush()
        nudged = _send(relays, session, clarifying, "The subscription quota ran out.")
        _turn_of(
            fake_controller,
            carrying_on,
            raw_turn("turn_text"),
            result="Nothing is left.",
        )
        _relay(relays, clarifying)

        [clarification] = _clarifications(session, asking)
        assert (clarification.reply, clarification.replied_at) == (
            REPLY,
            halted.ended_at,
        )
        assert _item_done(session, clarifying) == (
            nudged.ended_at,
            "turn_ended",
            None,
        )
        assert _jobs_after(session, clarifying.id) == ["Deciding what is next"]


LIMIT = "Weekly limit reached ∙ resets Jan 4, 12am"


def _wall_lines(sign: str) -> list[str]:
    """The invented turn at the wall, its stream showing it by `sign`: its
    `rate_limit_event` and its `result` line, the event alone, or the result's
    limit error alone."""
    dropped = {"both": None, "event": "result", "result": "rate_limit_event"}[sign]
    return [
        line for line in raw_turn("turn_wall") if json.loads(line)["type"] != dropped
    ]


class TestRelayWall:
    """A work item's or a job's turn that ends in error, its stream showing
    the quota wall, is `failed` with its nudge owed from its end, and a pass
    puts no question to the writer then; a chat's never is (the ruling on the
    wall; F135.3; DB 232, 254; V24, V25)."""

    @pytest.mark.parametrize("sign", ["both", "event", "result"])
    def test_a_work_items_turn_dead_at_the_wall_fails_its_nudge_owed(
        self,
        session: DbSession,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        work_item: models.Session,
        sign: str,
    ) -> None:
        turn = _send(relays, session, work_item)
        opened = _opened(relays)
        _turn_of(fake_controller, controller_session, _wall_lines(sign), "error", LIMIT)

        _relay(relays, work_item)

        assert work_item.state_code is SessionState.FAILED
        assert work_item.nudge_owed_at == turn.ended_at is not None
        assert turn.error == LIMIT
        assert _item_done(session, work_item) == (None, None, None)
        assert opened.calls == 1

    def test_a_turn_that_ended_well_after_a_window_was_rejected_is_done_as_today(
        self,
        session: DbSession,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        work_item: models.Session,
    ) -> None:
        turn = _send(relays, session, work_item)
        _turn_of(fake_controller, controller_session, _wall_lines("event"))

        _relay(relays, work_item)

        assert (work_item.state_code, work_item.nudge_owed_at) == (
            SessionState.IDLE,
            None,
        )
        assert _item_done(session, work_item) == (turn.ended_at, "turn_ended", None)

    def test_a_chats_turn_at_the_wall_is_never_flagged(
        self,
        session: DbSession,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        idle: models.Session,
    ) -> None:
        """The ruling on a chat: the person sees its turn fail and sends
        again."""
        _project_chat(session, idle)
        _send(relays, session, idle)
        _turn_of(
            fake_controller, controller_session, raw_turn("turn_wall"), "error", LIMIT
        )

        _relay(relays, idle)

        assert (idle.state_code, idle.nudge_owed_at) == (SessionState.IDLE, None)

    @pytest.mark.parametrize(
        ("outcome", "state"),
        [("success", SessionState.IDLE), ("error", SessionState.FAILED)],
    )
    def test_a_pass_dead_at_the_wall_asks_its_writer_once_its_nudges_run_ends(
        self,
        session: DbSession,
        container: ServiceContainer,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        project: Project,
        outcome: FinishOutcome,
        state: SessionState,
    ) -> None:
        """DB 254: one clarification run, placed at the end of the run the
        nudge continues, whether that run ends well or fails."""
        run, cut_over, _ = _done_run(session, container, project)
        asking = _pass_of(session, container, project, run, controller_session)
        walled = _send(relays, session, asking, "/pre-rule")
        container.pilot_store_service().ask_writer(
            Brain(asking.id, project.id, "job"), f"{cut_over.id}/D1", "Which Friday?"
        )
        _turn_of(
            fake_controller, controller_session, raw_turn("turn_wall"), "error", LIMIT
        )
        _relay(relays, asking)
        assert asking.state_code is SessionState.FAILED
        assert asking.nudge_owed_at == walled.ended_at is not None
        assert _clarifications(session, asking) == []

        # The nudge's turn, as its send leaves the Session.
        asking.nudge_owed_at = None
        session.flush()
        _send(relays, session, asking, "The subscription quota ran out.")
        _turn_of(
            fake_controller,
            controller_session,
            raw_turn("turn_text"),
            outcome,
            "The tests failed.",
        )
        _relay(relays, asking)

        assert (asking.state_code, asking.nudge_owed_at) == (state, None)
        assert len(_clarifications(session, asking)) == 1


def _stopped(run: models.Session, person: User | None = None) -> datetime:
    """`run` stopped under its turn, as a Stop writes it; the stop's time."""
    at = datetime.now(UTC)
    run.state_code = SessionState.STOPPED
    run.stopped_at = at
    run.stopped_by_user_id = None if person is None else person.id
    run.current_line = None
    return at


def _closed_for_good(
    container: ServiceContainer,
    project: Project,
    run: models.Session,
    person: User,
) -> None:
    """`run`'s work item closed for good by `person` (DB 345)."""
    container.record_service().close_work(
        project, run.id, person, "close Renaming the badge"
    )


def _read_requested(relays: RelayService, run: models.Session) -> bool:
    """Whether the run's read loop was requested: it waits for a STARTUP that
    never fires here, and a second request of it is none."""
    return not relays._supervisor.start_loop(
        READ_JOB, lambda handle: None, key=str(run.id)
    )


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


class _Settling(ServedFakeController):
    """The fake, where each read of an environment first meets the next of
    `script` — the status it moves to, or None for the environment gone — and
    is answered at once, wait or not."""

    def __init__(self, keepalive_seconds: float) -> None:
        super().__init__(keepalive_seconds)
        self.script: list[EnvironmentStatus | None] = []

    def _get_environment(self, request: Request, env_id: str) -> Response:
        if self.script:
            status = self.script.pop(0)
            if status is None:
                self.remove_environment(env_id)
            else:
                self.set_status(env_id, status)
        environ = dict(request.environ, QUERY_STRING="")
        return super()._get_environment(Request(environ), env_id)


def _servers(db: DbSession, run: models.Session) -> list[tuple[int | None, Any]]:
    """The Session's `server` records: each one's Turn and payload."""
    return [
        (stored.turn, stored.record.payload)
        for stored in _records(db, run.id)
        if stored.record.kind_code == RecordKind.SERVER
    ]


def _stopped_by_its_environment(
    run: models.Session, turn: Turn, cause: StopCause, reason: str
) -> list[tuple[int | None, Any]]:
    """`run` stopped as a stop made elsewhere leaves it, its turn `turn` ended
    by the server; the `server` record that ended it."""
    assert run.state_code == SessionState.STOPPED
    assert turn.ended_at is not None and turn.error is None
    assert (run.stopped_at, run.stopped_by_user_id) == (turn.ended_at, None)
    assert run.turn_ended_at == turn.ended_at
    assert run.current_line is None
    return [
        (1, {"type": ENVIRONMENT_STOPPED, "cause": cause, "reason": reason}),
    ]


class TestEnvironmentUnderATurn:
    """An environment that restarts, or is stopped elsewhere, under a work
    item's turn (F71, F26.1, F69.2; design 2 §9.6; V06, V19)."""

    @pytest.fixture
    def fake_controller(self) -> Iterator[_Settling]:
        fake = _Settling(keepalive_seconds=0.2)
        try:
            yield fake
        finally:
            fake.close()

    @pytest.fixture
    def turn(
        self, session: DbSession, relays: RelayService, work_item: models.Session
    ) -> Turn:
        """The work item's turn, in flight."""
        return _send(relays, session, work_item)

    @pytest.mark.parametrize(
        ("status", "cause"),
        [
            ("stopped", StopCause.ENVIRONMENT_STOPPED),
            ("deleting", StopCause.ENVIRONMENT_DELETING),
        ],
    )
    def test_an_environment_that_settles_stopped_stops_the_item(
        self,
        container: ServiceContainer,
        session: DbSession,
        relays: RelayService,
        fake_controller: _Settling,
        project: Project,
        work_item: models.Session,
        turn: Turn,
        engine_events: list[EngineEvent],
        status: EnvironmentStatus,
        cause: StopCause,
    ) -> None:
        fake_controller.set_status(ENV, status)
        engine_events.clear()

        _relay(relays, work_item)

        reason = f"environment {ENV} is {status}"
        assert _servers(session, work_item) == _stopped_by_its_environment(
            work_item, turn, cause, reason
        )
        assert [
            stored.record.kind_code
            for stored in _records(session, work_item.id)
            if stored.record.kind_code == RecordKind.RESULT
        ] == []
        # It waits on you, open, as a Stop leaves it.
        assert _item_done(session, work_item) == (None, None, None)
        work = container.timeline_service().work(work_item.id)
        assert (work.state, work.stopped_cause, work.stopped_by) == (
            SessionState.STOPPED,
            cause,
            None,
        )
        assert work.stopped_at == turn.ended_at
        assert _row(session).stop_due_at is not None
        assert _moves(engine_events) == [
            WorkMoved(project.id, work_item.id),
            ProjectChanged(project.id),
        ]

    def test_the_stop_hands_the_block_the_items_run_held(
        self,
        container: ServiceContainer,
        session: DbSession,
        relays: RelayService,
        fake_controller: _Settling,
        project: Project,
        work_item: models.Session,
        turn: Turn,
    ) -> None:
        block = _claimed_by(session, container, project, work_item)
        fake_controller.set_status(ENV, "stopped")

        _relay(relays, work_item)

        assert work_item.state_code == SessionState.STOPPED
        session.expire_all()
        assert session.get_one(Block, block.id).handed_at == turn.ended_at

    def test_a_closed_runs_turn_its_environment_stopped_under_is_read(
        self,
        container: ServiceContainer,
        session: DbSession,
        relays: RelayService,
        fake_controller: _Settling,
        project: Project,
        work_item: models.Session,
        turn: Turn,
        person: User,
    ) -> None:
        """DB 349: stopped and closed for good under its turn, which its
        environment's stop then ends with no `result`."""
        container.document_service().register(project, work_item, NOTES)
        _stopped(work_item, person)
        _closed_for_good(container, project, work_item, person)
        fake_controller.set_status(ENV, "stopped")

        _relay(relays, work_item)

        assert turn.ended_at is not None
        assert _read_requested(relays, work_item)

    def test_a_stop_made_elsewhere_opens_the_slot_once_it_commits(
        self,
        session: DbSession,
        relays: RelayService,
        fake_controller: _Settling,
        work_item: models.Session,
        turn: Turn,
    ) -> None:
        """F143.4: a work item ending opens the gate."""
        fake_controller.set_status(ENV, "stopped")
        opened = _opened(relays)

        _relay(relays, work_item)

        assert work_item.state_code == SessionState.STOPPED
        assert opened.calls == 1

    def test_an_environment_the_resume_does_not_find_is_gone_and_stops_the_item(
        self,
        session: DbSession,
        relays: RelayService,
        fake_controller: _Settling,
        controller_session: str,
        work_item: models.Session,
        turn: Turn,
    ) -> None:
        fake_controller.remove_environment(ENV)

        _relay(relays, work_item)

        [(at, payload)] = _servers(session, work_item)
        reason = payload["reason"]
        assert f"404 not-found: no environment {ENV}" in reason
        assert [(at, payload)] == _stopped_by_its_environment(
            work_item, turn, StopCause.ENVIRONMENT_GONE, reason
        )
        # Nothing of the resume is written: no `session-gone`, no next Turn.
        assert work_item.controller_session == controller_session
        assert work_item.turns == 1

    def test_an_environment_gone_while_waited_for_stops_the_item(
        self,
        session: DbSession,
        relays: RelayService,
        fake_controller: _Settling,
        work_item: models.Session,
        turn: Turn,
    ) -> None:
        fake_controller.set_status(ENV, "stopping")
        fake_controller.script = [None]

        _relay(relays, work_item)

        [(at, payload)] = _servers(session, work_item)
        reason = payload["reason"]
        assert "404 not-found" in reason
        assert [(at, payload)] == _stopped_by_its_environment(
            work_item, turn, StopCause.ENVIRONMENT_GONE, reason
        )

    def test_a_restart_says_so_on_the_items_line_once(
        self,
        session: DbSession,
        relays: RelayService,
        fake_controller: _Settling,
        project: Project,
        work_item: models.Session,
        turn: Turn,
        engine_events: list[EngineEvent],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        fake_controller.set_status(ENV, "starting")
        fake_controller.script = ["provisioning", "starting", "stopped"]
        lines: list[Any] = []
        stopped_elsewhere = relays._stopped_elsewhere

        def seen_first(*args: Any) -> None:
            lines.append(work_item.current_line)
            stopped_elsewhere(*args)

        monkeypatch.setattr(relays, "_stopped_elsewhere", seen_first)
        engine_events.clear()

        _relay(relays, work_item)

        text = "Env-A is restarting…"
        [line] = lines
        assert (line["state"], line["text"]) == ("starting", text)
        [restarting, _stop] = _servers(session, work_item)
        assert restarting == (1, {"type": RESTARTING, "text": text})
        moved = WorkMoved(project.id, work_item.id)
        assert _moves(engine_events) == [moved, moved, ProjectChanged(project.id)]

    def test_a_stopping_environment_is_no_restart(
        self,
        session: DbSession,
        relays: RelayService,
        fake_controller: _Settling,
        work_item: models.Session,
        turn: Turn,
    ) -> None:
        fake_controller.set_status(ENV, "stopping")
        fake_controller.script = ["stopping", "stopped"]

        _relay(relays, work_item)

        assert [payload["type"] for _, payload in _servers(session, work_item)] == [
            ENVIRONMENT_STOPPED
        ]

    def test_a_session_stopped_already_keeps_its_stop_and_its_turn_ends(
        self,
        container: ServiceContainer,
        session: DbSession,
        relays: RelayService,
        fake_controller: _Settling,
        project: Project,
        work_item: models.Session,
        turn: Turn,
        person: User,
        engine_events: list[EngineEvent],
    ) -> None:
        at = _stopped(work_item, person)
        fake_controller.set_status(ENV, "stopped")
        engine_events.clear()

        _relay(relays, work_item)

        assert turn.ended_at is not None
        assert work_item.state_code == SessionState.STOPPED
        assert (work_item.stopped_at, work_item.stopped_by_user_id) == (at, person.id)
        assert _servers(session, work_item) == [
            (
                1,
                {
                    "type": ENVIRONMENT_STOPPED,
                    "cause": StopCause.ENVIRONMENT_STOPPED,
                    "reason": f"environment {ENV} is stopped",
                },
            )
        ]
        # Its stop is the person's: its line names no other cause.
        assert container.timeline_service().work(work_item.id).stopped_cause is None
        assert ProjectChanged(project.id) not in engine_events

    def test_the_stop_lets_go_of_the_documents_it_was_writing(
        self,
        session: DbSession,
        container: ServiceContainer,
        relays: RelayService,
        fake_controller: _Settling,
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
        fake_controller.set_status(ENV, "stopped")

        _relay(relays, work_item)

        assert draft.writing_session_id is None
        versions = session.scalars(
            select(DocumentVersion.cause_code)
            .where(DocumentVersion.document_id == draft.id)
            .order_by(DocumentVersion.number)
        ).all()
        assert versions == [VersionCause.BORN, VersionCause.TURN]

    def test_an_environment_that_settles_error_stops_the_item(
        self,
        container: ServiceContainer,
        session: DbSession,
        relays: RelayService,
        fake_controller: _Settling,
        project: Project,
        work_item: models.Session,
        turn: Turn,
        engine_events: list[EngineEvent],
    ) -> None:
        """P-46 as D2 rules it (V15): a fourth stop made elsewhere, the slot
        open at once."""
        fake_controller.set_status(ENV, "starting")
        fake_controller.script = ["starting", "error"]
        opened = _opened(relays)
        engine_events.clear()

        _relay(relays, work_item)

        [restarting, stop] = _servers(session, work_item)
        assert restarting[1]["type"] == RESTARTING
        assert [stop] == _stopped_by_its_environment(
            work_item,
            turn,
            StopCause.ENVIRONMENT_ERROR,
            f"environment {ENV} is in error",
        )
        work = container.timeline_service().work(work_item.id)
        assert (work.state, work.stopped_cause, work.stopped_by) == (
            SessionState.STOPPED,
            StopCause.ENVIRONMENT_ERROR,
            None,
        )
        assert opened.calls == 1
        assert _row(session).stop_due_at is not None
        assert ProjectChanged(project.id) in engine_events


def _project_chat(db: DbSession, run: models.Session) -> None:
    """`run` a project chat's Session, its Chat open."""
    run.kind_code = "chat"
    db.flush()
    db.add(
        Chat(
            id=run.id,
            project_id=run.project_id,
            session_kind_code="chat",
            kind_code=ChatKind.PROJECT,
        )
    )
    db.flush()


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


@pytest.mark.usefixtures("probe_use")
class TestRelayOfAUseOnNoProject:
    """A use added as a module of its own, its answers naming no project, is
    sent to and stopped as the relay asks it, with no change to the relay:
    none of its acts takes a project's row or tells a project (design 7
    decisions 1 and 7; F184.7)."""

    @pytest.mark.parametrize("failure", [None, "unreachable"])
    def test_its_send_takes_no_projects_row(
        self,
        session: DbSession,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        idle: models.Session,
        person: User,
        failure: str | None,
    ) -> None:
        idle.kind_code, idle.project_id = PROBE_KIND, None
        session.flush()
        if failure is not None:
            fake_controller.unreachable(ENV)

        with sent(session) as statements:
            turn = _send(relays, session, idle, "Book the hall", author=person)

        assert (turn.error is None) is (failure is None)
        assert row_locks(statements, "projects") == []

    def test_its_failed_send_tells_no_project(
        self,
        session: DbSession,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        idle: models.Session,
        person: User,
        engine_events: list[EngineEvent],
    ) -> None:
        idle.kind_code, idle.project_id = PROBE_KIND, None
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
        assert engine_events == []

    def test_its_stop_under_its_turn_takes_no_projects_row_and_tells_no_project(
        self,
        session: DbSession,
        relays: RelayService,
        controller_session: str,
        idle: models.Session,
        person: User,
        engine_events: list[EngineEvent],
    ) -> None:
        idle.kind_code, idle.project_id = PROBE_KIND, None
        session.flush()
        turn = _send(relays, session, idle, "Book the hall", author=person)
        opening = _opening(session, idle.id)
        assert opening is not None

        with sent(session) as statements:
            relays._stopped_elsewhere(opening, StopCause.ENVIRONMENT_GONE, "gone")

        assert row_locks(statements, "projects") == []
        assert session.get_one(Turn, turn.id).ended_at is not None
        assert idle.state_code == SessionState.STOPPED
        assert engine_events == []

    @pytest.mark.parametrize(
        ("outcome", "state"),
        [
            ("success", SessionState.IDLE),
            ("error", SessionState.IDLE),
            ("interrupted", SessionState.STOPPED),
        ],
    )
    def test_its_turns_end_takes_no_projects_row_and_tells_no_project(
        self,
        session: DbSession,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        idle: models.Session,
        person: User,
        engine_events: list[EngineEvent],
        outcome: FinishOutcome,
        state: SessionState,
    ) -> None:
        """The relay's own end: the Session `idle`, or `stopped` when
        interrupted, and nothing its use does not ask for."""
        idle.kind_code, idle.project_id = PROBE_KIND, None
        session.flush()
        turn = _send(relays, session, idle, "Book the hall", author=person)
        _turn_of(fake_controller, controller_session, raw_turn("turn_text"), outcome)

        with sent(session) as statements:
            _relay(relays, idle)

        assert row_locks(statements, "projects") == []
        assert session.get_one(Turn, turn.id).ended_at is not None
        assert idle.state_code == state
        assert [t.id for t in _turns(session, idle)] == [turn.id]
        assert engine_events == []


class TestRelaySkip:
    @pytest.fixture
    def replaying(self, container: ServiceContainer) -> Iterator[_Replaying]:
        fake = _Replaying(keepalive_seconds=0.2)
        client_of(container, fake)
        try:
            yield fake
        finally:
            fake.close()

    def test_a_line_the_record_has_is_skipped_and_wakes_the_hub(
        self,
        session: DbSession,
        container: ServiceContainer,
        supervise: Supervise,
        replaying: _Replaying,
        project: Project,
        person: User,
        connect: Any,
    ) -> None:
        relays, _ = _relay_service(container, supervise)
        name = _headless(replaying, container.controller_client())
        _environment_row(session)
        run = _agent_session(session, project, name)
        turn = _send(relays, session, run, author=person)
        lines = raw_turn("turn_tool")
        offsets = _turn_of(replaying, name, lines)
        connection = connect(run)
        # Another process's relay committed these: no wake here.
        for offset, payload in _recorded(lines, offsets)[:3]:
            container.session_record_service().append(
                run.id,
                RecordKind.CLAUDE,
                payload=payload,
                turn_id=turn.id,
                raw_offset=offset,
                controller_session=name,
            )
        clear_after_commit_callbacks()

        _relay(relays, run)

        assert _claude(session, run.id) == _recorded(lines, offsets)
        seqs = [
            frame["data"]["seq"]
            for frame in _frames(connection)
            if frame["frame"] == "record"
        ]
        assert seqs == list(range(2, len(_records(session, run.id)) + 1))


def _committed_session(
    container: ServiceContainer, controller_session: str
) -> tuple[uuid.UUID, uuid.UUID]:
    """A person, and an idle Session of theirs on the fake's headless session,
    committed; their ids."""
    with scoped_session(container) as db:
        store_environment(db)
        person = User(
            kind_code=UserKind.PERSON,
            subject=SUBJECT,
            handle="ada",
            name="Ada Example",
            avatar_slot=1,
        )
        db.add(person)
        db.flush()
        project = Project(created_by_user_id=person.id)
        db.add(project)
        _environment_row(db)
        run = _agent_session(db, project, controller_session)
        return run.id, person.id


def _send_committed(
    container: ServiceContainer,
    relays: RelayService,
    run_id: uuid.UUID,
    author_id: uuid.UUID,
) -> None:
    with scoped_session(container) as db:
        turn = relays.send(
            db,
            run_id,
            "Rename the badge",
            TurnCause.PERSON,
            words=Words(author_id, "Rename the badge"),
        )
        assert turn.error is None


def _committed_wait_run(
    container: ServiceContainer, controller_session: str
) -> tuple[uuid.UUID, uuid.UUID, uuid.UUID]:
    """A person, an open project, its timed wait and the wait's run, an idle
    `wait_fired` job on the fake's headless session, committed: the run's
    id, the wait's and the person's."""
    with scoped_session(container) as db:
        store_environment(db)
        person = User(
            kind_code=UserKind.PERSON,
            subject=SUBJECT,
            handle="ada",
            name="Ada Example",
            avatar_slot=1,
        )
        db.add(person)
        db.flush()
        project = Project(
            created_by_user_id=person.id,
            state_code=ProjectState.OPEN,
            slug="camp",
            name="Camp",
        )
        db.add(project)
        _environment_row(db)
        run = models.Session(
            project_id=project.id,
            environment_id=ENV,
            kind_code="job",
            cwd="/work/PilotProjects",
            controller_session=controller_session,
            token_hash=uuid.uuid4().hex,
            state_code=SessionState.IDLE,
        )
        db.add(run)
        db.flush()
        wait = container.wait_service().add_timed_wait(
            project, run, "The release", datetime.now(UTC) + timedelta(hours=1), None
        )
        container.record_service().place_work(
            project,
            run,
            "Checking the wait",
            trigger=WorkTrigger.WAIT_FIRED,
            trigger_item_id=wait.id,
        )
        return run.id, wait.id, person.id


def _bearer(container: ServiceContainer, run_id: uuid.UUID) -> None:
    """The Session's bearer `TOKEN`, committed."""
    with scoped_session(container) as db:
        db.get_one(models.Session, run_id).token_hash = token_hash(TOKEN)


def _written_turn(container: ServiceContainer, run_id: uuid.UUID) -> int:
    """The Session `starting` with its first Turn written before its send,
    as a start writes its brief, committed; the Turn's id."""
    with scoped_session(container) as db:
        run = db.get_one(models.Session, run_id)
        run.state_code = SessionState.STARTING
        run.turns = 1
        written = Turn(
            session_id=run_id,
            seq=1,
            message="Check the wait",
            started_at=datetime.now(UTC),
            cause_code=TurnCause.BRIEF,
        )
        db.add(written)
        db.flush()
        return written.id


def _turn_sent(container: ServiceContainer, relays: RelayService, turn_id: int) -> None:
    with scoped_session(container) as db:
        assert relays.send_turn(db, turn_id).error is None


def _held_after_the_controllers_202(
    monkeypatch: pytest.MonkeyPatch,
) -> tuple[threading.Event, threading.Event]:
    """Each send held once the controller has its turn, before its
    transaction goes on: set the first event then, and wait for the second."""
    holding, release = threading.Event(), threading.Event()
    for method in ("_deliver_resuming", "_deliver_once"):
        delivered = getattr(RelayService, method)

        def held(self: RelayService, *args: Any, delivered: Any = delivered) -> None:
            delivered(self, *args)
            holding.set()
            assert release.wait(WAIT_SECONDS)

        monkeypatch.setattr(RelayService, method, held)
    return holding, release


def _close_wait(
    container: ServiceContainer, run_id: uuid.UUID, wait_id: uuid.UUID
) -> None:
    """The run's own `done` on its wait, through pilot-store."""
    with scoped_session(container) as db:
        run = db.get_one(models.Session, run_id)
        container.pilot_store_service().mark(
            Brain(run.id, run.project_id, run.kind_code),
            wait_id,
            "done",
            None,
            None,
            note="Read the release notes at noon; the deploy started.",
        )


def _closed_by(container: ServiceContainer, wait_id: uuid.UUID) -> tuple[Any, ...]:
    with scoped_session(container) as db:
        wait = db.get_one(Item, wait_id)
        return wait.done_cause_code, wait.consumed_session_id


def _read(container: ServiceContainer, run_id: uuid.UUID) -> models.Session:
    with scoped_session(container) as db:
        run = db.get_one(models.Session, run_id)
        db.expunge(run)
        return run


def _claude_committed(
    container: ServiceContainer, run_id: uuid.UUID
) -> list[tuple[int | None, Any]]:
    with scoped_session(container) as db:
        return _claude(db, run_id)


class TestRelayLoop:
    @pytest.fixture
    def loop_log(self) -> Iterator[LogWaiter]:
        with listening(SUPERVISOR_LOGGER) as waiter:
            yield waiter

    @pytest.fixture
    def running(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        supervise: Supervise,
    ) -> tuple[RelayService, str, uuid.UUID, uuid.UUID]:
        """The relays after STARTUP, its reconciles run, on a database of their
        own, and an idle Session: the service, the controller session's name,
        the Session's id and its person's. A reconcile run after the test
        commits a turn in flight starts a relay of its own for it."""
        container = committed_app.container
        relays, coordinator = _relay_service(container, supervise)
        name = _headless(fake_controller, committed_controller_client)
        run_id, person_id = _committed_session(container, name)
        coordinator.fire_startup()
        reconciled(relays._supervisor)
        return relays, name, run_id, person_id

    def test_a_send_that_re_created_its_gone_session_goes_out_once_its_token_commits(
        self,
        committed_app: Flask,
        supervise: Supervise,
        loop_log: LogWaiter,
    ) -> None:
        """R17: the new session's first tool call finds its token's hash (V17)."""
        container = committed_app.container
        fake = _SendWatched(keepalive_seconds=0.2)
        try:
            client = client_of(container, fake)
            relays, coordinator = _relay_service(container, supervise, MCP_URL)
            name = _headless(fake, client)
            run_id, person_id = _committed_session(container, name)
            before = _read(container, run_id).token_hash
            coordinator.fire_startup()
            client.end_session(ENV, name)
            hashes: list[str] = []
            fake.on_send = lambda to: hashes.append(_read(container, run_id).token_hash)

            _send_committed(container, relays, run_id, person_id)

            loop_log.wait_for(rf"Loop relay:{run_id} started")
            wait_until(lambda: bool(hashes), "the message sent anew")
            created = _read(container, run_id)
            _turn_of(fake, created.controller_session or "", raw_turn("turn_text"))
            _idle(container, run_id)
        finally:
            fake.close()

        # Nothing went to the gone session: its read found none.
        assert hashes == [created.token_hash]
        assert created.token_hash != before

    def test_a_work_items_run_that_ends_well_has_its_documents_read(
        self,
        committed_app: Flask,
        fake_controller: ServedFakeController,
        running: tuple[RelayService, str, uuid.UUID, uuid.UUID],
        loop_log: LogWaiter,
    ) -> None:
        container = committed_app.container
        relays, name, run_id, person_id = running
        fake_controller.put_file(ENV, NOTES, b"# Notes\n\nThe lake.\n")
        with scoped_session(container) as db:
            run = db.get_one(models.Session, run_id)
            project = db.get_one(Project, run.project_id)
            container.record_service().place_work(project, run, "Renaming the badge")
            item_id = container.document_service().register(project, run, NOTES).item.id
        _send_committed(container, relays, run_id, person_id)
        loop_log.wait_for(rf"Loop relay:{run_id} started")

        _turn_of(fake_controller, name, raw_turn("turn_text"))

        loop_log.wait_for(rf"Loop read:{run_id} ended")
        with scoped_session(container) as db:
            document = db.get_one(Document, item_id)
            assert document.published_text == "# Notes\n\nThe lake.\n"

    def test_a_workers_turn_end_takes_the_projects_row_before_the_sessions(
        self,
        committed_app: Flask,
        fake_controller: ServedFakeController,
        running: tuple[RelayService, str, uuid.UUID, uuid.UUID],
        loop_log: LogWaiter,
    ) -> None:
        # The start's lock order (P-45; slice 025's ruling on A1): the job
        # after its turn is placed under the project's row, taken first.
        container = committed_app.container
        relays, name, run_id, person_id = running
        with scoped_session(container) as db:
            run = db.get_one(models.Session, run_id)
            project_id = run.project_id
            container.record_service().place_work(
                db.get_one(Project, project_id), run, "Renaming the badge"
            )
        _send_committed(container, relays, run_id, person_id)
        loop_log.wait_for(rf"Loop relay:{run_id} started")
        with committed_app.app_context():
            engine = extensions.db.engine

        with engine.connect() as holder:
            holder.execute(
                sql("SELECT id FROM projects WHERE id = :id FOR KEY SHARE"),
                {"id": project_id},
            )
            _turn_of(fake_controller, name, raw_turn("turn_text"))
            wait_until(lambda: lock_waits(container) == 1, "the turn's end waits")
            with engine.connect() as other:
                other.execute(
                    sql("SELECT id FROM sessions WHERE id = :id FOR UPDATE NOWAIT"),
                    {"id": run_id},
                )
                other.rollback()
            assert _read(container, run_id).state_code is SessionState.RUNNING
            holder.rollback()

        def placed() -> list[str]:
            with scoped_session(container) as db:
                return _jobs_after(db, run_id)

        wait_until(lambda: placed() == [NEXT_TITLE], "the job placed")
        assert _read(container, run_id).state_code is SessionState.IDLE

    def test_an_unattended_drafts_chat_end_takes_the_projects_row_as_create_does(
        self,
        committed_app: Flask,
        fake_controller: ServedFakeController,
        running: tuple[RelayService, str, uuid.UUID, uuid.UUID],
        loop_log: LogWaiter,
    ) -> None:
        """Create takes the project's row for update: the turn's end takes it
        so from the start, before the Session's (the start's lock order),
        where any other chat's end takes it shared (DB 342)."""
        container = committed_app.container
        relays, name, run_id, person_id = running
        with scoped_session(container) as db:
            run = db.get_one(models.Session, run_id)
            project_id = run.project_id
            run.kind_code = "chat"
            db.flush()
            db.add(
                Chat(
                    id=run_id,
                    project_id=project_id,
                    session_kind_code="chat",
                    kind_code=ChatKind.DEFINITION,
                )
            )
            project = db.get_one(Project, project_id)
            project.unattended = True
            container.document_service().bear_draft(project, CREATABLE)
        _send_committed(container, relays, run_id, person_id)
        loop_log.wait_for(rf"Loop relay:{run_id} started")
        with committed_app.app_context():
            engine = extensions.db.engine

        with engine.connect() as holder:
            holder.execute(
                sql("SELECT id FROM projects WHERE id = :id FOR KEY SHARE"),
                {"id": project_id},
            )
            _turn_of(fake_controller, name, raw_turn("turn_text"))
            wait_until(lambda: lock_waits(container) == 1, "the turn's end waits")
            with engine.connect() as other:
                other.execute(
                    sql("SELECT id FROM sessions WHERE id = :id FOR UPDATE NOWAIT"),
                    {"id": run_id},
                )
                other.rollback()
            assert _read(container, run_id).state_code is SessionState.RUNNING
            holder.rollback()

        def opened() -> bool:
            with scoped_session(container) as db:
                state = db.get_one(Project, project_id).state_code
                return state is ProjectState.OPEN

        wait_until(opened, "the draft created")

    @pytest.mark.parametrize("met", ["its stop", "its lock let go"])
    def test_a_resume_takes_the_projects_row_before_the_sessions_and_its_create(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        running: tuple[RelayService, str, uuid.UUID, uuid.UUID],
        met: str,
    ) -> None:
        """P-356: a resume of a gone controller session meeting a transaction
        that holds the project's row for update and then takes the Session's,
        as a take-over, Pilot's stop or Finish, or a worker's turn end does,
        waits on the row before it locks the Session or calls the controller.
        Both commit: a Session the other stopped is not resumed, and no
        controller session is created for it."""
        container = committed_app.container
        relays, name, run_id, _ = running
        _running_committed(container, run_id)
        committed_controller_client.end_session(ENV, name)
        with pytest.raises(ControllerProblem) as gone:
            committed_controller_client.send_message(ENV, name, "continue")
        with scoped_session(container) as db:
            opening = _opening(db, run_id)
            project_id = db.get_one(models.Session, run_id).project_id
        assert opening is not None
        created = _creates(fake_controller)

        holder = container.session_maker()()
        try:
            holder.execute(
                sql("SELECT id FROM projects WHERE id = :id FOR UPDATE"),
                {"id": project_id},
            )
            resuming = in_thread(lambda: relays._resume(opening, gone.value))
            wait_until(lambda: lock_waits(container) == 1, "the resume waiting")
            run = holder.get(models.Session, run_id, with_for_update={"nowait": True})
            assert run is not None
            assert _creates(fake_controller) == created
            if met == "its stop":
                run.state_code = SessionState.STOPPED
                run.stopped_at = datetime.now(UTC)
                holder.commit()
            else:
                holder.rollback()
        finally:
            holder.close()
        resuming.result()

        after = _read(container, run_id)
        turns = _committed_turns(container, run_id)
        if met == "its stop":
            assert after.state_code is SessionState.STOPPED
            assert after.controller_session == name
            assert len(turns) == 1
            assert _creates(fake_controller) == created
        else:
            assert after.state_code is SessionState.RUNNING
            assert turns[-1].cause_code is TurnCause.CARRY_ON
            assert _creates(fake_controller) == created + 1

    @pytest.fixture
    def wait_run(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        supervise: Supervise,
    ) -> tuple[RelayService, str, uuid.UUID, uuid.UUID, uuid.UUID]:
        """The relays after STARTUP, its reconciles run, and an idle wait's
        run, which they read idle: the service, the controller session's
        name, the run's id, its wait's and its person's."""
        container = committed_app.container
        relays, coordinator = _relay_service(container, supervise)
        name = _headless(fake_controller, committed_controller_client)
        run_id, wait_id, person_id = _committed_wait_run(container, name)
        coordinator.fire_startup()
        reconciled(relays._supervisor)
        return relays, name, run_id, wait_id, person_id

    @pytest.mark.parametrize(
        "end", ["its result", "its stop", "its environment's stop"]
    )
    def test_a_wait_runs_turn_end_and_its_waits_close_both_commit(
        self,
        committed_app: Flask,
        fake_controller: ServedFakeController,
        wait_run: tuple[RelayService, str, uuid.UUID, uuid.UUID, uuid.UUID],
        monkeypatch: pytest.MonkeyPatch,
        end: str,
    ) -> None:
        """P-227: the run's `done` on its wait, late, as its turn ends. The
        turn's end takes the project's row before the run's Session, as the
        close does, so the close waits for it, and neither deadlocks."""
        container = committed_app.container
        relays, name, run_id, wait_id, person_id = wait_run
        holding, release = threading.Event(), threading.Event()
        ends: list[uuid.UUID] = []
        turn_ended = DocumentService.turn_ended

        def held_turn_ended(
            self: DocumentService, session: models.Session
        ) -> list[str]:
            ends.append(session.id)
            if not holding.is_set():
                holding.set()
                assert release.wait(WAIT_SECONDS)
            return turn_ended(self, session)

        def stopped() -> None:
            with scoped_session(container) as db:
                opening = _opening(db, run_id)
            assert opening is not None
            if end == "its stop":
                relays._end_stopped(opening, None)
            else:
                relays._stopped_elsewhere(
                    opening, StopCause.ENVIRONMENT_STOPPED, "Env-A stopped"
                )

        monkeypatch.setattr(DocumentService, "turn_ended", held_turn_ended)
        ending = None
        if end == "its result":
            _send_committed(container, relays, run_id, person_id)
            _turn_of(fake_controller, name, raw_turn("turn_text"))
        else:
            _running_committed(container, run_id)
            if end == "its stop":
                with scoped_session(container) as db:
                    run = db.get_one(models.Session, run_id)
                    run.state_code = SessionState.STOPPED
                    run.stopped_at = datetime.now(UTC)
            ending = in_thread(stopped)
        assert holding.wait(WAIT_SECONDS)
        closing = in_thread(lambda: _close_wait(container, run_id, wait_id))
        wait_until(lambda: lock_waits(container) == 1, "the close waiting")
        release.set()

        closing.result()
        if ending is None:
            _idle(container, run_id)
            with scoped_session(container) as db:
                assert db.get_one(Item, run_id).done_cause_code == TURN_ENDED
        else:
            ending.result()
        assert ends == [run_id]
        assert all(turn.ended_at for turn in _committed_turns(container, run_id))
        assert _closed_by(container, wait_id) == (MARKED, run_id)

    @pytest.mark.parametrize("send", ["a send", "a written turn's send"])
    def test_a_wait_runs_send_and_its_waits_close_both_commit(
        self,
        committed_app: Flask,
        wait_run: tuple[RelayService, str, uuid.UUID, uuid.UUID, uuid.UUID],
        monkeypatch: pytest.MonkeyPatch,
        send: str,
    ) -> None:
        """The turn's start: the send takes the project's row before the
        run's Session, as the close does, so a close made while the
        controller's `202` is written waits for it, and neither deadlocks
        (the deadlock a dev environment's suite met, 2026-11-12)."""
        container = committed_app.container
        relays, _, run_id, wait_id, person_id = wait_run
        holding, release = threading.Event(), threading.Event()
        accepted = RelayService._accepted

        def held_accepted(self: RelayService, db: DbSession, turn: Turn) -> None:
            holding.set()
            assert release.wait(WAIT_SECONDS)
            accepted(self, db, turn)

        def sent_turn(turn_id: int) -> None:
            with scoped_session(container) as db:
                assert relays.send_turn(db, turn_id).error is None

        monkeypatch.setattr(RelayService, "_accepted", held_accepted)
        if send == "a send":
            sending = in_thread(
                lambda: _send_committed(container, relays, run_id, person_id)
            )
        else:
            with scoped_session(container) as db:
                run = db.get_one(models.Session, run_id)
                run.state_code = SessionState.STARTING
                run.turns = 1
                written = Turn(
                    session_id=run_id,
                    seq=1,
                    message="Check the wait",
                    started_at=datetime.now(UTC),
                    cause_code=TurnCause.BRIEF,
                )
                db.add(written)
                db.flush()
                turn_id = written.id
            sending = in_thread(lambda: sent_turn(turn_id))
        assert holding.wait(WAIT_SECONDS)
        closing = in_thread(lambda: _close_wait(container, run_id, wait_id))
        wait_until(lambda: lock_waits(container) == 1, "the close waiting")
        release.set()

        sending.result()
        closing.result()
        assert _read(container, run_id).state_code is SessionState.RUNNING
        assert _closed_by(container, wait_id) == (MARKED, run_id)

    @pytest.mark.parametrize("send", ["a send", "a written turn's send"])
    def test_a_brains_call_before_its_sends_commit_is_admitted_once_it_lands(
        self,
        committed_app: Flask,
        wait_run: tuple[RelayService, str, uuid.UUID, uuid.UUID, uuid.UUID],
        monkeypatch: pytest.MonkeyPatch,
        send: str,
    ) -> None:
        """P-226: a pilot-store call the turn makes once the controller
        answered `202`, before the send's commit, waits at the gate for that
        commit and is admitted, never refused "has no turn running"."""
        container = committed_app.container
        relays, _, run_id, _, person_id = wait_run
        _bearer(container, run_id)
        holding, release = _held_after_the_controllers_202(monkeypatch)
        if send == "a send":
            sending = in_thread(
                lambda: _send_committed(container, relays, run_id, person_id)
            )
        else:
            turn_id = _written_turn(container, run_id)
            sending = in_thread(lambda: _turn_sent(container, relays, turn_id))
        assert holding.wait(WAIT_SECONDS)

        def admitted() -> Brain:
            with scoped_session(container):
                return container.pilot_store_service().admit(f"Bearer {TOKEN}")

        admitting = in_thread(admitted)
        wait_until(lambda: lock_waits(container) == 1, "the call waiting")
        release.set()

        sending.result()
        run = _read(container, run_id)
        assert admitting.result() == Brain(run_id, run.project_id, "job")
        assert run.state_code is SessionState.RUNNING

    def test_a_workers_call_before_its_briefs_send_commits_is_admitted_once_it_lands(
        self,
        committed_app: Flask,
        running: tuple[RelayService, str, uuid.UUID, uuid.UUID],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """P-226: as a brain's, a worker's first pilot-work call, made before
        the start loop's send commits."""
        container = committed_app.container
        relays, _, run_id, _ = running
        with scoped_session(container) as db:
            run = db.get_one(models.Session, run_id)
            container.record_service().place_work(
                db.get_one(Project, run.project_id), run, "Renaming the badge"
            )
        _bearer(container, run_id)
        turn_id = _written_turn(container, run_id)
        holding, release = _held_after_the_controllers_202(monkeypatch)
        sending = in_thread(lambda: _turn_sent(container, relays, turn_id))
        assert holding.wait(WAIT_SECONDS)

        def admitted() -> Worker:
            with scoped_session(container):
                return container.pilot_work_service().admit(f"Bearer {TOKEN}")

        admitting = in_thread(admitted)
        wait_until(lambda: lock_waits(container) == 1, "the call waiting")
        release.set()

        sending.result()
        run = _read(container, run_id)
        assert admitting.result() == Worker(run_id, run.project_id, ENV, run_id)
        assert run.state_code is SessionState.RUNNING

    def test_a_send_starts_the_relay_which_records_the_turn_as_it_comes(
        self,
        committed_app: Flask,
        fake_controller: ServedFakeController,
        running: tuple[RelayService, str, uuid.UUID, uuid.UUID],
        loop_log: LogWaiter,
    ) -> None:
        container = committed_app.container
        relays, name, run_id, person_id = running
        lines = raw_turn("turn_subagent")
        task = json.loads(lines[5])["message"]["content"][-1]

        _send_committed(container, relays, run_id, person_id)

        loop_log.wait_for(rf"Loop relay:{run_id} started")
        wait_until(lambda: metric_value(RELAYS_RUNNING) == 1, "relaying the turn")

        def state() -> str | None:
            line = _read(container, run_id).current_line
            return None if line is None else line["state"]

        # The init line … the sub-agent's call
        fake_controller.play(ENV, name, lines[:6])
        wait_until(lambda: state() == "waiting", "waiting on the sub-agent")
        line = _read(container, run_id).current_line
        assert line is not None
        assert line["step"] == {"tool": "Task", "input": task["input"]}
        assert line["agent"] == {
            "type": task["input"]["subagent_type"],
            "description": task["input"]["description"],
        }
        # … its result, the text block's start and its first delta
        fake_controller.play(ENV, name, lines[6:20])
        wait_until(lambda: state() == "writing", "writing")
        # … claude's own result line, which does not end the turn (D004)
        offsets = fake_controller.play(ENV, name, lines[20:])
        assert json.loads(lines[-1])["type"] == "result"
        wait_until(
            lambda: any(
                offset == offsets[-1]
                for offset, _ in _claude_committed(container, run_id)
            ),
            "claude's result line recorded",
        )
        run = _read(container, run_id)
        assert run.state_code == SessionState.RUNNING
        assert run.current_line is not None and run.current_line["state"] == "thinking"

        fake_controller.finish(ENV, name, "success", "Done.")

        wait_until(
            lambda: _read(container, run_id).state_code == SessionState.IDLE,
            "the turn ended",
        )
        assert _read(container, run_id).current_line is None
        loop_log.wait_for(rf"Loop relay:{run_id} ended")
        assert metric_value(RELAYS_RUNNING) == 0

    def test_a_dropped_stream_reopens_at_the_last_committed_offset(
        self,
        committed_app: Flask,
        fake_controller: ServedFakeController,
        running: tuple[RelayService, str, uuid.UUID, uuid.UUID],
        loop_log: LogWaiter,
    ) -> None:
        container = committed_app.container
        relays, name, run_id, person_id = running
        lines = raw_turn("turn_tool")
        _send_committed(container, relays, run_id, person_id)
        first = fake_controller.play(ENV, name, lines[:11])
        wait_until(
            lambda: (
                _claude_committed(container, run_id) == _recorded(lines[:11], first)
            ),
            "the first half recorded",
        )

        fake_controller.drop_streams()

        loop_log.wait_for(rf"Loop relay:{run_id} raised; restarting in .* s")
        rest = fake_controller.play(ENV, name, lines[11:])
        fake_controller.finish(ENV, name, "success", "Done.")
        wait_until(
            lambda: _read(container, run_id).state_code == SessionState.IDLE,
            "the turn ended",
        )
        assert _claude_committed(container, run_id) == _recorded(lines, first + rest)
        path = f"GET /environments/{ENV}/sessions/headless/{name}/response"
        assert [call for call in fake_controller.calls if call.startswith(path)] == [
            f"{path}?format=raw&offset=0",
            f"{path}?format=raw&offset={first[-1]}",
        ]

    def test_the_next_turn_is_relayed_from_the_last_turns_end(
        self,
        committed_app: Flask,
        fake_controller: ServedFakeController,
        running: tuple[RelayService, str, uuid.UUID, uuid.UUID],
    ) -> None:
        container = committed_app.container
        relays, name, run_id, person_id = running
        lines = raw_turn("turn_text")
        _send_committed(container, relays, run_id, person_id)
        first = _turn_of(fake_controller, name, lines)
        wait_until(
            lambda: _read(container, run_id).state_code == SessionState.IDLE,
            "the first turn ended",
        )

        _send_committed(container, relays, run_id, person_id)
        second = _turn_of(fake_controller, name, lines)

        wait_until(
            lambda: (
                _read(container, run_id).turn_ended_at is not None
                and _read(container, run_id).turns == 2
                and _read(container, run_id).state_code == SessionState.IDLE
            ),
            "the second turn ended",
        )
        with scoped_session(container) as db:
            records = _records(db, run_id)
        results = [s for s in records if s.record.kind_code == RecordKind.RESULT]
        assert [(s.turn, s.record.raw_offset) for s in results] == [
            (1, first[-1]),
            (2, second[-1]),
        ]
        assert _claude_committed(container, run_id) == _recorded(
            lines + lines, first + second
        )


RELAY_LOGGER = "app.services.relay_service"
SEND_LOGGER = "app.services.relay_send"


def _running_committed(
    container: ServiceContainer, run_id: uuid.UUID, message: str = "Rename the badge"
) -> None:
    """A Turn in flight on the Session, `running`, as a send's commit leaves it
    with no relay running: a restart's rows."""
    with scoped_session(container) as db:
        run = db.get_one(models.Session, run_id)
        now = datetime.now(UTC)
        run.turns += 1
        db.add(
            Turn(
                session_id=run_id,
                seq=run.turns,
                message=message,
                started_at=now,
                cause_code=TurnCause.BRIEF,
            )
        )
        run.state_code = SessionState.RUNNING
        run.turn_started_at = now
        run.turn_ended_at = None
        run.current_line = {"state": "thinking", "since": now.isoformat()}


def _idle(container: ServiceContainer, run_id: uuid.UUID) -> None:
    wait_until(
        lambda: _read(container, run_id).state_code == SessionState.IDLE,
        "the turn ended",
    )


def _sends(fake: ServedFakeController, name: str) -> int:
    return fake.calls.count(
        f"POST /environments/{ENV}/sessions/headless/{name}/messages"
    )


def _creates(fake: ServedFakeController) -> int:
    """How many headless sessions the fake was asked to create."""
    path = f"POST /environments/{ENV}/sessions/headless"
    return sum(1 for call in fake.calls if call == path)


def _streams(fake: ServedFakeController, name: str, since: int = 0) -> int:
    """How many response streams of the headless session `name` were opened
    after the fake's first `since` calls."""
    path = f"GET /environments/{ENV}/sessions/headless/{name}/response?"
    return sum(1 for call in fake.calls[since:] if call.startswith(path))


def _committed_records(
    container: ServiceContainer, run_id: uuid.UUID
) -> list[StoredRecord]:
    with scoped_session(container) as db:
        return _records(db, run_id)


def _committed_turns(container: ServiceContainer, run_id: uuid.UUID) -> list[Turn]:
    with scoped_session(container) as db:
        turns = list(
            db.scalars(select(Turn).where(Turn.session_id == run_id).order_by(Turn.seq))
        )
        db.expunge_all()
        return turns


class TestRestartRecovery:
    """A new supervisor over the rows a restart left (§8.2; V07, V18)."""

    @pytest.fixture
    def loop_log(self) -> Iterator[LogWaiter]:
        with listening(SUPERVISOR_LOGGER, RELAY_LOGGER) as waiter:
            yield waiter

    @pytest.fixture
    def rows(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
    ) -> tuple[str, uuid.UUID, uuid.UUID]:
        """An idle Session on the fake's headless session, committed: the
        session's name, the Session's id and its person's."""
        name = _headless(fake_controller, committed_controller_client)
        run_id, person_id = _committed_session(committed_app.container, name)
        return name, run_id, person_id

    def test_startup_relays_a_turn_that_ended_while_nothing_ran(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        supervise: Supervise,
        rows: tuple[str, uuid.UUID, uuid.UUID],
        loop_log: LogWaiter,
    ) -> None:
        container = committed_app.container
        name, run_id, _ = rows
        _running_committed(container, run_id)
        committed_controller_client.send_message(ENV, name, "Rename the badge")
        lines = raw_turn("turn_text")
        offsets = _turn_of(fake_controller, name, lines)
        _, coordinator = _relay_service(container, supervise)

        coordinator.fire_startup()

        loop_log.wait_for(rf"Resuming the relay of session {run_id}")
        _idle(container, run_id)
        assert _claude_committed(container, run_id) == _recorded(lines, offsets)
        [result] = [
            stored
            for stored in _committed_records(container, run_id)
            if stored.record.kind_code == RecordKind.RESULT
        ]
        assert (result.turn, result.record.payload["turn"]) == (1, 1)
        assert _sends(fake_controller, name) == 1

    def test_startup_sends_a_turn_the_controller_never_got_then_relays_it(
        self,
        committed_app: Flask,
        fake_controller: ServedFakeController,
        supervise: Supervise,
        rows: tuple[str, uuid.UUID, uuid.UUID],
        loop_log: LogWaiter,
    ) -> None:
        container = committed_app.container
        name, run_id, _ = rows
        _running_committed(container, run_id, CONTINUE)
        _, coordinator = _relay_service(container, supervise)

        coordinator.fire_startup()

        wait_until(
            lambda: fake_controller.session(ENV, name).status == "busy",
            "the turn sent",
        )
        lines = raw_turn("turn_text")
        offsets = _turn_of(fake_controller, name, lines)
        _idle(container, run_id)
        assert _sends(fake_controller, name) == 1
        assert _claude_committed(container, run_id) == _recorded(lines, offsets)

    def test_a_drain_mid_turn_leaves_the_rest_to_the_next_supervisor(
        self,
        committed_app: Flask,
        fake_controller: ServedFakeController,
        supervise: Supervise,
        rows: tuple[str, uuid.UUID, uuid.UUID],
        loop_log: LogWaiter,
    ) -> None:
        container = committed_app.container
        name, run_id, person_id = rows
        lines = raw_turn("turn_tool")
        relays, first = _relay_service(container, supervise)
        first.fire_startup()
        _send_committed(container, relays, run_id, person_id)
        offsets = fake_controller.play(ENV, name, lines[:11])
        recorded = _recorded(lines[:11], offsets)
        wait_until(
            lambda: _claude_committed(container, run_id) == recorded,
            "the first half recorded",
        )

        began = time.perf_counter()
        first.shutdown()

        assert time.perf_counter() - began < 20
        loop_log.wait_for(rf"Loop relay:{run_id} ended")
        assert _read(container, run_id).state_code == SessionState.RUNNING

        rest = _turn_of(fake_controller, name, lines[11:])
        _, second = _relay_service(container, supervise)
        second.fire_startup()

        _idle(container, run_id)
        assert _claude_committed(container, run_id) == _recorded(lines, offsets + rest)
        path = f"GET /environments/{ENV}/sessions/headless/{name}/response"
        assert [call for call in fake_controller.calls if call.startswith(path)] == [
            f"{path}?format=raw&offset=0",
            f"{path}?format=raw&offset={recorded[-1][0]}",
        ]

    def test_a_send_refused_as_busy_starts_the_missing_relay(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        supervise: Supervise,
        rows: tuple[str, uuid.UUID, uuid.UUID],
        loop_log: LogWaiter,
    ) -> None:
        container = committed_app.container
        name, run_id, person_id = rows
        relays, coordinator = _relay_service(container, supervise)
        coordinator.fire_startup()
        # A turn in flight whose relay this process does not run.
        _running_committed(container, run_id)
        committed_controller_client.send_message(ENV, name, "Rename the badge")

        with scoped_session(container) as db:
            with pytest.raises(InvalidOperationException):
                relays.send(
                    db,
                    run_id,
                    "And the logo",
                    TurnCause.PERSON,
                    words=Words(person_id, "And the logo"),
                )

        loop_log.wait_for(rf"Loop relay:{run_id} started")
        lines = raw_turn("turn_text")
        offsets = _turn_of(fake_controller, name, lines)
        _idle(container, run_id)
        assert _claude_committed(container, run_id) == _recorded(lines, offsets)
        assert len(_committed_turns(container, run_id)) == 1

    def test_startup_interrupts_and_relays_the_turn_of_a_session_stopped_under_it(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        supervise: Supervise,
        rows: tuple[str, uuid.UUID, uuid.UUID],
    ) -> None:
        container = committed_app.container
        name, run_id, _ = rows
        # A Stop committed, and the process gone before its interrupt.
        _running_committed(container, run_id)
        committed_controller_client.send_message(ENV, name, "Rename the badge")
        lines = raw_turn("turn_text")
        offsets = fake_controller.play(ENV, name, lines)
        with scoped_session(container) as db:
            _stopped(db.get_one(models.Session, run_id))
        _, coordinator = _relay_service(container, supervise)

        coordinator.fire_startup()

        wait_until(
            lambda: _committed_turns(container, run_id)[0].ended_at is not None,
            "the stopped turn ended",
        )
        result = fake_controller.session(ENV, name).result
        assert result is not None and result["interrupted"]
        assert _claude_committed(container, run_id) == _recorded(lines, offsets)
        assert _read(container, run_id).state_code == SessionState.STOPPED
        assert _sends(fake_controller, name) == 1


class TestEnvironmentRestartUnderARun:
    """F71 under a run (§9.6; V17)."""

    @pytest.fixture
    def relay_log(self) -> Iterator[LogWaiter]:
        with listening(SUPERVISOR_LOGGER, RELAY_LOGGER, SEND_LOGGER) as waiter:
            yield waiter

    @pytest.fixture
    def relaying(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        supervise: Supervise,
    ) -> tuple[str, uuid.UUID, list[str], list[int]]:
        """A Session's turn in flight, its first lines recorded by its relay:
        the controller session's name, the Session's id, the turn's lines and
        the recorded ones' offsets."""
        container = committed_app.container
        relays, coordinator = _relay_service(container, supervise)
        name = _headless(fake_controller, committed_controller_client)
        run_id, person_id = _committed_session(container, name)
        coordinator.fire_startup()
        _send_committed(container, relays, run_id, person_id)
        lines = raw_turn("turn_tool")
        offsets = fake_controller.play(ENV, name, lines[:11])
        wait_until(
            lambda: (
                _claude_committed(container, run_id) == _recorded(lines[:11], offsets)
            ),
            "the first lines recorded",
        )
        return name, run_id, lines, offsets

    def _assert_resumed(
        self,
        container: ServiceContainer,
        run_id: uuid.UUID,
        name: str,
        lines: list[str],
        offsets: list[int],
        second: list[int],
    ) -> None:
        """Turn 1 ended by the server, with no result; the server's record
        outside any Turn; Turn 2, "continue", relayed from offset 0 of the new
        controller session to its result, under the name the gone one had."""
        records = _committed_records(container, run_id)
        first_turn = [s.record.seq for s in records if s.turn == 1]
        [gone] = [
            s
            for s in records
            if s.record.kind_code == RecordKind.SERVER
            and s.record.payload["type"] == SESSION_GONE
        ]
        assert gone.turn is None
        assert "404 not-found" in gone.record.payload["reason"]
        assert max(first_turn) < gone.record.seq
        assert all(s.turn == 2 for s in records if s.record.seq > gone.record.seq)
        assert [s.turn for s in records if s.record.kind_code == RecordKind.RESULT] == [
            2
        ]
        resumed = [
            (s.record.controller_session, s.record.raw_offset)
            for s in records
            if s.turn == 2 and s.record.kind_code == RecordKind.CLAUDE
        ]
        text = raw_turn("turn_text")
        assert resumed == [(name, offset) for offset, _ in _recorded(text, second)]
        assert _claude_committed(container, run_id) == (
            _recorded(lines[:11], offsets) + _recorded(text, second)
        )
        [brief, carried_on] = _committed_turns(container, run_id)
        assert brief.ended_at is not None and brief.error is None
        assert (carried_on.message, carried_on.author_user_id) == (CONTINUE, None)
        assert carried_on.cause_code is TurnCause.CARRY_ON
        assert carried_on.ended_at is not None
        run = _read(container, run_id)
        assert run.controller_session == name
        assert run.conversation_id == json.loads(lines[0])["session_id"]

    def test_an_environment_restart_is_waited_for_then_resumed_and_continued(
        self,
        committed_app: Flask,
        fake_controller: ServedFakeController,
        relaying: tuple[str, uuid.UUID, list[str], list[int]],
        relay_log: LogWaiter,
    ) -> None:
        container = committed_app.container
        name, run_id, lines, offsets = relaying

        fake_controller.restart(ENV)

        relay_log.wait_for(
            rf"Environment {ENV} is not running: waiting for it to settle"
        )
        wait_until(
            lambda: _line_text(container, run_id) == "Env-A is restarting…",
            "the line says it restarts",
        )
        assert _read(container, run_id).state_code == SessionState.RUNNING
        fake_controller.set_status(ENV, "running")
        relay_log.wait_for(
            rf"Session {run_id} lost controller session {name}; resumed as "
            rf"{name} in environment {ENV}"
        )
        wait_until(
            lambda: fake_controller.session(ENV, name).status == "busy",
            "the continue sent",
        )
        # The resume moved the line on, before its Turn was sent.
        line = _read(container, run_id).current_line
        assert line is not None and line["state"] == "thinking"
        assert (
            fake_controller.session(ENV, name).session_id
            == json.loads(lines[0])["session_id"]
        )
        second = _turn_of(fake_controller, name, raw_turn("turn_text"))
        _idle(container, run_id)

        self._assert_resumed(container, run_id, name, lines, offsets, second)
        assert [
            (s.turn, s.record.payload)
            for s in _committed_records(container, run_id)
            if s.record.kind_code == RecordKind.SERVER
            and s.record.payload["type"] == RESTARTING
        ] == [(1, {"type": RESTARTING, "text": "Env-A is restarting…"})]
        path = f"GET /environments/{ENV}/sessions/headless/{name}/response"
        recreated = max(
            index
            for index, call in enumerate(fake_controller.calls)
            if call == f"POST /environments/{ENV}/sessions/headless"
        )
        assert [c for c in fake_controller.calls[recreated:] if c.startswith(path)][
            0
        ] == f"{path}?format=raw&offset=0"

    def test_a_controller_session_gone_under_a_run_is_resumed(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        relaying: tuple[str, uuid.UUID, list[str], list[int]],
        relay_log: LogWaiter,
    ) -> None:
        container = committed_app.container
        name, run_id, lines, offsets = relaying

        committed_controller_client.end_session(ENV, name)

        relay_log.wait_for(rf"Session {run_id} lost controller session {name}; .*")
        wait_until(
            lambda: fake_controller.session(ENV, name).status == "busy",
            "the continue sent",
        )
        second = _turn_of(fake_controller, name, raw_turn("turn_text"))
        _idle(container, run_id)

        self._assert_resumed(container, run_id, name, lines, offsets, second)
        assert not relay_log.matching(r"Environment .* waiting for it to settle")

    def test_the_resumes_token_hash_is_committed_before_its_turn_is_sent(
        self,
        committed_app: Flask,
        supervise: Supervise,
        relay_log: LogWaiter,
    ) -> None:
        container = committed_app.container
        fake = _SendWatched(keepalive_seconds=0.2)
        try:
            client = client_of(container, fake)
            relays, coordinator = _relay_service(container, supervise, mcp_url=MCP_URL)
            name = _headless(fake, client)
            run_id, person_id = _committed_session(container, name)
            coordinator.fire_startup()
            _send_committed(container, relays, run_id, person_id)
            before = _read(container, run_id).token_hash
            at_send: list[tuple[str, str]] = []
            fake.on_send = lambda sent: at_send.append(
                (sent, _read(container, run_id).token_hash)
            )

            client.end_session(ENV, name)

            relay_log.wait_for(rf"Session {run_id} lost controller session {name}; .*")
            wait_until(
                lambda: fake.session(ENV, name).status == "busy",
                "the continue sent",
            )
            token = _token(fake.session(ENV, name).create_body)
            assert at_send == [(name, token_hash(token))]
            assert token_hash(token) != before
        finally:
            fake.close()

    def test_a_restart_before_the_first_line_resumes_with_the_ended_turns_message(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        supervise: Supervise,
        relay_log: LogWaiter,
    ) -> None:
        container = committed_app.container
        relays, coordinator = _relay_service(container, supervise)
        name = _headless(fake_controller, committed_controller_client)
        run_id, person_id = _committed_session(container, name)
        coordinator.fire_startup()
        _send_committed(container, relays, run_id, person_id)

        fake_controller.restart(ENV)

        relay_log.wait_for(
            rf"Environment {ENV} is not running: waiting for it to settle"
        )
        # No line was recorded: there is no conversation to carry on.
        assert _read(container, run_id).conversation_id is None
        fake_controller.set_status(ENV, "running")
        relay_log.wait_for(rf"Session {run_id} lost controller session {name}; .*")
        wait_until(
            lambda: fake_controller.session(ENV, name).status == "busy",
            "the brief sent again",
        )
        _turn_of(fake_controller, name, raw_turn("turn_text"))
        _idle(container, run_id)
        brief, again = _committed_turns(container, run_id)
        assert (again.message, again.author_user_id) == (brief.message, None)
        assert brief.message == "Rename the badge"

    def test_a_continuations_restart_before_its_first_line_resumes_with_its_message(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        supervise: Supervise,
        relay_log: LogWaiter,
    ) -> None:
        container = committed_app.container
        relays, coordinator = _relay_service(container, supervise)
        # A continuation carries on the run's conversation from its placement.
        conversation = "5b0e7c2a-9d41-4f36-8a1e-3c7d6f2b9e10"
        fake_controller.add_environment(ENV, status="running")
        name = _carrying_on(committed_controller_client, conversation)
        run_id, person_id = _committed_session(container, name)
        with scoped_session(container) as db:
            db.get_one(models.Session, run_id).conversation_id = conversation
        coordinator.fire_startup()
        _send_committed(container, relays, run_id, person_id)

        fake_controller.restart(ENV)

        relay_log.wait_for(
            rf"Environment {ENV} is not running: waiting for it to settle"
        )
        fake_controller.set_status(ENV, "running")
        relay_log.wait_for(rf"Session {run_id} lost controller session {name}; .*")
        wait_until(
            lambda: fake_controller.session(ENV, name).status == "busy",
            "its message sent again",
        )
        assert fake_controller.session(ENV, name).session_id == conversation
        _turn_of(fake_controller, name, raw_turn("turn_text"))
        _idle(container, run_id)
        brief, again = _committed_turns(container, run_id)
        assert (again.message, again.author_user_id) == (brief.message, None)
        assert brief.message == "Rename the badge"

    def test_an_environment_stopped_under_a_run_stops_it(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        relaying: tuple[str, uuid.UUID, list[str], list[int]],
        relay_log: LogWaiter,
    ) -> None:
        container = committed_app.container
        name, run_id, lines, offsets = relaying

        committed_controller_client.stop_environment(ENV)

        wait_until(
            lambda: _read(container, run_id).state_code == SessionState.STOPPED,
            "the session stopped",
        )
        run = _read(container, run_id)
        assert (run.stopped_by_user_id, run.current_line) == (None, None)
        assert run.controller_session == name
        last = _committed_records(container, run_id)[-1]
        assert (last.turn, last.record.payload["cause"]) == (
            1,
            StopCause.ENVIRONMENT_STOPPED,
        )
        [turn] = _committed_turns(container, run_id)
        assert turn.ended_at == run.stopped_at
        assert _claude_committed(container, run_id) == _recorded(lines[:11], offsets)
        assert fake_controller.sessions(ENV) == []
        assert relay_log.matching(rf"Session {run_id} stopped under its turn: .*")


class TestEnvironmentRestartUnderAWorkItem:
    """A work item its environment's restart cut is carried on by one line
    naming each document its run registered and where it stands, then its
    brief again, whole; that turn, come back with no text and no tool call,
    fails it (§9.6; F71; decision 44). A job keeps "continue"."""

    @pytest.fixture
    def relay_log(self) -> Iterator[LogWaiter]:
        with listening(SUPERVISOR_LOGGER, RELAY_LOGGER, SEND_LOGGER) as waiter:
            yield waiter

    def _cut(
        self,
        container: ServiceContainer,
        fake: ServedFakeController,
        client: ControllerClient,
        supervise: Supervise,
        relay_log: LogWaiter,
        kind: Literal["work", "job"],
    ) -> tuple[str, uuid.UUID, str | None]:
        """A work item or a job, its brief's first lines recorded by its relay,
        a work item's document registered in that turn, then its environment
        restarted under the turn and running again, and its resumed turn
        sent: the controller session's name, the Session's id, and the
        document's path and id as a line names them."""
        relays, coordinator = _relay_service(container, supervise)
        name = _headless(fake, client)
        run_id, _ = _committed_session(container, name)
        with scoped_session(container) as db:
            run = db.get_one(models.Session, run_id)
            run.kind_code = kind
            db.flush()
            project = db.get_one(Project, run.project_id)
            container.record_service().place_work(
                project,
                run,
                "Renaming the badge",
                trigger=WorkTrigger.SETUP if kind == "job" else None,
            )
            # A job's create is boxed to its cwd and its project's folder.
            for folder in (run.cwd, project_folder(project)):
                fake.put_file(ENV, f"{folder}/README.md", b"An invented file.\n")
        coordinator.fire_startup()
        with scoped_session(container) as db:
            relays.send(db, run_id, RESTART_BRIEF, TurnCause.BRIEF)
        lines = raw_turn("turn_tool")
        offsets = fake.play(ENV, name, lines[:11])
        wait_until(
            lambda: (
                _claude_committed(container, run_id) == _recorded(lines[:11], offsets)
            ),
            "the first lines recorded",
        )
        named = None
        if kind == "work":
            with scoped_session(container) as db:
                run = db.get_one(models.Session, run_id)
                registered = (
                    container.document_service()
                    .register(db.get_one(Project, run.project_id), run, NOTES)
                    .item.id
                )
                named = f"{db.get_one(Document, registered).path} ({registered})"

        fake.restart(ENV)

        relay_log.wait_for(
            rf"Environment {ENV} is not running: waiting for it to settle"
        )
        fake.set_status(ENV, "running")
        relay_log.wait_for(rf"Session {run_id} lost controller session {name}; .*")
        wait_until(
            lambda: fake.session(ENV, name).status == "busy",
            "the resumed turn sent",
        )
        return name, run_id, named

    def test_its_resumed_turn_carries_the_line_and_its_brief_again(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        supervise: Supervise,
        relay_log: LogWaiter,
    ) -> None:
        container = committed_app.container
        name, run_id, named = self._cut(
            container,
            fake_controller,
            committed_controller_client,
            supervise,
            relay_log,
            "work",
        )

        [brief, resumed] = _committed_turns(container, run_id)
        assert (brief.message, brief.ended_at is not None) == (RESTART_BRIEF, True)
        assert (resumed.message, resumed.author_user_id) == (
            f"{RESTARTED} The documents you registered: {named} — registered,"
            f" not read yet. Your brief again, whole:\n\n{RESTART_BRIEF}",
            None,
        )
        assert resumed.cause_code is TurnCause.CARRY_ON
        _turn_of(fake_controller, name, raw_turn("turn_text"))
        _idle(container, run_id)
        with scoped_session(container) as db:
            assert _item_done(db, db.get_one(models.Session, run_id))[1] == (
                "turn_ended"
            )

    def test_an_empty_resumed_turn_fails_it_and_keeps_its_hand_back(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        supervise: Supervise,
        relay_log: LogWaiter,
    ) -> None:
        container = committed_app.container
        name, run_id, _ = self._cut(
            container,
            fake_controller,
            committed_controller_client,
            supervise,
            relay_log,
            "work",
        )

        _turn_of(fake_controller, name, _turn_saying(), result="")

        wait_until(
            lambda: _read(container, run_id).state_code == SessionState.FAILED,
            "the item failed",
        )
        [_, resumed] = _committed_turns(container, run_id)
        assert resumed.error == TURN_CAME_BACK_EMPTY
        # Its lines were read: the new controller session's own, from its start.
        assert [
            s.record.payload["type"]
            for s in _committed_records(container, run_id)
            if s.turn == 2 and s.record.kind_code == RecordKind.CLAUDE
        ] == [json.loads(line)["type"] for line in _turn_saying()]
        with scoped_session(container) as db:
            run = db.get_one(models.Session, run_id)
            assert _item_done(db, run) == (None, None, None)
            assert _jobs_after(db, run_id) == []
            # Its document awaits its read until its Resume's run ends.
            [document] = db.scalars(
                select(Document)
                .join(Item, Item.id == Document.id)
                .where(Item.created_by_session_id == run_id)
            )
            assert (document.published_text, document.read_failed_at) == (None, None)

    def test_a_jobs_resumed_turn_is_continue(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        supervise: Supervise,
        relay_log: LogWaiter,
    ) -> None:
        container = committed_app.container
        name, run_id, _ = self._cut(
            container,
            fake_controller,
            committed_controller_client,
            supervise,
            relay_log,
            "job",
        )

        [_, resumed] = _committed_turns(container, run_id)
        assert (resumed.message, resumed.author_user_id) == (CONTINUE, None)
        _turn_of(fake_controller, name, _turn_saying(), result="")
        _idle(container, run_id)


def _line_text(container: ServiceContainer, run_id: uuid.UUID) -> str | None:
    line = _read(container, run_id).current_line
    return None if line is None else line.get("text")


class TestTwoProcesses:
    """Two supervisors on one database, as a roll's overlap runs them (§8.1;
    V14)."""

    def test_two_relays_of_one_turn_record_every_line_once(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        supervise: Supervise,
    ) -> None:
        container = committed_app.container
        name = _headless(fake_controller, committed_controller_client)
        run_id, _ = _committed_session(container, name)
        _running_committed(container, run_id)
        committed_controller_client.send_message(ENV, name, "Rename the badge")
        _, one = _relay_service(container, supervise)
        _, other = _relay_service(container, supervise)

        with listening(SUPERVISOR_LOGGER) as log:
            one.fire_startup()
            other.fire_startup()
            wait_until(lambda: metric_value(RELAYS_RUNNING) == 2, "both relaying")
            lines = raw_turn("turn_subagent")
            offsets = _turn_of(fake_controller, name, lines)
            _idle(container, run_id)
            log.wait_for(rf"Loop relay:{run_id} ended", count=2)

        records = _committed_records(container, run_id)
        assert [s.record.seq for s in records] == list(range(1, len(records) + 1))
        assert _claude_committed(container, run_id) == _recorded(lines, offsets)
        assert [s.record.kind_code for s in records].count(RecordKind.RESULT) == 1

    def test_two_relays_resume_a_gone_session_once(
        self,
        committed_app: Flask,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        supervise: Supervise,
    ) -> None:
        container = committed_app.container
        name = _headless(fake_controller, committed_controller_client)
        run_id, _ = _committed_session(container, name)
        _running_committed(container, run_id)
        committed_controller_client.send_message(ENV, name, "Rename the badge")
        _, one = _relay_service(container, supervise)
        _, other = _relay_service(container, supervise)
        one.fire_startup()
        other.fire_startup()
        wait_until(lambda: metric_value(RELAYS_RUNNING) == 2, "both relaying")

        with listening(SEND_LOGGER) as log:
            ended = len(fake_controller.calls)
            committed_controller_client.end_session(ENV, name)
            # A relay opens the stream only once its send was made or refused,
            # and a send after the turn's end starts a turn of its own.
            wait_until(
                lambda: _streams(fake_controller, name, ended) >= 2,
                "both relays past their send",
            )
            _turn_of(fake_controller, name, raw_turn("turn_text"))
            _idle(container, run_id)

        # The other relay tells the session created anew under the freed name
        # by its token.
        assert len(log.matching(r"Session .* lost controller session .*")) == 1
        assert [s.name for s in fake_controller.sessions(ENV)] == [name]
        # No line was recorded, so the Session has no conversation: the resume
        # sends the ended Turn's message again.
        assert [turn.message for turn in _committed_turns(container, run_id)] == [
            "Rename the badge",
            "Rename the badge",
        ]
        assert _sends(fake_controller, name) >= 2
        servers = [
            s
            for s in _committed_records(container, run_id)
            if s.record.kind_code == RecordKind.SERVER
        ]
        assert len(servers) == 1

    def test_a_send_after_another_process_resumed_the_session_sends_to_its_one(
        self, committed_app: Flask, supervise: Supervise
    ) -> None:
        container = committed_app.container
        fake = _GoneOnce(keepalive_seconds=0.2)
        try:
            client = client_of(container, fake)
            relays, _ = _relay_service(container, supervise)
            name = _headless(fake, client)
            run_id, _ = _committed_session(container, name)
            client.end_session(ENV, name)

            def another_process_resumes() -> None:
                # Its resume committed between this send's 404 and its lock,
                # its create given the freed name and minting a token.
                created = client.create_headless_session(ENV, HeadlessCreateRequest())
                with scoped_session(container) as db:
                    run = db.get_one(models.Session, run_id)
                    run.controller_session = created.name
                    run.token_hash = uuid.uuid4().hex

            fake.after_404 = another_process_resumes
            create = f"POST /environments/{ENV}/sessions/headless"
            creates = fake.calls.count(create)

            with scoped_session(container) as db:
                turn = relays.send(db, run_id, "Rename the badge", TurnCause.BRIEF)
                assert turn.error is None
        finally:
            fake.close()

        assert [(s.name, s.status) for s in fake.sessions(ENV)] == [(name, "busy")]
        assert fake.calls.count(create) == creates + 1
        assert _read(container, run_id).controller_session == name
        assert _committed_records(container, run_id) == []


CAMP = json.loads(raw_turn("turn_text")[0])["session_id"]
"""The worker's run's conversation, the one the invented turns' lines name."""
CUT_OVER = "/work/Example/docs/cut-over.md"
DRAIN = "/work/Example/docs/drain.md"
CUT_OVER_TEXT = """The cut-over.

```decision id=D1
options:
  - Friday
  - Monday
```
"""
DRAIN_TEXT = """The drain.

```question id=Q1
```
"""
REPLY = "## D1\nThe Friday after the freeze.\n\n## Q1\nThe v1 broker's."


def _done_run(
    db: DbSession, container: ServiceContainer, project: Project
) -> tuple[models.Session, Item, Item]:
    """A worker's run in the environment, its turn ended on its conversation
    and its work item done, and the two documents it registered, read."""
    _environment_row(db)
    run = _agent_session(db, project, None)
    run.conversation_id = CAMP
    run.turns = 1
    db.flush()
    records = container.record_service()
    records.place_work(project, run, "Cutting over", repo="example/Example")
    records.work_done(run.id, datetime.now(UTC))
    documents = container.document_service()
    registered = []
    for path, text in ((CUT_OVER, CUT_OVER_TEXT), (DRAIN, DRAIN_TEXT)):
        item = documents.register(project, run, path).item
        documents.publish_read(db.get_one(Document, item.id), text, run.id)
        registered.append(item)
    clear_after_commit_callbacks()
    return run, registered[0], registered[1]


def _pass_of(
    db: DbSession,
    container: ServiceContainer,
    project: Project,
    run: models.Session,
    controller_session: str | None,
) -> models.Session:
    """The job after the run's turn, the pre-ruling pass, on the headless
    session `controller_session`."""
    job = _agent_session(db, project, controller_session)
    job.kind_code = "job"
    db.flush()
    container.record_service().place_work(
        project,
        job,
        "Pre-ruling docs/2",
        trigger=WorkTrigger.WORKER_TURN_ENDED,
        trigger_item_id=run.id,
    )
    return job


def _clarifications(db: DbSession, asking: models.Session) -> list[ClarificationRun]:
    return list(
        db.scalars(
            select(ClarificationRun)
            .where(ClarificationRun.pass_id == asking.id)
            .execution_options(populate_existing=True)
        )
    )


def _debrief_notices(db: DbSession, project: Project) -> list[Item]:
    """The project's debrief's notices."""
    return list(
        db.scalars(
            select(Item).where(
                Item.project_id == project.id, Item.kind_code == "debrief_notice"
            )
        )
    )


def _notable(container: ServiceContainer, project: Project, notice: Item) -> object:
    """Pilot's lines in the notice's row of `timeline.json`."""
    [row] = [
        row
        for row in json.loads(container.view_service().timeline(project).text)["items"]
        if row["id"] == str(notice.id)
    ]
    return row["notable"]


class TestDebriefNoticeAtThePassEnd:
    """The debrief's notice of a worker's run is placed once the pass after
    its turn has ended, `idle` or `failed`, the lines the pass wrote in it; a
    stopped end places none and the end of its retry, a fresh job after the
    same run, does; a turn dead at the quota wall is no end (F26.12; DB 609,
    281)."""

    LINES = "Its first stop: the suite lock was held for forty minutes."

    @pytest.mark.parametrize(
        ("outcome", "state"),
        [("success", SessionState.IDLE), ("error", SessionState.FAILED)],
    )
    def test_the_passs_last_turns_end_places_it_with_the_lines_it_wrote(
        self,
        session: DbSession,
        container: ServiceContainer,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        project: Project,
        outcome: FinishOutcome,
        state: SessionState,
    ) -> None:
        """A pass that failed before it wrote any places it without them."""
        run, _, _ = _done_run(session, container, project)
        give_debrief(session, run)
        asking = _pass_of(session, container, project, run, controller_session)
        _send(relays, session, asking, "/pre-rule")
        if outcome == "success":
            container.pilot_store_service().write_notable(
                Brain(asking.id, project.id, "job"), self.LINES
            )
        assert _debrief_notices(session, project) == []
        _turn_of(fake_controller, controller_session, raw_turn("turn_text"), outcome)

        _relay(relays, asking)

        assert asking.state_code is state
        [notice] = _debrief_notices(session, project)
        assert session.get_one(Work, run.id).debrief_notice_id == notice.id
        assert notice.seq == session.get_one(Item, asking.id).seq + 1
        assert _notable(container, project, notice) == (
            [self.LINES] if outcome == "success" else []
        )

    def test_a_stopped_end_places_none_and_the_end_of_its_retry_places_it(
        self,
        session: DbSession,
        container: ServiceContainer,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_client: ControllerClient,
        controller_session: str,
        project: Project,
    ) -> None:
        """DB 281: the store's update stops the pass under its turn, the
        Session `stopped` before the interrupt ends the turn, and the server
        retries it at the lift, a fresh job after the same run
        (`JobService.retry`), whose end places the notice."""
        run, _, _ = _done_run(session, container, project)
        give_debrief(session, run)
        asking = _pass_of(session, container, project, run, controller_session)
        _send(relays, session, asking, "/pre-rule")
        _stopped(asking)
        session.flush()
        _turn_of(
            fake_controller, controller_session, raw_turn("turn_text"), "interrupted"
        )
        _relay(relays, asking)
        assert asking.state_code is SessionState.STOPPED
        assert _debrief_notices(session, project) == []

        retried = controller_client.create_headless_session(
            ENV, HeadlessCreateRequest()
        ).name
        retrying = _pass_of(session, container, project, run, retried)
        _send(relays, session, retrying, "/pre-rule")
        container.pilot_store_service().write_notable(
            Brain(retrying.id, project.id, "job"), self.LINES
        )
        _turn_of(fake_controller, retried, raw_turn("turn_text"))
        _relay(relays, retrying)

        assert retrying.state_code is SessionState.IDLE
        [notice] = _debrief_notices(session, project)
        assert notice.seq == session.get_one(Item, retrying.id).seq + 1
        assert _notable(container, project, notice) == [self.LINES]

    def test_a_persons_retry_after_the_failure_that_placed_it_places_no_second(
        self,
        session: DbSession,
        container: ServiceContainer,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_client: ControllerClient,
        controller_session: str,
        project: Project,
    ) -> None:
        """DB 607: once per Work; the lines of the Retry, a fresh job after
        the same run, show in the notice the failure placed (F26.12)."""
        run, _, _ = _done_run(session, container, project)
        give_debrief(session, run)
        asking = _pass_of(session, container, project, run, controller_session)
        _send(relays, session, asking, "/pre-rule")
        _turn_of(fake_controller, controller_session, raw_turn("turn_text"), "error")
        _relay(relays, asking)
        [notice] = _debrief_notices(session, project)
        assert _notable(container, project, notice) == []

        retried = controller_client.create_headless_session(
            ENV, HeadlessCreateRequest()
        ).name
        retrying = _pass_of(session, container, project, run, retried)
        _send(relays, session, retrying, "/pre-rule")
        container.pilot_store_service().write_notable(
            Brain(retrying.id, project.id, "job"), self.LINES
        )
        _turn_of(fake_controller, retried, raw_turn("turn_text"))
        _relay(relays, retrying)

        assert retrying.state_code is SessionState.IDLE
        assert _debrief_notices(session, project) == [notice]
        assert _notable(container, project, notice) == [self.LINES]

    def test_a_pass_dead_at_the_wall_places_it_once_its_nudges_run_ends(
        self,
        session: DbSession,
        container: ServiceContainer,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        project: Project,
    ) -> None:
        """The ruling on the wall: a pass `failed` there with its nudge owed
        is not at its end."""
        run, _, _ = _done_run(session, container, project)
        give_debrief(session, run)
        asking = _pass_of(session, container, project, run, controller_session)
        _send(relays, session, asking, "/pre-rule")
        _turn_of(
            fake_controller, controller_session, raw_turn("turn_wall"), "error", LIMIT
        )
        _relay(relays, asking)
        assert asking.state_code is SessionState.FAILED
        assert asking.nudge_owed_at is not None
        assert _debrief_notices(session, project) == []

        # The nudge's turn, as its send leaves the Session.
        asking.nudge_owed_at = None
        session.flush()
        _send(relays, session, asking, "The subscription quota ran out.")
        _turn_of(fake_controller, controller_session, raw_turn("turn_text"))
        _relay(relays, asking)

        [notice] = _debrief_notices(session, project)
        assert session.get_one(Work, run.id).debrief_notice_id == notice.id


class TestDebriefNoticeAtAStopMadeElsewhere:
    """A pass stopped under its turn by a stop made elsewhere, which nothing
    retries, has the debrief's notice of the run it followed placed once the
    stop commits, on the start's loop for it; one the store's update stopped
    already keeps that stop, whose lift's retry places it (F26.12; DB 609,
    281; decision 85, "Every way the pass can end places the notice")."""

    LINES = "Its first stop: the suite lock was held for forty minutes."

    @pytest.fixture
    def fake_controller(self) -> Iterator[_Settling]:
        fake = _Settling(keepalive_seconds=0.2)
        try:
            yield fake
        finally:
            fake.close()

    @pytest.fixture
    def starts(
        self, container: ServiceContainer, relays: RelayService
    ) -> SessionStartService:
        """The start the relays reach through the container."""
        starts: SessionStartService = container.session_start_service()
        return starts

    @pytest.fixture
    def run(
        self, session: DbSession, container: ServiceContainer, project: Project
    ) -> models.Session:
        """A worker's done run whose debrief completes."""
        run, _, _ = _done_run(session, container, project)
        give_debrief(session, run)
        return run

    @pytest.fixture
    def asking(
        self,
        session: DbSession,
        container: ServiceContainer,
        relays: RelayService,
        project: Project,
        run: models.Session,
        controller_session: str,
    ) -> models.Session:
        """The pass after the run's turn, its turn in flight."""
        asking = _pass_of(session, container, project, run, controller_session)
        _send(relays, session, asking, "/pre-rule")
        return asking

    def _placed(
        self,
        db: DbSession,
        project: Project,
        run: models.Session,
        asking: models.Session,
        asked: dict[str, LoopRun],
    ) -> Item:
        """The notice the stop's loop places, asked for and not yet run,
        placed by the run the stop handed the supervisor."""
        assert (asking.state_code, asking.stopped_by_user_id) == (
            SessionState.STOPPED,
            None,
        )
        name = f"{START_JOB}:{PASS_STOPPED_KEY}:{asking.id}"
        assert name in asked
        assert _debrief_notices(db, project) == []
        asked[name](LoopHandle(name))
        [notice] = _debrief_notices(db, project)
        assert db.get_one(Work, run.id).debrief_notice_id == notice.id
        assert notice.seq == db.get_one(Item, asking.id).seq + 1
        return notice

    @pytest.mark.parametrize("status", ["stopped", "deleting", "error"])
    def test_an_environment_that_settles_stopped_under_the_pass_places_it(
        self,
        session: DbSession,
        container: ServiceContainer,
        relays: RelayService,
        starts: SessionStartService,
        fake_controller: _Settling,
        project: Project,
        run: models.Session,
        asking: models.Session,
        monkeypatch: pytest.MonkeyPatch,
        status: EnvironmentStatus,
    ) -> None:
        """Without Pilot's lines, as a failure places it."""
        fake_controller.set_status(ENV, status)
        asked = loops_asked(starts._supervisor, monkeypatch)

        _relay(relays, asking)

        notice = self._placed(session, project, run, asking, asked)
        assert _notable(container, project, notice) == []

    def test_an_environment_gone_while_waited_for_places_it_with_the_lines_written(
        self,
        session: DbSession,
        container: ServiceContainer,
        relays: RelayService,
        starts: SessionStartService,
        fake_controller: _Settling,
        project: Project,
        run: models.Session,
        asking: models.Session,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        container.pilot_store_service().write_notable(
            Brain(asking.id, project.id, "job"), self.LINES
        )
        fake_controller.set_status(ENV, "stopping")
        fake_controller.script = [None]
        asked = loops_asked(starts._supervisor, monkeypatch)

        _relay(relays, asking)

        notice = self._placed(session, project, run, asking, asked)
        assert _notable(container, project, notice) == [self.LINES]

    def test_an_environment_the_resume_does_not_find_places_it(
        self,
        session: DbSession,
        relays: RelayService,
        starts: SessionStartService,
        fake_controller: _Settling,
        project: Project,
        run: models.Session,
        asking: models.Session,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        fake_controller.remove_environment(ENV)
        asked = loops_asked(starts._supervisor, monkeypatch)

        _relay(relays, asking)

        self._placed(session, project, run, asking, asked)

    def test_a_turn_interrupted_from_elsewhere_places_it_at_the_turns_end(
        self,
        session: DbSession,
        container: ServiceContainer,
        relays: RelayService,
        fake_controller: _Settling,
        controller_session: str,
        project: Project,
        run: models.Session,
        asking: models.Session,
    ) -> None:
        """An interrupt no stop of Pilot's made finds the pass `running`:
        it stops by no one, and the lift retries Pilot's stops alone."""
        _turn_of(
            fake_controller, controller_session, raw_turn("turn_text"), "interrupted"
        )

        _relay(relays, asking)

        assert (asking.state_code, asking.stopped_by_user_id) == (
            SessionState.STOPPED,
            None,
        )
        [notice] = _debrief_notices(session, project)
        assert session.get_one(Work, run.id).debrief_notice_id == notice.id
        assert notice.seq == session.get_one(Item, asking.id).seq + 1
        assert _notable(container, project, notice) == []

    def test_a_pass_the_stores_update_stopped_already_keeps_that_stop(
        self,
        session: DbSession,
        relays: RelayService,
        starts: SessionStartService,
        fake_controller: _Settling,
        project: Project,
        asking: models.Session,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """DB 281: its lift retries it, and the retry's end places the
        notice; a stop a person made keeps what it placed."""
        stopped_at = _stopped(asking)
        session.flush()
        fake_controller.set_status(ENV, "stopped")
        asked = loops_asked(starts._supervisor, monkeypatch)

        _relay(relays, asking)

        assert asking.turn_ended_at is not None
        assert asking.stopped_at == stopped_at
        assert f"{START_JOB}:{PASS_STOPPED_KEY}:{asking.id}" not in asked
        assert _debrief_notices(session, project) == []

    def test_a_job_of_another_trigger_stopped_elsewhere_asks_for_none(
        self,
        session: DbSession,
        container: ServiceContainer,
        relays: RelayService,
        starts: SessionStartService,
        fake_controller: _Settling,
        project: Project,
        controller_session: str,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        _environment_row(session)
        setup = _agent_session(session, project, controller_session)
        setup.kind_code = "job"
        session.flush()
        container.record_service().place_work(
            project, setup, "Setting up the project", trigger=WorkTrigger.SETUP
        )
        _send(relays, session, setup, "/setup")
        fake_controller.set_status(ENV, "stopped")
        asked = loops_asked(starts._supervisor, monkeypatch)

        _relay(relays, setup)

        assert setup.state_code is SessionState.STOPPED
        assert not [name for name in asked if PASS_STOPPED_KEY in name]


class TestDebriefNoticeAfterARestart:
    """A pass's turn cut by its environment's restart is carried on as any
    job's is, never by the restart's turn a work item gets, so one that then
    ends with no text and no tool call ends `idle`, its pass's end, which
    places the notice: the failure of a turn that came back empty is a work
    item's alone (F71; DB 609)."""

    def test_a_resume_carries_a_pass_on_with_no_restarts_turn(
        self,
        session: DbSession,
        container: ServiceContainer,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        project: Project,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        project.state_code, project.slug = ProjectState.OPEN, "soup-club"
        run, _, _ = _done_run(session, container, project)
        asking = _pass_of(session, container, project, run, controller_session)
        asking.cwd = "/work/PilotProjects"
        session.flush()
        _send(relays, session, asking, "/pre-rule")
        fake_controller.restart(ENV)
        fake_controller.set_status(ENV, "running")
        # The box the re-create keeps: the store's repo and the project's
        # folder.
        fake_controller.put_file(ENV, "/work/PilotProjects/CLAUDE.md", b"# Pilot\n")
        fake_controller.put_file(ENV, "/work/Projects/soup-club/plan.json", b"{}")
        handle = LoopHandle(f"relay:{asking.id}")
        resume = relays._resume

        def resume_once(*args: Any) -> None:
            resume(*args)
            handle._request_stop()

        monkeypatch.setattr(relays, "_resume", resume_once)

        relays.relay(asking.id, handle)

        carried_on = session.scalars(
            select(Turn).where(Turn.session_id == asking.id).order_by(Turn.seq.desc())
        ).first()
        assert carried_on is not None
        assert carried_on.cause_code is TurnCause.CARRY_ON
        assert not is_restarted(carried_on)

    def test_a_pass_carried_on_that_ends_empty_ends_idle_and_places_it(
        self,
        session: DbSession,
        container: ServiceContainer,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        project: Project,
    ) -> None:
        run, _, _ = _done_run(session, container, project)
        give_debrief(session, run)
        asking = _pass_of(session, container, project, run, controller_session)
        turn = _send(relays, session, asking, CONTINUE)
        _turn_of(fake_controller, controller_session, _turn_saying(), result="")

        _relay(relays, asking)

        assert (asking.state_code, turn.error) == (SessionState.IDLE, None)
        [notice] = _debrief_notices(session, project)
        assert session.get_one(Work, run.id).debrief_notice_id == notice.id


class TestClarificationRun:
    """The pass's questions go to the writer as one clarification run when its
    job ends, failed too, a Stop placing none; the run's turn's final text is
    its reply; a failed run gets no job (design 3 §6.4; DB 254 to 256; V07)."""

    @pytest.mark.parametrize(
        ("outcome", "state"),
        [("success", SessionState.IDLE), ("error", SessionState.FAILED)],
    )
    def test_a_pass_asking_across_two_documents_gets_one_run_with_every_question(
        self,
        session: DbSession,
        container: ServiceContainer,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        project: Project,
        outcome: FinishOutcome,
        state: SessionState,
    ) -> None:
        run, cut_over, drain = _done_run(session, container, project)
        asking = _pass_of(session, container, project, run, controller_session)
        _send(relays, session, asking, "/pre-rule")
        brain = Brain(asking.id, project.id, "job")
        container.pilot_store_service().ask_writer(
            brain, f"{drain.id}/Q1", "Whose broker?"
        )
        container.pilot_store_service().ask_writer(
            brain, f"{cut_over.id}/D1", "Which Friday?"
        )
        _turn_of(fake_controller, controller_session, raw_turn("turn_text"), outcome)

        _relay(relays, asking)

        assert asking.state_code is state
        [clarification] = _clarifications(session, asking)
        clarifying = session.get_one(models.Session, clarification.id)
        assert (clarifying.kind_code, clarifying.conversation_id) == (
            "work",
            CAMP,
        )
        assert session.get_one(Item, clarifying.id).title == (
            "Clarify cut-over.md and drain.md"
        )
        [first] = _turns(session, clarifying)
        assert first.message == (
            f"Pilot asks about {CUT_OVER}:\n"
            "- D1: Which Friday?\n"
            "\n"
            f"Pilot asks about {DRAIN}:\n"
            "- Q1: Whose broker?\n"
            "\n"
            "Answer each under a heading per block id (`## D1`, `## Q1`); register"
            " nothing, start nothing; then end your turn."
        )

    def test_a_pass_asking_nothing_gets_none(
        self,
        session: DbSession,
        container: ServiceContainer,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        project: Project,
    ) -> None:
        run, _, _ = _done_run(session, container, project)
        asking = _pass_of(session, container, project, run, controller_session)
        _send(relays, session, asking, "/pre-rule")
        _turn_of(fake_controller, controller_session, raw_turn("turn_text"))

        _relay(relays, asking)

        assert asking.state_code is SessionState.IDLE
        assert _clarifications(session, asking) == []

    @pytest.mark.parametrize(
        ("outcome", "state"),
        [("success", SessionState.IDLE), ("interrupted", SessionState.STOPPED)],
    )
    def test_a_pass_that_ends_or_is_interrupted_hands_its_documents_blocks(
        self,
        session: DbSession,
        container: ServiceContainer,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        project: Project,
        outcome: FinishOutcome,
        state: SessionState,
    ) -> None:
        """The Blocks of the documents the pass went over become the
        person's at its turn's end (DB decision 79, Block's `handed_at`)."""
        run, cut_over, _ = _done_run(session, container, project)
        asking = _pass_of(session, container, project, run, controller_session)
        _send(relays, session, asking, "/pre-rule")
        _turn_of(fake_controller, controller_session, raw_turn("turn_text"), outcome)

        _relay(relays, asking)

        assert asking.state_code is state
        session.expire_all()
        block = session.scalars(
            select(Block).where(
                Block.document_id == cut_over.id, Block.local_id == "D1"
            )
        ).one()
        assert asking.turn_ended_at is not None
        assert block.handed_at == asking.turn_ended_at

    @pytest.mark.parametrize("stop", ["interrupted", "stopped"])
    def test_a_pass_stopped_after_asking_gets_none(
        self,
        session: DbSession,
        container: ServiceContainer,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        project: Project,
        person: User,
        stop: str,
    ) -> None:
        """A Stop places none (DB 254): an interrupt with no one's Stop, or a
        person's under the turn."""
        run, cut_over, _ = _done_run(session, container, project)
        asking = _pass_of(session, container, project, run, controller_session)
        _send(relays, session, asking, "/pre-rule")
        container.pilot_store_service().ask_writer(
            Brain(asking.id, project.id, "job"), f"{cut_over.id}/D1", "Which Friday?"
        )
        if stop == "stopped":
            _stopped(asking, person)
            session.flush()
        _turn_of(
            fake_controller, controller_session, raw_turn("turn_text"), "interrupted"
        )

        _relay(relays, asking)

        assert asking.state_code is SessionState.STOPPED
        assert _clarifications(session, asking) == []

    def test_its_turns_final_text_is_its_reply_and_its_job_the_writer_answered(
        self,
        session: DbSession,
        container: ServiceContainer,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        controller_client: ControllerClient,
        project: Project,
    ) -> None:
        run, _, _ = _done_run(session, container, project)
        asking = _pass_of(session, container, project, run, None)
        carrying_on = _carrying_on(controller_client, CAMP)
        clarifying = _agent_session(session, project, carrying_on)
        clarifying.conversation_id = CAMP
        session.flush()
        container.record_service().place_work(
            project, clarifying, "Clarify cut-over.md"
        )
        session.add(ClarificationRun(id=clarifying.id, pass_id=asking.id))
        session.flush()
        turn = _send(relays, session, clarifying, "Pilot asks about …")
        _turn_of(fake_controller, carrying_on, raw_turn("turn_text"), result=REPLY)

        _relay(relays, clarifying)

        [clarification] = _clarifications(session, asking)
        assert (clarification.reply, clarification.replied_at) == (
            REPLY,
            turn.ended_at,
        )
        # The job after a worker's turn, its trigger item the run (DB 256).
        [job] = session.scalars(
            select(Work).where(Work.trigger_item_id == clarifying.id)
        )
        assert job.trigger_code is WorkTrigger.WORKER_TURN_ENDED
        assert _jobs_after(session, clarifying.id) == ["Deciding what is next"]
        assert (
            container.brief_service()
            .job(project, job, turn.ended_at, turn.ended_at)
            .startswith("/pre-rule\n\nPilot's brief · the writer answered ·")
        )

    @pytest.mark.parametrize("outcome", ["error", "ended", "interrupted"])
    def test_a_failed_run_has_no_reply_and_gets_no_job(
        self,
        session: DbSession,
        container: ServiceContainer,
        relays: RelayService,
        fake_controller: ServedFakeController,
        controller_session: str,
        controller_client: ControllerClient,
        project: Project,
        outcome: FinishOutcome,
    ) -> None:
        """A run whose turn failed or was interrupted gets no job, as any run
        (DB 256); its questions stand beside the asks."""
        run, _, _ = _done_run(session, container, project)
        asking = _pass_of(session, container, project, run, None)
        carrying_on = _carrying_on(controller_client, CAMP)
        clarifying = _agent_session(session, project, carrying_on)
        clarifying.conversation_id = CAMP
        session.flush()
        container.record_service().place_work(
            project, clarifying, "Clarify cut-over.md"
        )
        session.add(ClarificationRun(id=clarifying.id, pass_id=asking.id))
        session.flush()
        _send(relays, session, clarifying, "Pilot asks about …")
        _turn_of(
            fake_controller,
            carrying_on,
            raw_turn("turn_text"),
            outcome,
            result=REPLY,
        )

        _relay(relays, clarifying)

        [clarification] = _clarifications(session, asking)
        assert (clarification.reply, clarification.replied_at) == (None, None)
        assert _jobs_after(session, clarifying.id) == []
