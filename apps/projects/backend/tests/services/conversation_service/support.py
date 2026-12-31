"""The helpers the conversation service's tests share."""

import json
import uuid
from datetime import UTC, datetime

from dependency_injector import providers
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession
from werkzeug.wrappers import Request, Response

from app import models
from app.agents.environment_pool import EnvironmentPool
from app.agents.environment_service import EnvironmentService
from app.database import scoped_session
from app.engine.bus import EngineEvent, _Delivery
from app.models import Conversation, Project, Turn, User
from app.models.reference import (
    ProjectState,
    RecordKind,
    SessionState,
    TransitionKind,
    TurnCause,
    UserKind,
)
from app.services.caller_environment_service import CallerEnvironmentService
from app.services.chat_close_service import ChatCloseService
from app.services.container import ServiceContainer
from app.services.controller_session_shapes import HeadlessCreateRequest
from app.services.conversation_service import ConversationService
from app.services.pilot_server import PilotServer
from app.services.relay_service import RelayService
from app.services.session_record_service import StoredRecord, read_records
from app.services.session_start_service import SessionStartService
from app.services.start_gate import WorkSlots
from app.services.supervisor import LoopHandle
from app.services.turn_end_read_service import TurnEndReadService
from app.utils import after_commit as after_commit_module
from app.utils.after_commit import clear_after_commit_callbacks
from tests.support.environments import environment_rows, store_environment
from tests.support.fake_controller import ServedFakeController, client_of
from tests.support.fake_sidecar import STORE_ENVIRONMENT_ID
from tests.support.supervisor import Supervise

MCP_URL = "https://pilot-mcp.example.com/mcp"


STORE_REPO = "/work/PilotProjects"


FOLDER = "/work/Projects/soup-club"


CALLER = "example-recipebox-1a2b3c"


CALLER_NAME = "RecipeBox-2"


CALLER_SESSION = "ui-sweep-triage"


WORDS = "How is the stock going?"


THREAD = "thread-1"


"""Claude Code's thread an idle conversation's first turn named."""


KIND = (
    "/chat\n\nPilot's brief · a conversation with a session in RecipeBox-2"
    " (example-recipebox-1a2b3c, session ui-sweep-triage) ·"
)


class _Sent(ServedFakeController):
    """The fake, keeping each send's message."""

    def __init__(self, keepalive_seconds: float) -> None:
        super().__init__(keepalive_seconds)
        self.sent: list[str] = []

    def _send(self, request: Request, env_id: str, name: str) -> Response:
        self.sent.append((request.get_json(silent=True) or {}).get("message"))
        return super()._send(request, env_id, name)


def _starts(
    container: ServiceContainer,
    supervise: Supervise,
    *,
    controller_configured: bool = True,
    work_max: int = 3,
) -> tuple[SessionStartService, RelayService]:
    """The start and the relay on a supervisor of their own, whose loops never
    run, handing Pilot's server at `MCP_URL`, `work_max` running work items
    leaving a work item no slot."""
    supervisor, _ = supervise(container)
    environments = EnvironmentService(
        container=container,
        stop_after_seconds=1800,
    )
    pool = EnvironmentPool(
        container=container,
        supervisor=supervisor,
        environment_service=environments,
        delete_after_seconds=604800,
    )
    slots = WorkSlots(work_max=work_max, project_max=work_max)
    pilot_server = PilotServer(MCP_URL)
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
        work_slots=slots,
        pilot_server=pilot_server,
        chat_closes=ChatCloseService(
            container=container,
            supervisor=supervisor,
            session_streams=container.session_stream_service(),
            close_after_seconds=3300,
        ),
    )
    starts = SessionStartService(
        container=container,
        environment_copies=container.environment_copies(),
        supervisor=supervisor,
        session_streams=container.session_stream_service(),
        environment_service=environments,
        environment_pool=pool,
        relay_service=relays,
        controller_outage=container.controller_outage(),
        work_slots=slots,
        usage_halts=container.usage_halts(),
        pilot_server=pilot_server,
        controller_configured=controller_configured,
        environment_store=container.environment_store(),
    )
    return starts, relays


def _conversations(
    container: ServiceContainer, starts: SessionStartService, relays: RelayService
) -> ConversationService:
    """The service on the container's session of the calling thread."""
    return ConversationService(
        db=container.db_session(),
        relay_service=relays,
        session_start_service=starts,
        brief_service=container.brief_service(),
        session_record_service=container.session_record_service(),
        caller_environment_service=CallerEnvironmentService(
            db=container.db_session(),
            controller_environments=container.controller_environments,
            controller_configured=True,
            environment_copies=container.environment_copies(),
            first_reported=container.environment_service().first_reported,
        ),
        chat_close_service=container.chat_close_service(),
        brain_model="opus",
        brain_reasoning_effort="xhigh",
    )


def _open(
    conversations: ConversationService,
    project: Project,
    caller: User,
    words: str = WORDS,
    *,
    environment: str = CALLER,
    caller_session: str | None = CALLER_SESSION,
) -> Turn:
    return conversations.open(project.id, caller, environment, caller_session, words)


def _read(db: DbSession, run_id: uuid.UUID) -> models.Session:
    return db.get_one(models.Session, run_id, populate_existing=True)


def _records(db: DbSession, run_id: uuid.UUID) -> list[StoredRecord]:
    return read_records(db, run_id, limit=1000)


def _sends(db: DbSession, run_id: uuid.UUID) -> list[tuple[int | None, str | None]]:
    """The Session's `send` records: each one's Turn's number and its words."""
    return [
        (stored.turn, stored.words)
        for stored in _records(db, run_id)
        if stored.record.kind_code == RecordKind.SEND
    ]


def _callbacks() -> set[str]:
    return {
        type(callback).__name__ for callback in after_commit_module._callbacks.get()
    }


def _emitted() -> list[EngineEvent]:
    """The engine's events the transaction holds for its commit."""
    return [
        callback.event
        for callback in after_commit_module._callbacks.get()
        if isinstance(callback, _Delivery)
    ]


def _rows(db: DbSession, project: Project) -> list[Conversation]:
    return list(
        db.scalars(
            select(Conversation)
            .where(Conversation.project_id == project.id)
            .execution_options(populate_existing=True)
        )
    )


def _turns(db: DbSession) -> int:
    return len(db.scalars(select(Turn)).all())


def _up(
    services: tuple[SessionStartService, RelayService],
    db: DbSession,
    run_id: uuid.UUID,
) -> models.Session:
    """The conversation's start loop run, as its loop calls it: its session
    up and its first Turn sent."""
    services[0].run(run_id, LoopHandle(f"start:{run_id}"))
    clear_after_commit_callbacks()
    return _read(db, run_id)


def _idle(
    services: tuple[SessionStartService, RelayService],
    conversations: ConversationService,
    db: DbSession,
    fake: _Sent,
    project: Project,
    caller: User,
) -> models.Session:
    """A conversation opened with "One", its first turn ended: idle on its
    headless session in the store, which holds the thread that turn named,
    `THREAD`."""
    first = _open(conversations, project, caller, "One")
    clear_after_commit_callbacks()
    run = _up(services, db, first.session_id)
    assert run.controller_session is not None
    fake.play(
        STORE_ENVIRONMENT_ID,
        run.controller_session,
        [
            json.dumps({"type": "system", "subtype": "init", "session_id": THREAD}),
            json.dumps(
                {
                    "type": "assistant",
                    "parent_tool_use_id": None,
                    "message": {
                        "role": "assistant",
                        "content": [{"type": "text", "text": "Simmering."}],
                    },
                }
            ),
        ],
    )
    fake.finish(STORE_ENVIRONMENT_ID, run.controller_session, "success", "Done.")
    services[1].relay(run.id, LoopHandle(f"relay:{run.id}"))
    clear_after_commit_callbacks()
    run = _read(db, run.id)
    assert (run.state_code, run.conversation_id) == (SessionState.IDLE, THREAD)
    fake.sent.clear()
    return run


def _transition(
    container: ServiceContainer, project: Project, person: User, kind: TransitionKind
) -> None:
    container.project_service().transition_as(person, project.id, kind)
    clear_after_commit_callbacks()


def _row(db: DbSession, run_id: uuid.UUID) -> Conversation:
    return db.get_one(Conversation, run_id, populate_existing=True)


def _committed_idle(
    container: ServiceContainer,
    fake: _Sent,
    state: ProjectState = ProjectState.OPEN,
) -> tuple[uuid.UUID, uuid.UUID, uuid.UUID, uuid.UUID]:
    """A person, a service user and the idle conversation of a project in
    `state` on a headless session in the store, committed; the service
    user's id, the conversation's, the person's and the project's."""
    name = (
        client_of(container, fake)
        .sessions.create_headless_session(
            STORE_ENVIRONMENT_ID, HeadlessCreateRequest(resume=THREAD)
        )
        .name
    )
    with scoped_session(container) as db:
        person = User(
            kind_code=UserKind.PERSON,
            subject="subject-ada",
            handle="ada",
            name="Ada Example",
            avatar_slot=1,
        )
        caller = User(
            kind_code=UserKind.SERVICE,
            subject="subject-fleet",
            handle="fleet",
            name="KubeCoder fleet",
        )
        db.add_all([person, caller])
        db.flush()
        project = Project(
            created_by_user_id=person.id,
            state_code=state,
            slug="soup-club",
            name="Soup club",
        )
        db.add_all([project, *environment_rows(CALLER, CALLER_NAME)])
        store_environment(db, name="PilotProjects", exempt=True, state=None)
        now = datetime.now(UTC)
        run = models.Session(
            project_id=project.id,
            environment_id=STORE_ENVIRONMENT_ID,
            kind_code="conversation",
            cwd=STORE_REPO,
            conversation_id=THREAD,
            controller_session=name,
            token_hash="a" * 64,
            state_code=SessionState.IDLE,
            turns=1,
            turn_started_at=now,
            turn_ended_at=now,
        )
        db.add(run)
        db.flush()
        db.add(
            Conversation(
                id=run.id,
                project_id=project.id,
                session_kind_code="conversation",
                caller_environment_id=CALLER,
                caller_session=CALLER_SESSION,
            )
        )
        db.add(
            Turn(
                session_id=run.id,
                seq=1,
                author_user_id=caller.id,
                message="/chat",
                words="One",
                started_at=now,
                ended_at=now,
                cause_code=TurnCause.PERSON,
            )
        )
        return caller.id, run.id, person.id, project.id
