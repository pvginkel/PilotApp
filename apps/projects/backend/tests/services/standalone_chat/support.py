"""The helpers the standalone chat's tests share."""

import json
import uuid
from datetime import UTC, datetime, timedelta
from queue import Empty
from typing import Any

from dependency_injector import providers
from sqlalchemy import func, select
from sqlalchemy.orm import Session as DbSession
from werkzeug.wrappers import Request, Response

from app import models
from app.agents.controller_shapes import EnvironmentStatus
from app.agents.environment_person_start import PersonStart
from app.agents.environment_pool import EnvironmentPool
from app.agents.environment_service import EnvironmentService
from app.models import StandaloneChat, StandaloneChatRun, Turn, User
from app.models.reference import SessionState
from app.services.chat_close_service import ChatCloseService
from app.services.container import ServiceContainer
from app.services.environment_store import STORE_REPOSITORY
from app.services.fake_controller_records import FakeControllerProblem
from app.services.pilot_server import PilotServer
from app.services.relay_service import RelayService
from app.services.session_record_service import read_records
from app.services.session_start_service import SessionStartService
from app.services.sse_connection_manager import SSEConnection
from app.services.standalone_chat_service import StandaloneChatService
from app.services.standalone_chat_title import StandaloneChatTitles
from app.services.standalone_chat_use import EVENT_NAME, _Told
from app.services.start_gate import WorkSlots
from app.services.supervisor import LoopHandle
from app.services.turn_end_read_service import TurnEndReadService
from app.utils import after_commit as after_commit_module
from app.utils.after_commit import clear_after_commit_callbacks
from tests.support.fake_controller import ServedFakeController
from tests.support.supervisor import Supervise

MCP_URL = "https://pilot-mcp.example.com/mcp"


ENV = "example-camp-1a2b3c"


ENV_NAME = "Camp-1"


REPO = "example/Camp"


CWD = "/work/Camp"


WORDS = "Why does the badge render twice?"


THREAD = "thread-1"


"""Claude Code's conversation a run's first turn named."""


CLOSE_AFTER = 3300


"""`chat_close_timeout`, in seconds."""


POD_FAILED = "The environment's pod cannot start"


NO_FOLDER = "no such file or directory: '/work/Camp'"


"""The title of the listing of the chat's folder where its environment's tree
has none."""


IN_CWD = f"{CWD}/README.md"


"""A file of the chat's folder: the fake's tree holds a folder while a file is
in it."""


REFUSED = "unknown model"


"""The title of a headless create the controller refuses."""


class _Chats(ServedFakeController):
    """The fake, keeping each headless create's body and each send's
    message; running `during_settle` once, as a bring-up's wait is answered,
    `during_create` once, as a headless create is, and `during_send` as each
    message comes in; and refusing each create with `refusal` while it is
    set."""

    def __init__(self, keepalive_seconds: float) -> None:
        super().__init__(keepalive_seconds)
        self.create_bodies: list[dict[str, Any]] = []
        self.sent: list[str] = []
        self.during_settle: Any = None
        self.during_create: Any = None
        self.during_send: Any = None
        self.refusal: FakeControllerProblem | None = None

    def _create_session(self, request: Request, env_id: str) -> Response:
        self.create_bodies.append(request.get_json(silent=True) or {})
        hook, self.during_create = self.during_create, None
        if hook is not None:
            hook()
        if self.refusal is not None:
            raise self.refusal
        return super()._create_session(request, env_id)

    def _send(self, request: Request, env_id: str, name: str) -> Response:
        self.sent.append((request.get_json(silent=True) or {}).get("message"))
        if self.during_send is not None:
            self.during_send()
        return super()._send(request, env_id, name)

    def _get_environment(self, request: Request, env_id: str) -> Response:
        if "wait" in request.args:
            hook, self.during_settle = self.during_settle, None
            if hook is not None:
                hook()
        return super()._get_environment(request, env_id)


def _with_folder(fake: _Chats, env_id: str) -> None:
    """The chat's folder, `CWD`, on the environment's tree, where a chat in
    an environment's start lists it before its create."""
    fake.put_file(env_id, IN_CWD, b"# Camp\n")


def _person_start(container: ServiceContainer) -> PersonStart:
    """The start for a person on the test's outage, the container's for the
    test: its Singleton outlives the test, and the outage with it."""
    start = PersonStart(
        container=container,
        environment_service=container.environment_service(),
        outage=container.controller_outage(),
        tell_ended=container.environment_pages().start_ended,
    )
    container.environment_person_start.override(providers.Object(start))
    return start


def _services(
    container: ServiceContainer, supervise: Supervise
) -> tuple[SessionStartService, RelayService]:
    """The start and the relay on a supervisor of their own, whose loops never
    run, handing Pilot's server at `MCP_URL` to a create with a surface."""
    _person_start(container)
    supervisor, _ = supervise(container)
    environments = EnvironmentService(container=container, stop_after_seconds=1800)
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
        environment_pool=EnvironmentPool(
            container=container,
            supervisor=supervisor,
            environment_service=environments,
            delete_after_seconds=604800,
        ),
        relay_service=relays,
        controller_outage=container.controller_outage(),
        work_slots=slots,
        usage_halts=container.usage_halts(),
        pilot_server=pilot_server,
        controller_configured=True,
        environment_store=container.environment_store(),
    )
    return starts, relays


def _chats(
    container: ServiceContainer,
    services: tuple[SessionStartService, RelayService],
    *,
    controller_configured: bool = True,
) -> StandaloneChatService:
    """The service on the container's session of the calling thread, the
    brain's model and effort `opus` and `xhigh`."""
    return StandaloneChatService(
        db=container.db_session(),
        container=container,
        relay_service=services[1],
        session_start_service=services[0],
        session_record_service=container.session_record_service(),
        environment_copies=container.environment_copies(),
        lease_sender=container.lease_sender(),
        controller_configured=controller_configured,
        brain_model="opus",
        brain_reasoning_effort="xhigh",
    )


def _first(
    chats: StandaloneChatService, person: User, words: str = WORDS, **picked: Any
) -> Turn:
    return chats.first_send(person, words, ENV, CWD, **picked)


def _read(db: DbSession, run_id: uuid.UUID) -> models.Session:
    return db.get_one(models.Session, run_id, populate_existing=True)


def _chat_of(db: DbSession, run_id: uuid.UUID) -> StandaloneChat:
    run = db.get_one(StandaloneChatRun, run_id, populate_existing=True)
    return db.get_one(StandaloneChat, run.standalone_chat_id, populate_existing=True)


def _counts(db: DbSession) -> tuple[int, int, int, int]:
    """The chats, the runs, the Sessions and the Turns."""
    return tuple(  # type: ignore[return-value]
        db.scalar(select(func.count()).select_from(table)) or 0
        for table in (StandaloneChat, StandaloneChatRun, models.Session, Turn)
    )


def _told() -> list[tuple[uuid.UUID, str]]:
    """Chat's events the transaction holds for its commit."""
    return [
        (callback.chat_id, callback.change)
        for callback in after_commit_module._callbacks.get()
        if isinstance(callback, _Told)
    ]


def _up(
    services: tuple[SessionStartService, RelayService], db: DbSession, run_id: uuid.UUID
) -> models.Session:
    """The run's start loop run, as its loop calls it."""
    services[0].run(run_id, LoopHandle(f"start:{run_id}"))
    clear_after_commit_callbacks()
    return _read(db, run_id)


def _answered(
    services: tuple[SessionStartService, RelayService],
    db: DbSession,
    fake: _Chats,
    run_id: uuid.UUID,
    *,
    error: bool = False,
) -> models.Session:
    """The run's turn in flight answered to its end, naming `THREAD`, and
    relayed as its loop relays it."""
    run = _read(db, run_id)
    assert run.environment_id is not None and run.controller_session is not None
    env_id, name = run.environment_id, run.controller_session
    fake.play(
        env_id,
        name,
        [json.dumps({"type": "system", "subtype": "init", "session_id": THREAD})],
    )
    if error:
        fake.finish(env_id, name, "error", "Claude's usage limit hit")
    else:
        fake.finish(env_id, name, "success", "Twice, by the effect.")
    services[1].relay(run_id, LoopHandle(f"relay:{run_id}"))
    return _read(db, run_id)


def _idle(
    services: tuple[SessionStartService, RelayService],
    chats: StandaloneChatService,
    db: DbSession,
    fake: _Chats,
    person: User,
) -> models.Session:
    """A chat made with `WORDS`, its first turn ended: its run idle on its
    headless session, which holds `THREAD`."""
    first = _first(chats, person)
    clear_after_commit_callbacks()
    _up(services, db, first.session_id)
    run = _answered(services, db, fake, first.session_id)
    clear_after_commit_callbacks()
    assert (run.state_code, run.conversation_id) == (SessionState.IDLE, THREAD)
    fake.sent.clear()
    return run


def _changes(connection: SSEConnection) -> list[tuple[str, str]]:
    """Chat's events the connection holds, each its chat and its change."""
    changes = []
    while True:
        try:
            frame = connection.next_frame(timeout=0)
        except Empty:
            return changes
        assert frame is not None
        event = json.loads(frame.removeprefix("data: "))
        if event["type"] == EVENT_NAME:
            changes.append((event["payload"]["chat_id"], event["payload"]["change"]))


def _chat_id(db: DbSession, run_id: uuid.UUID) -> uuid.UUID:
    return _chat_of(db, run_id).id


def _closed_at(db: DbSession, run_id: uuid.UUID) -> datetime | None:
    return db.get_one(StandaloneChatRun, run_id, populate_existing=True).closed_at


def _last(db: DbSession, run_id: uuid.UUID) -> Any:
    """The run's last record's payload."""
    return read_records(db, run_id, limit=1, newest_first=True)[0].record.payload


def _running(
    services: tuple[SessionStartService, RelayService],
    chats: StandaloneChatService,
    db: DbSession,
    fake: _Chats,
    person: User,
) -> models.Session:
    """A chat whose second turn runs on its run's headless session, which
    holds `THREAD`."""
    run = _idle(services, chats, db, fake, person)
    chats.send(_chat_id(db, run.id), person, "And the header?")
    clear_after_commit_callbacks()
    run = _read(db, run.id)
    assert run.state_code == SessionState.RUNNING
    return run


def _due(db: DbSession, run: models.Session) -> None:
    """The run's last turn ended past the timeout."""
    run.turn_ended_at = datetime.now(UTC) - timedelta(seconds=CLOSE_AFTER + 60)
    db.flush()


def _closed_on_the_timer(
    db: DbSession, closes: ChatCloseService, run: models.Session
) -> uuid.UUID:
    """The run closed by the timer, its Session made an hour back, and its
    chat's id: the test's one transaction gives every Session it makes the
    same `created_at`, where each run's is its own transaction's."""
    run.created_at -= timedelta(hours=1)
    _due(db, run)
    closes.run_close_timer(db)
    return _chat_id(db, run.id)


def _title(titles: StandaloneChatTitles, db: DbSession, chat_id: uuid.UUID) -> str:
    """The chat's title once its read has run, as its loop runs it."""
    titles.read(chat_id, LoopHandle(f"chat-title:{chat_id}"))
    return db.get_one(StandaloneChat, chat_id, populate_existing=True).title


STORE_ROOT = "/work/PilotProjects"


"""The store repo's root, a Pilot chat's cwd."""


ASKED = "Which projects waited on me longest this week?"


def _in_the_fleet(fake: _Chats, env_id: str, status: EnvironmentStatus) -> None:
    """A store in the fleet, `status`, its repo's root on its tree."""
    fake.add_environment(
        env_id, name="PilotProjects", repo=STORE_REPOSITORY, status=status, exempt=True
    )
    fake.put_file(env_id, f"{STORE_ROOT}/CLAUDE.md", b"# Pilot\n")


def _to_pilot(
    chats: StandaloneChatService, person: User, words: str = ASKED, **picked: Any
) -> Turn:
    return chats.first_send_to_pilot(person, words, **picked)
