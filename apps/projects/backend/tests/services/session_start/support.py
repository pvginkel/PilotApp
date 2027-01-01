"""The helpers the session start's tests share."""

import json
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import requests
from dependency_injector import providers
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession
from werkzeug.wrappers import Request, Response

from app import models
from app.agents.controller_shapes import EnvironmentStatus
from app.agents.environment_claim_stop import ClaimStop
from app.agents.environment_pool import EnvironmentPool
from app.agents.environment_service import EnvironmentService
from app.agents.environment_upkeep import EnvironmentUpkeep
from app.agents.lease_starts import LeaseStarts
from app.agents.models import Environment as AgentsEnvironment
from app.database import scoped_session
from app.engine.bus import EngineEvent, ProjectChanged, WorkMoved
from app.models import Environment, Project, Turn, UsageReading, User, WindowShare, Work
from app.models.reference import (
    ProjectState,
    RecordKind,
    SessionState,
    TurnCause,
    UsageWindow,
    UserKind,
    WorkTrigger,
)
from app.services.chat_close_service import ChatCloseService
from app.services.container import ServiceContainer
from app.services.controller_outage import ControllerOutage
from app.services.fake_controller_records import CLIENT_NAME, FakeControllerProblem
from app.services.lease_sender import LeaseSender
from app.services.pilot_server import PilotServer
from app.services.relay_send import STARTING
from app.services.relay_service import RelayService
from app.services.session_record_service import StoredRecord, read_records
from app.services.session_start_service import SessionStartService
from app.services.start_gate import WorkSlots
from app.services.supervisor import LoopHandle
from app.services.turn_end_read_service import TurnEndReadService
from app.services.usage_halts import UsageHalts
from app.utils.after_commit import clear_after_commit_callbacks
from app.utils.lifecycle_coordinator import LifecycleCoordinator
from tests.support.environments import add_agents_environment, store_environment
from tests.support.fake_controller import FAKE_CONTROLLER_TOKEN, ServedFakeController
from tests.support.supervisor import Supervise

REPO = "example/Example"


SLUG = "camp"


CWD = "/work/Example"


BRIEF = "Rename the badge."


STOP_AFTER = timedelta(minutes=30)


DELETE_AFTER = timedelta(days=7)


PREPARING = {"type": STARTING, "text": "Preparing camp…"}


STARTING_ENV = {"type": STARTING, "text": "Starting camp…"}


CREATING = {"type": STARTING, "text": "Creating the session…"}


CREATE_ENVIRONMENT = "POST /environments"


MCP_URL = "https://pilot-mcp.example.com/mcp"


SUPERVISOR_LOGGER = "app.services.supervisor"


START_LOGGER = "app.services.session_start_held"


class _Recording(ServedFakeController):
    """The fake, keeping each environment create's body and the env id it
    made, and each headless create's body, refusing every send with `502
    worker-unreachable` while `refuse_sends` is set, and answering the next
    reset, made, with an ingress's `502` while `lose_reset` is set, as a
    reset whose `202` was lost leaves it, and each send's message; refusing
    each file write with `refuse_next_writes`' first, which it takes, while
    it has one, else with `refuse_writes` while it is set.
    `during_provision`,
    `during_rename`, `during_start`, `during_settle`, `during_create`,
    `during_snapshot` and `during_send`, when set, run once, as an
    environment's create, its rename, its start, its `wait`, a headless
    create, a session's snapshot or a send is answered: another process's
    action then, or the controller going down after that call."""

    def __init__(self, keepalive_seconds: float) -> None:
        super().__init__(keepalive_seconds)
        self.environment_bodies: list[dict[str, Any]] = []
        self.created: list[str] = []
        self.create_bodies: list[dict[str, Any]] = []
        self.sent: list[str] = []
        self.refuse_sends = False
        self.lose_reset = False
        self.refuse_next_writes: list[FakeControllerProblem] = []
        self.refuse_writes: FakeControllerProblem | None = None
        self.during_provision: Callable[[], None] | None = None
        self.during_rename: Callable[[], None] | None = None
        self.during_start: Callable[[], None] | None = None
        self.during_create: Callable[[], None] | None = None
        self.during_settle: Callable[[], None] | None = None
        self.during_snapshot: Callable[[], None] | None = None
        self.during_send: Callable[[], None] | None = None

    def _create_environment(self, request: Request) -> Response:
        self.environment_bodies.append(request.get_json(silent=True) or {})
        hook, self.during_provision = self.during_provision, None
        if hook is not None:
            hook()
        response = super()._create_environment(request)
        self.created.append(json.loads(response.get_data())["envId"])
        return response

    def _rename(self, request: Request, env_id: str) -> Response:
        hook, self.during_rename = self.during_rename, None
        if hook is not None:
            hook()
        return super()._rename(request, env_id)

    def _start(self, request: Request, env_id: str) -> Response:
        hook, self.during_start = self.during_start, None
        if hook is not None:
            hook()
        return super()._start(request, env_id)

    def _write_file(self, request: Request, env_id: str) -> Response:
        if self.refuse_next_writes:
            raise self.refuse_next_writes.pop(0)
        if self.refuse_writes is not None:
            raise self.refuse_writes
        return super()._write_file(request, env_id)

    def _reset_environment(self, request: Request, env_id: str) -> Response:
        response = super()._reset_environment(request, env_id)
        if self.lose_reset:
            self.lose_reset = False
            return Response("upstream unavailable", status=502)
        return response

    def _get_session(self, request: Request, env_id: str, name: str) -> Response:
        hook, self.during_snapshot = self.during_snapshot, None
        if hook is not None:
            hook()
        return super()._get_session(request, env_id, name)

    def _get_environment(self, request: Request, env_id: str) -> Response:
        if "wait" in request.args:
            hook, self.during_settle = self.during_settle, None
            if hook is not None:
                hook()
        return super()._get_environment(request, env_id)

    def _create_session(self, request: Request, env_id: str) -> Response:
        self.create_bodies.append(request.get_json(silent=True) or {})
        hook, self.during_create = self.during_create, None
        if hook is not None:
            hook()
        return super()._create_session(request, env_id)

    def _send(self, request: Request, env_id: str, name: str) -> Response:
        self.sent.append((request.get_json(silent=True) or {}).get("message"))
        if self.refuse_sends:
            raise FakeControllerProblem(
                502, "worker-unreachable", f"the worker of {env_id} does not answer"
            )
        hook, self.during_send = self.during_send, None
        if hook is not None:
            hook()
        return super()._send(request, env_id, name)

    def managed(self) -> list[dict[str, Any]]:
        """The fleet's environments Pilot's client manages, as the list
        filtered by it answers."""
        response = requests.get(
            f"{self.url}/environments",
            params={"managedBy": CLIENT_NAME},
            headers={"Authorization": f"Bearer {FAKE_CONTROLLER_TOKEN}"},
            timeout=5,
        )
        response.raise_for_status()
        items: list[dict[str, Any]] = response.json()["items"]
        return items


def _services(
    container: ServiceContainer,
    supervise: Supervise,
    *,
    stop_after: timedelta = STOP_AFTER,
    delete_after: timedelta = DELETE_AFTER,
    controller_configured: bool = True,
    outage: ControllerOutage | None = None,
    halts: UsageHalts | None = None,
    work_max: int = 3,
    project_max: int = 3,
    mcp_url: str | None = None,
) -> tuple[
    SessionStartService, EnvironmentService, EnvironmentPool, LifecycleCoordinator
]:
    """The start's services on a supervisor of their own, the claim's stop
    among them, on the client's outage unless `outage` gives another, on the
    container's usage halts unless `halts` gives others, and on a slot of
    their own of `work_max` and `project_max`, as a process of its own has;
    their creates hand Pilot's MCP server at `mcp_url`, none when it is None.
    The start is the container's, which the job after a worker's turn starts
    through, and so are the environments', by which a list of the leases arms and
    clears the deadlines, and what Agents gives and brings up an environment by."""
    supervisor, coordinator = supervise(container)
    environments = EnvironmentService(
        container=container,
        stop_after_seconds=stop_after.total_seconds(),
    )
    container.environment_service.override(providers.Object(environments))
    ClaimStop(
        container=container,
        upkeep=EnvironmentUpkeep(supervisor),
        environment_service=environments,
    )
    pool = EnvironmentPool(
        container=container,
        supervisor=supervisor,
        environment_service=environments,
        delete_after_seconds=delete_after.total_seconds(),
    )
    container.lease_starts.override(
        providers.Object(LeaseStarts(container, environments, pool))
    )
    slots = WorkSlots(work_max=work_max, project_max=project_max)
    pilot_server = PilotServer(mcp_url)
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
        relay_service=relays,
        controller_outage=outage or container.controller_outage(),
        work_slots=slots,
        usage_halts=halts or container.usage_halts(),
        pilot_server=pilot_server,
        controller_configured=controller_configured,
        environment_store=container.environment_store(),
    )
    container.session_start_service.override(providers.Object(starts))
    return starts, environments, pool, coordinator


def _sends_its_leases(starts: SessionStartService) -> None:
    """Agents gets the leases behind each commit from here on, as a running app has it:
    the start's own supervisor, still to be started, runs what sends them."""
    container = starts._container
    LeaseSender(
        starts._supervisor, container.lease_registrations(), container.agents()
    ).follow(container.session_maker())


def _start_work(
    starts: SessionStartService,
    db: DbSession,
    project: Project,
    plan_task_id: str | None = None,
    *,
    repo: str = REPO,
) -> Work:
    work = starts.start_work(
        db,
        project.id,
        repo,
        title="Renaming the badge",
        brief=BRIEF,
        message=BRIEF,
        cwd=CWD,
        plan_task_id=plan_task_id,
    )
    clear_after_commit_callbacks()
    return work


def _start(
    starts: SessionStartService, db: DbSession, project: Project
) -> models.Session:
    """A work item's start written, its Session as it stands."""
    return _read(db, _start_work(starts, db, project).id)


def _token(body: dict[str, Any]) -> str:
    """The token a headless create's body carries as `PILOT_TOKEN`, the
    server's endpoint as `PILOT_MCP_URL` beside it."""
    token_entry, url_entry = body["env"]
    name, _, token = token_entry.partition("=")
    assert name == "PILOT_TOKEN"
    assert url_entry.partition("=")[0] == "PILOT_MCP_URL"
    return token


def _run(starts: SessionStartService, run: models.Session) -> None:
    """The start loop's run, as its loop calls it."""
    starts.run(run.id, LoopHandle(f"start:{run.id}"))


def _brought_up(
    starts: SessionStartService, db: DbSession, project: Project
) -> models.Session:
    """A work item whose start ran to its environment's bring-up, its loop
    told to stop there: in an environment of its own, with no controller
    session."""
    run = _start(starts, db, project)
    stopped = LoopHandle(f"start:{run.id}")
    stopped._request_stop()
    starts.run(run.id, stopped)
    run = _read(db, run.id)
    assert run.environment_id is not None and run.controller_session is None
    return run


def _records(db: DbSession, run_id: uuid.UUID) -> list[StoredRecord]:
    return read_records(db, run_id, limit=1000)


def _server(db: DbSession, run_id: uuid.UUID) -> list[tuple[int | None, Any]]:
    """The Session's `server` records: each one's Turn's number and payload."""
    return [
        (stored.turn, stored.record.payload)
        for stored in _records(db, run_id)
        if stored.record.kind_code == RecordKind.SERVER
    ]


def _turns(db: DbSession, run_id: uuid.UUID) -> list[Turn]:
    return list(
        db.scalars(
            select(Turn)
            .where(Turn.session_id == run_id)
            .order_by(Turn.seq)
            .execution_options(populate_existing=True)
        )
    )


def _read(db: DbSession, run_id: uuid.UUID) -> models.Session:
    return db.get_one(models.Session, run_id, populate_existing=True)


def _env(db: DbSession, run_id: uuid.UUID) -> str:
    """The id of the Session's Environment, which its start provided."""
    env_id = _read(db, run_id).environment_id
    assert env_id is not None
    return env_id


def _row(db: DbSession, env_id: str) -> AgentsEnvironment:
    return db.get_one(AgentsEnvironment, env_id, populate_existing=True)


def _moves(events: list[EngineEvent]) -> list[EngineEvent]:
    """What the browsers hear of: the work items' moves and the projects'."""
    return [event for event in events if isinstance(event, WorkMoved | ProjectChanged)]


def _assert_failed(
    db: DbSession, run_id: uuid.UUID, reason: str | None = None
) -> models.Session:
    """The Session `failed` (F125): its error, its brief no longer in flight,
    no current line."""
    run = _read(db, run_id)
    assert run.state_code == SessionState.FAILED
    assert run.error is not None
    if reason is not None:
        assert run.error == reason
    assert run.current_line is None
    (brief,) = _turns(db, run_id)
    assert brief.ended_at is not None
    assert run.turn_ended_at == brief.ended_at
    return run


def _sends(fake: ServedFakeController, env_id: str, name: str) -> int:
    return fake.calls.count(
        f"POST /environments/{env_id}/sessions/headless/{name}/messages"
    )


def _chat(
    db: DbSession, project: Project, environment: Environment, state: SessionState
) -> models.Session:
    """A Chat's Session in the store's environment, its brief written: no
    work item's."""
    run = models.Session(
        project_id=project.id,
        environment_id=environment.id,
        kind_code="chat",
        cwd=CWD,
        token_hash=uuid.uuid4().hex,
        state_code=state,
        turns=1,
        turn_started_at=datetime.now(UTC),
    )
    db.add(run)
    db.flush()
    db.add(
        Turn(
            session_id=run.id,
            seq=1,
            message=BRIEF,
            started_at=datetime.now(UTC),
            cause_code=TurnCause.BRIEF,
        )
    )
    db.flush()
    return run


def _job(
    container: ServiceContainer,
    db: DbSession,
    project: Project,
    environment: Environment,
    state: SessionState,
) -> models.Session:
    """The setup's Session in the store's environment, placed as Pilot's
    work item, its brief written."""
    run = _chat(db, project, environment, state)
    run.kind_code = "job"
    db.flush()
    container.record_service().place_work(
        project, run, "Setting up the project", trigger=WorkTrigger.SETUP
    )
    return run


FREE = "example-example-free"


def _free(
    db: DbSession,
    fake: ServedFakeController,
    env_id: str = FREE,
    *,
    name: str | None = None,
    freed_at: datetime | None = None,
    state: EnvironmentStatus = "stopped",
) -> AgentsEnvironment:
    """An environment of Pilot's own made from the repository, free and
    `state`, running under Pilot's claim on its pod, its row as the fleet
    reports it, its delete deadline set from `freed_at`."""
    fake.add_environment(env_id, name=name, repo=REPO, status=state)
    now = datetime.now(UTC)
    row = add_agents_environment(
        db,
        env_id,
        name or env_id,
        last_seen_at=now,
        last_state=state,
        server_created_at=now - timedelta(days=2),
        repo=REPO,
        delete_due_at=(freed_at or now - timedelta(hours=1)) + DELETE_AFTER,
        pooled=True,
    )
    if state == "running":
        row.server_started_at = now - timedelta(hours=1)
        row.started_pod_at = fake.environment(env_id).pod_started_at
    db.flush()
    return row


def _project_named(db: DbSession, person: User, slug: str) -> Project:
    opened = Project(
        created_by_user_id=person.id, state_code=ProjectState.OPEN, slug=slug
    )
    db.add(opened)
    db.flush()
    return opened


def _calls_on(fake: ServedFakeController, env_id: str) -> list[str]:
    return [call for call in fake.calls if f"/environments/{env_id}" in call]


def _verbs(fake: ServedFakeController, env_id: str) -> list[str]:
    """The environment's renames, stops, resets and starts, in order."""
    return [
        call.rsplit("/", 1)[1]
        for call in _calls_on(fake, env_id)
        if call.endswith(("/rename", "/stop", "/reset", "/start"))
    ]


NAMED = "example-other-1a2b3c"


NAMED_NAME = "Other-1"


STARTING_NAMED = {"type": STARTING, "text": f"Starting {NAMED_NAME}…"}


def _not_pilots(
    fake: ServedFakeController, state: EnvironmentStatus = "stopped"
) -> None:
    """An environment of the fleet Pilot did not create, `state`: Pilot has
    no row of it."""
    fake.add_environment(NAMED, name=NAMED_NAME, repo="example/Other", status=state)


def _named(starts: SessionStartService, db: DbSession, env_id: str) -> None:
    """The environment asked for by name, and the copy made by the answer, as
    `add_item` makes it."""
    starts._copies.take(db, starts.named_environment(db, env_id))


def _place_in(
    starts: SessionStartService,
    db: DbSession,
    project: Project,
    env_id: str = NAMED,
) -> models.Session:
    """A work item placed in the environment by name, as `add_item` places
    one: the environment's row made, then the placing."""
    _named(starts, db, env_id)
    work = starts.start_work_in(
        db,
        project.id,
        env_id,
        title="Renaming the badge",
        brief=BRIEF,
        message=BRIEF,
        cwd=CWD,
    )
    clear_after_commit_callbacks()
    return _read(db, work.id)


def _held(starts: SessionStartService, db: DbSession, project: Project) -> Work:
    """A work item whose start the gate held, written as `_start_work` writes
    one."""
    work = _start_work(starts, db, project)
    assert _read(db, work.id).state_code == SessionState.HELD
    return work


def _release(starts: SessionStartService) -> None:
    """The release loop's run, as its loop calls it."""
    starts.release(LoopHandle("start:held"))


def _usage(
    db: DbSession, *, week: float | None, five_hour: float | None, stale: bool = False
) -> None:
    """A Usage Reading recorded now with these shares, fresh unless `stale`,
    None leaving a window out; with neither, one recorded for the usage
    endpoint's answer alone."""
    now = datetime.now(UTC)
    reading = UsageReading(
        taken_at=now, received_at=now, stale=stale, answer={"note": "Heron"}
    )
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
        if share is not None
    )
    db.flush()


def _committed_project(container: ServiceContainer) -> uuid.UUID:
    with scoped_session(container) as db:
        store_environment(db)
        person = User(
            kind_code=UserKind.PERSON,
            subject="subject-ada",
            handle="ada",
            name="Ada Example",
            avatar_slot=1,
        )
        db.add(person)
        db.flush()
        project = Project(
            created_by_user_id=person.id, state_code=ProjectState.OPEN, slug=SLUG
        )
        db.add(project)
        db.flush()
        return project.id


def _committed(container: ServiceContainer, run_id: uuid.UUID) -> models.Session:
    with scoped_session(container) as db:
        run = db.get_one(models.Session, run_id)
        db.expunge(run)
        return run


def _committed_env(container: ServiceContainer, run_id: uuid.UUID) -> str:
    env_id = _committed(container, run_id).environment_id
    assert env_id is not None
    return env_id


def _committed_work(
    starts: SessionStartService, container: ServiceContainer, project_id: uuid.UUID
) -> uuid.UUID:
    """A work item's start written and committed: its loop runs once it
    commits, where a supervisor runs."""
    with scoped_session(container) as db:
        return starts.start_work(
            db, project_id, REPO, title="Renaming", brief=BRIEF, message=BRIEF, cwd=CWD
        ).id
