"""The helpers the chat service's tests share."""

import json
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from dependency_injector import providers
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession
from werkzeug.wrappers import Request, Response

from app import models
from app.agents.environment_pool import EnvironmentPool
from app.agents.environment_service import EnvironmentService
from app.models import Chat, Item, Project, Turn, User
from app.models.reference import CloseCause, RecordKind, SessionState
from app.services.brief_service import QUOTED_HEADING
from app.services.chat_close_service import ChatCloseService
from app.services.chat_service import ChatService
from app.services.container import ServiceContainer
from app.services.pilot_server import PilotServer
from app.services.relay_service import RelayService
from app.services.session_record_service import StoredRecord, read_records
from app.services.session_start_service import SessionStartService
from app.services.start_gate import WorkSlots
from app.services.supervisor import LoopHandle
from app.services.turn_end_read_service import TurnEndReadService
from app.utils import after_commit as after_commit_module
from app.utils.after_commit import clear_after_commit_callbacks
from tests.support.fake_controller import ServedFakeController
from tests.support.fake_sidecar import STORE_ENVIRONMENT_ID
from tests.support.supervisor import Supervise

MCP_URL = "https://pilot-mcp.example.com/mcp"


STORE_REPO = "/work/PilotProjects"


FOLDER = "/work/Projects/soup-club"


WORDS = "What next?"


CONVERSATION = "conversation-1"


"""The conversation an idle chat's first turn named."""


SOUP = "http://localhost:3500/projects/soup-club"


"""The link of `opened`, the project, on the suite's stage."""


DECISION = """# Which stock?

```decision id=D1
options:
  - Leek
  - Onion
```
"""


class _Sent(ServedFakeController):
    """The fake, keeping each send's message, and each accepted one with the
    conversation its session held; `during_create`, when set, run once, as a
    headless create is answered. With `answering`, an accepted send's turn
    ends at once, its result held for the relay."""

    def __init__(self, keepalive_seconds: float) -> None:
        super().__init__(keepalive_seconds)
        self.sent: list[str] = []
        self.reached: list[tuple[str, str]] = []
        self.answering = False
        self.during_create: Callable[[], None] | None = None

    def _send(self, request: Request, env_id: str, name: str) -> Response:
        message = (request.get_json(silent=True) or {}).get("message")
        self.sent.append(message)
        response = super()._send(request, env_id, name)
        self.reached.append((self.session(env_id, name).session_id, message))
        if self.answering:
            self.finish(env_id, name, "success", "Done.")
        return response

    def _create_session(self, request: Request, env_id: str) -> Response:
        hook, self.during_create = self.during_create, None
        if hook is not None:
            hook()
        return super()._create_session(request, env_id)


def _starts(
    container: ServiceContainer,
    supervise: Supervise,
    *,
    controller_configured: bool = True,
) -> tuple[SessionStartService, RelayService]:
    """The start and the relay on a supervisor of their own, whose loops never
    run, handing Pilot's server at `MCP_URL`."""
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
    slots = WorkSlots(work_max=3, project_max=3)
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
        lease_sender=container.lease_sender(),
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


def _chats(
    container: ServiceContainer, starts: SessionStartService, relays: RelayService
) -> ChatService:
    """The chat service on the container's session of the calling thread."""
    return ChatService(
        db=container.db_session(),
        relay_service=relays,
        session_start_service=starts,
        brief_service=container.brief_service(),
        session_record_service=container.session_record_service(),
        view_service=container.view_service(),
        permalink_service=container.permalink_service(),
        brain_model="opus",
        brain_reasoning_effort="xhigh",
    )


def _send(
    chats: ChatService, project: Project, person: User, words: str = WORDS
) -> Turn:
    turn = chats.send(project.id, person, words)
    return turn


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


def _chat_rows(db: DbSession, project: Project) -> list[Chat]:
    return list(
        db.scalars(
            select(Chat)
            .where(Chat.project_id == project.id)
            .execution_options(populate_existing=True)
        )
    )


def _up(
    services: tuple[SessionStartService, RelayService],
    db: DbSession,
    run_id: uuid.UUID,
) -> models.Session:
    """The chat's start loop run, as its loop calls it: its session up and its
    first Turn sent."""
    services[0].run(run_id, LoopHandle(f"start:{run_id}"))
    clear_after_commit_callbacks()
    return _read(db, run_id)


def _idle_chat(
    services: tuple[SessionStartService, RelayService],
    chats: ChatService,
    db: DbSession,
    fake: _Sent,
    project: Project,
    person: User,
) -> models.Session:
    """The project's chat started with "One", its first turn ended: idle on
    its headless session in the store, which holds the conversation that turn
    named, `CONVERSATION`."""
    first = _send(chats, project, person, "One")
    clear_after_commit_callbacks()
    run = _up(services, db, first.session_id)
    assert run.controller_session is not None
    fake.play(
        STORE_ENVIRONMENT_ID,
        run.controller_session,
        [json.dumps({"type": "system", "subtype": "init", "session_id": CONVERSATION})],
    )
    fake.finish(STORE_ENVIRONMENT_ID, run.controller_session, "success", "Done.")
    services[1].relay(run.id, LoopHandle(f"relay:{run.id}"))
    clear_after_commit_callbacks()
    run = _read(db, run.id)
    assert (run.state_code, run.conversation_id) == (SessionState.IDLE, CONVERSATION)
    fake.sent.clear()
    fake.reached.clear()
    return run


def _before_the_chat(db: DbSession, item: Item) -> None:
    """The item dated before the project's first message, so that no later
    message lists it as added: a test's rows all date from the start of its
    one transaction, its messages among them."""
    item.created_at = datetime.now(UTC) - timedelta(days=1)
    db.flush()


def _badge(item: Item) -> str:
    """The quote of the conftest's `item`, as it stands: open, no document."""
    return (
        f"{QUOTED_HEADING}\n"
        f"1 · decision · Which colour for the badge? · open · no document · {item.id}"
    )


def _quoting(kind: str, ref: str, text: str = "Which stock?") -> str:
    return f'<quoted_{kind} id="{ref}">{text}</quoted_{kind} id="{ref}">'


def _last(db: DbSession, run_id: uuid.UUID) -> tuple[RecordKind, Any]:
    (last,) = read_records(db, run_id, limit=1, newest_first=True)
    return last.record.kind_code, last.record.payload


def _closed(db: DbSession, run_id: uuid.UUID) -> CloseCause | None:
    return db.get_one(Chat, run_id, populate_existing=True).close_cause_code
