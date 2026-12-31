"""The helpers the relay's tests share."""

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
from app.agents.controller_shapes import EnvironmentStatus
from app.agents.environment_service import EnvironmentService
from app.agents.models import Environment as AgentsEnvironment
from app.database import scoped_session
from app.engine.bus import EngineEvent, ProjectChanged, WorkMoved
from app.models import (
    Chat,
    ClarificationRun,
    Document,
    Item,
    Project,
    Turn,
    User,
    Work,
)
from app.models.reference import (
    ChatKind,
    RecordKind,
    SessionState,
    TurnCause,
    UserKind,
    WorkTrigger,
)
from app.services.chat_close_service import ChatCloseService
from app.services.container import ServiceContainer
from app.services.controller_session_shapes import HeadlessCreateRequest
from app.services.fake_controller_state import FinishOutcome
from app.services.pilot_server import PilotServer
from app.services.project_chat_use import ProjectChatUse
from app.services.relay_send import Words
from app.services.relay_service import RelayService
from app.services.session_record_service import StoredRecord, read_records
from app.services.session_use import SessionUses
from app.services.start_gate import WorkSlots
from app.services.supervisor import LoopHandle
from app.services.turn_end_read_service import READ_JOB, TurnEndReadService
from app.utils.after_commit import clear_after_commit_callbacks
from app.utils.lifecycle_coordinator import LifecycleCoordinator
from tests.support.environments import add_agents_environment, store_environment
from tests.support.fake_controller import (
    ControllerClient,
    ServedFakeController,
    raw_turn,
)
from tests.support.starts import configured_starts
from tests.support.supervisor import Supervise, wait_until

ENV = "env-a"


NOTES = "/work/Example/notes.md"


MCP_URL = "https://pilot-mcp.example.com/mcp"


SUBJECT = "subject-ada"


STOP_AFTER = timedelta(minutes=30)


SUPERVISOR_LOGGER = "app.services.supervisor"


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


def _headless(fake: ServedFakeController, client: ControllerClient) -> str:
    """A running environment with one idle headless session; its name."""
    fake.add_environment(ENV, name="Env-A", status="running")
    return client.sessions.create_headless_session(ENV, HeadlessCreateRequest()).name


def _carrying_on(client: ControllerClient, conversation: str) -> str:
    """A headless session created to carry `conversation` on, in the running
    environment; its name."""
    return client.sessions.create_headless_session(
        ENV, HeadlessCreateRequest(resume=conversation)
    ).name


def _environment_row(
    db: DbSession, *, pod: datetime | None = None, due: datetime | None = None
) -> AgentsEnvironment:
    """The environment's row, as Pilot's own start left it, its claim on the pod
    that started at `pod`."""
    return add_agents_environment(
        db,
        ENV,
        "Env-A",
        last_state="running",
        server_started_at=datetime.now(UTC) - timedelta(hours=1),
        started_pod_at=pod,
        stop_due_at=due,
    )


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


def _row(db: DbSession) -> AgentsEnvironment:
    return db.scalars(
        select(AgentsEnvironment)
        .where(AgentsEnvironment.id == ENV)
        .execution_options(populate_existing=True)
    ).one()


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


def _item_done(db: DbSession, run: models.Session) -> tuple[Any, ...]:
    item = db.get_one(Item, run.id, populate_existing=True)
    return item.done_at, item.done_cause_code, item.done_by_user_id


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


def _turns(db: DbSession, run: models.Session) -> list[Turn]:
    return list(
        db.scalars(
            select(Turn)
            .where(Turn.session_id == run.id)
            .order_by(Turn.seq)
            .execution_options(populate_existing=True)
        )
    )


CREATABLE = """---
title: Camp site
slug: camp-site
---

A site for the summer camp.
"""


"""A draft Create opens."""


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


LIMIT = "Weekly limit reached ∙ resets Jan 4, 12am"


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
