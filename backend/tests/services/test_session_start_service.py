"""The session start of a work item placed by repository, in an environment of
Pilot's own its start takes free or creates (design 2 §13.2, §13.5, §7.1;
F88.1, F125, F143.1; decision 38; DB 240; V05, V15, V19), and the work item it
is (DB Work, decision 3); the gate every start passes, the held start and its
release (§13.4, §8.2; F141.5; DB 229, 230; V16, V24); the conversation of a run
whose documents are all closed continued as a new work item (decision 44;
F26.7, F65; DB 241); a usage halt's hard stop (F135.6; DB 269); the nudge
owed to a work item the hard stop stopped or whose turn ended under a halt or a
pause (F135.3, F141.3; DB 232); the Hold of each period a start is held (DB
Usage, Hold; 360 to 362, 559).

The start's write and its loop's run are on the test's session: the run is
called as its loop calls it. `TestStartLoop` and `TestHeldLoop` run the loops
from the write's commit on a database of their own, as the supervisor does."""

import json
import logging
import threading
import uuid
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import quote

import pytest
import requests
from dependency_injector import providers
from flask import Flask
from psycopg.errors import LockNotAvailable
from sqlalchemy import inspect, select, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session as DbSession
from werkzeug.wrappers import Request, Response

from app import models
from app.app_config import HaltSetting
from app.core_exceptions import ExternalServiceException
from app.database import scoped_session
from app.engine.bus import (
    EngineBus,
    EngineEvent,
    ProjectChanged,
    TreeHashMoved,
    WorkMoved,
    _Delivery,
)
from app.engine.paths import TIMELINE, tree_path
from app.exceptions import InvalidOperationException, RecordNotFoundException
from app.models import (
    Block,
    ClaimAssignment,
    ClarificationRun,
    Conversation,
    Document,
    Environment,
    Hold,
    Item,
    PlanTask,
    ProgressStep,
    Project,
    ProjectTransition,
    StoreUpdate,
    Turn,
    UsageReading,
    User,
    WindowShare,
    Work,
    WriterQuestion,
)
from app.models.reference import (
    EnvironmentUse,
    HoldKind,
    ProgressState,
    ProjectState,
    RecordKind,
    SessionState,
    StoreUpdateAct,
    TaskStatus,
    TransitionKind,
    TurnCause,
    UsageWindow,
    UserKind,
    WorkTrigger,
)
from app.schemas.pilot_work import ProgressStepSchema
from app.schemas.timeline_work import HeldReason, StopCause
from app.services.auth_service import AuthContext
from app.services.chat_close_service import ChatCloseService
from app.services.container import ServiceContainer
from app.services.controller_outage import ControllerOutage
from app.services.controller_shapes import (
    ControllerProblem,
    ControllerProblemType,
    EnvironmentStatus,
    HeadlessCreateRequest,
)
from app.services.environment_claim_stop import ClaimStop
from app.services.environment_pool import EnvironmentPool
from app.services.environment_service import GONE, EnvironmentService
from app.services.environment_store import NO_STORE
from app.services.environment_upkeep import EnvironmentUpkeep
from app.services.fake_controller_records import CLIENT_NAME, FakeControllerProblem
from app.services.fake_controller_state import FinishOutcome
from app.services.job_service import NEXT_TITLE
from app.services.pilot_server import PilotServer, token_hash
from app.services.relay_send import SEND_FAILED, SESSION_GONE, STARTING
from app.services.relay_service import CONTINUE, STOPPED_UNSENT, RelayService
from app.services.session_record_service import StoredRecord, read_records
from app.services.session_scope import GRANTS_FILE
from app.services.session_start_held import (
    RELEASE_KEY,
    START_FAILED,
    START_FAILED_KEY,
    START_JOB,
)
from app.services.session_start_resume import (
    NUDGE,
    NUDGE_AFTER_A_PAUSE,
    NUDGE_AFTER_A_STOP,
    NUDGE_KEY,
)
from app.services.session_start_service import THE_STORE, SessionStartService
from app.services.session_start_stops import HARD_STOP_KEY, PASS_STOPPED_KEY
from app.services.start_gate import Held, WorkSlots, queued
from app.services.store_update_service import stopped_by
from app.services.supervisor import LoopHandle, LoopRun
from app.services.timeline_status import work_status
from app.services.turn_end_read_service import READ_JOB, TurnEndReadService
from app.services.usage_halts import UsageHalts
from app.services.write_back_service import WRITE_BACK_REFUSED, WriteBackService
from app.utils import after_commit as after_commit_module
from app.utils.after_commit import clear_after_commit_callbacks
from app.utils.lifecycle_coordinator import LifecycleCoordinator
from tests.support.chats import ChatWriter, open_chat
from tests.support.debriefs import give_debrief, pass_after
from tests.support.environments import (
    ELSEWHERE,
    claim_stop,
    idle_pool_environment,
    names_the_store,
    store_elsewhere,
    store_environment,
)
from tests.support.estimates import ESTIMATES
from tests.support.fake_controller import (
    FAKE_CONTROLLER_TOKEN,
    ServedFakeController,
    client_of,
    raw_turn,
)
from tests.support.fake_sidecar import STORE_ENVIRONMENT_ID
from tests.support.grants import grants_file, put_grants, store_grants
from tests.support.locks import in_thread, lock_waits
from tests.support.statements import row_locks, sent
from tests.support.store_updates import hold, lift
from tests.support.supervisor import (
    WAIT_SECONDS,
    LogWaiter,
    RoundsHandle,
    Supervise,
    listening,
    loops_asked,
    wait_until,
)
from tests.support.uses import PROBE_KIND
from tests.support.working_on import AT, Camp

pytestmark = pytest.mark.usefixtures("store")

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
LOOP_LOGGER = "app.services.session_start_loop"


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


@pytest.fixture(autouse=True)
def _no_callbacks() -> Iterator[None]:
    clear_after_commit_callbacks()
    yield
    clear_after_commit_callbacks()


@pytest.fixture
def project(session: DbSession, person: User) -> Project:
    """An open project, `camp`, created by ``person``: the environments its
    work creates are named after its slug."""
    opened = Project(
        created_by_user_id=person.id, state_code=ProjectState.OPEN, slug=SLUG
    )
    session.add(opened)
    session.flush()
    return opened


@pytest.fixture
def fake(container: ServiceContainer) -> Iterator[_Recording]:
    """The fake controller, `container`'s client on it, with no environment:
    each fresh start creates its own."""
    served = _Recording(keepalive_seconds=0.2)
    client_of(container, served)
    try:
        yield served
    finally:
        served.close()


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
    through."""
    supervisor, coordinator = supervise(container)
    environments = EnvironmentService(
        container=container,
        stop_after_seconds=stop_after.total_seconds(),
    )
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
        supervisor=supervisor,
        session_streams=container.session_stream_service(),
        environment_service=environments,
        environment_pool=pool,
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


@pytest.fixture
def starts(
    container: ServiceContainer, fake: _Recording, supervise: Supervise
) -> SessionStartService:
    """The session starts on the test's session; no loop of theirs ever runs."""
    return _services(container, supervise)[0]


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


def _row(db: DbSession, env_id: str) -> Environment:
    return db.get_one(Environment, env_id, populate_existing=True)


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


class TestStartWork:
    def test_its_work_keeps_the_brief_and_its_first_turn_sends_the_message(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        """DB 652: the brain's text on the Work, the brief with the server's
        trailer as the Turn's."""
        message = f"{BRIEF}\n\nFrom Pilot:\n- Auto pilot is off."

        work = starts.start_work(
            session,
            project.id,
            REPO,
            title="Renaming the badge",
            brief=BRIEF,
            message=message,
            cwd=CWD,
        )
        clear_after_commit_callbacks()

        assert session.get_one(Work, work.id).brief == BRIEF
        (turn,) = _turns(session, work.id)
        assert (turn.message, turn.cause_code) == (message, TurnCause.BRIEF)

    def test_it_places_the_work_item_by_repository_and_writes_its_start_with_no_environment(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        work = _start_work(starts, session, project)

        item = session.get_one(Item, work.id)
        run = _read(session, work.id)
        assert (item.kind_code, item.title, item.seq) == (
            "work",
            "Renaming the badge",
            1,
        )
        assert item.created_by_session_id == run.id
        assert item.done_at is None
        assert (work.session_kind_code, work.repo, work.autopilot) == (
            "work",
            REPO,
            project.autopilot,
        )
        assert run.state_code == SessionState.STARTING
        assert (run.project_id, run.environment_id, run.kind_code, run.cwd) == (
            project.id,
            None,
            "work",
            CWD,
        )
        assert run.controller_session is None and run.started_at is None
        assert len(run.token_hash) == 64
        int(run.token_hash, 16)
        (brief,) = _turns(session, run.id)
        assert (brief.seq, brief.message, brief.author_user_id) == (1, BRIEF, None)
        assert brief.cause_code is TurnCause.BRIEF
        assert brief.ended_at is None
        assert (run.turns, run.turn_started_at, run.turn_ended_at) == (
            1,
            brief.started_at,
            None,
        )
        # Its phase is the create's, once the environment has a name.
        assert _server(session, run.id) == []
        assert run.current_line is None
        assert fake.calls == []

    def test_its_agent_model_and_effort_are_taken_as_placed(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        work = starts.start_work(
            session,
            project.id,
            REPO,
            title="Renaming the badge",
            brief=BRIEF,
            message=BRIEF,
            cwd=CWD,
            agent="reviewer",
            model="sonnet",
            reasoning_effort="high",
        )
        clear_after_commit_callbacks()

        run = _read(session, work.id)
        assert (run.agent, run.model, run.reasoning_effort) == (
            "reviewer",
            "sonnet",
            "high",
        )

    def test_its_repository_and_working_directory_are_taken_as_placed(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        # The brain's placement (F61.1): a sibling the repository's manifest
        # checks out.
        work = starts.start_work(
            session,
            project.id,
            "example/Ansible",
            title="Renaming the badge",
            brief=BRIEF,
            message=BRIEF,
            cwd="/work/DockerImages",
        )
        clear_after_commit_callbacks()

        assert work.repo == "example/Ansible"
        assert _read(session, work.id).cwd == "/work/DockerImages"

    def test_each_session_gets_a_token_of_its_own(
        self, starts: SessionStartService, session: DbSession, project: Project
    ) -> None:
        first = _start(starts, session, project)
        second = _start(starts, session, project)

        assert first.token_hash != second.token_hash

    def test_it_works_on_the_plans_task(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        session.add(
            PlanTask(
                project_id=project.id,
                task_id="badge",
                position=1,
                title="The badge",
                status_code=TaskStatus.PENDING,
            )
        )
        session.flush()

        work = _start_work(starts, session, project, "badge")

        assert session.get_one(Item, work.id).plan_task_id == "badge"

    def test_a_task_not_in_the_plan_is_not_found(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        with pytest.raises(RecordNotFoundException, match="Plan task"):
            _start_work(starts, session, project, "badge")

        assert session.scalars(select(Item)).all() == []

    def test_an_unknown_project_is_not_found(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
    ) -> None:
        with pytest.raises(RecordNotFoundException, match="Project"):
            starts.start_work(
                session,
                uuid.uuid4(),
                REPO,
                title="Renaming",
                brief=BRIEF,
                message=BRIEF,
                cwd=CWD,
            )

        assert session.scalars(select(models.Session)).all() == []
        assert fake.calls == []

    def test_no_controller_refuses_it(
        self,
        container: ServiceContainer,
        fake: _Recording,
        supervise: Supervise,
        session: DbSession,
        project: Project,
    ) -> None:
        starts = _services(container, supervise, controller_configured=False)[0]

        with pytest.raises(InvalidOperationException, match="no controller"):
            _start_work(starts, session, project)

        assert session.scalars(select(Item)).all() == []
        assert fake.calls == []

    def test_a_failed_start_leaves_the_item_open_waiting_on_you(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        engine_events: list[EngineEvent],
    ) -> None:
        fake.capped()
        work = _start_work(starts, session, project)

        starts.run(work.id, LoopHandle(f"start:{work.id}"))

        _assert_failed(session, work.id)
        assert session.get_one(Item, work.id, populate_existing=True).done_at is None
        # The badge counts it: the project's screens are read again (R20).
        assert _moves(engine_events) == [
            WorkMoved(project.id, work.id),
            ProjectChanged(project.id),
        ]

    def test_each_phase_moves_the_item_and_the_brief_its_state(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        engine_events: list[EngineEvent],
    ) -> None:
        work = _start_work(starts, session, project)

        starts.run(work.id, LoopHandle(f"start:{work.id}"))

        moved = WorkMoved(project.id, work.id)
        # "Preparing camp…", "Creating the session…", the session's start,
        # then the brief's send, which makes it `running`.
        assert _read(session, work.id).state_code == SessionState.RUNNING
        assert _moves(engine_events) == [
            moved,
            moved,
            moved,
            moved,
            ProjectChanged(project.id),
        ]


class TestRun:
    def test_it_creates_an_environment_of_pilots_own_creates_the_session_and_sends_the_brief(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        run = _start(starts, session, project)
        written = _turns(session, run.id)[0].started_at

        _run(starts, run)

        (env_id,) = fake.created
        assert _env(session, run.id) == env_id
        assert fake.environment_bodies == [
            {"repo": REPO, "managed": True, "name": SLUG}
        ]
        created = fake.environment(env_id)
        assert (created.status, created.name, created.repo, created.managed_by) == (
            "running",
            SLUG,
            REPO,
            CLIENT_NAME,
        )
        assert [each["envId"] for each in fake.managed()] == [env_id]
        row = _row(session, env_id)
        assert (row.name, row.repo, row.exempt) == (SLUG, REPO, False)
        assert row.server_created_at is not None
        # The create's `202` took the claim, and the settled pod is its own.
        assert row.server_started_at == row.server_created_at
        assert row.started_pod_at == created.pod_started_at is not None
        assert row.stop_due_at is None
        # A create ends in a running pod: no start follows it, and its tree is
        # new: no reset either.
        assert f"POST /environments/{env_id}/start" not in fake.calls
        assert f"POST /environments/{env_id}/reset" not in fake.calls
        assert created.resets == 0
        (headless,) = fake.sessions(env_id)
        assert headless.status == "busy"
        run = _read(session, run.id)
        assert run.state_code == SessionState.RUNNING
        assert run.controller_session == headless.name
        assert run.started_at is not None
        assert _server(session, run.id) == [(None, PREPARING), (None, CREATING)]
        creating = _records(session, run.id)[-1].record
        # The send keeps the start's line until the stream's first line.
        assert run.current_line == {
            "state": "starting",
            "since": creating.at.isoformat(),
            "text": "Creating the session…",
        }
        (brief,) = _turns(session, run.id)
        assert brief.started_at > written and brief.ended_at is None
        assert run.turn_started_at == brief.started_at
        assert _sends(fake, env_id, headless.name) == 1

    def test_the_line_says_preparing_the_environment_while_it_comes_up(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        run = _brought_up(starts, session, project)

        preparing = _records(session, run.id)[-1].record
        assert preparing.payload == PREPARING
        assert run.current_line == {
            "state": "starting",
            "since": preparing.at.isoformat(),
            "text": "Preparing camp…",
        }
        status = work_status(
            session,
            [run.id],
            unreachable=False,
            halts=starts._halts,
            slots=starts._slots,
            estimates=ESTIMATES,
            uses=starts._uses(),
        )[run.id]
        assert status.environment is not None
        assert (status.environment.id, status.environment.name) == (
            run.environment_id,
            SLUG,
        )

    def test_a_name_the_fleet_holds_is_suffixed(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        # An operator's environment named after the slug, and another
        # project environment's `-2` (casefold, as KubeCoder compares).
        fake.add_environment("operators-env", name="Camp")
        fake.add_environment("second-env", name="camp-2")
        run = _start(starts, session, project)

        _run(starts, run)

        assert [body.get("name") for body in fake.environment_bodies] == [
            "camp",
            "camp-2",
            "camp-3",
        ]
        env_id = _env(session, run.id)
        assert _row(session, env_id).name == "camp-3"
        assert _server(session, run.id)[0] == (
            None,
            {"type": STARTING, "text": "Preparing camp-3…"},
        )
        # The environments it did not create are left as they are (F143.1).
        assert fake.environment("operators-env").name == "Camp"
        assert not [call for call in fake.calls if "operators-env" in call]

    def test_a_draft_projects_environment_is_unnamed(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        person: User,
    ) -> None:
        draft = Project(created_by_user_id=person.id)
        session.add(draft)
        session.flush()
        run = _start(starts, session, draft)

        _run(starts, run)

        assert fake.environment_bodies == [{"repo": REPO, "managed": True}]
        env_id = _env(session, run.id)
        # An unset name reads as the env id, as the fleet consumer stores it.
        assert _row(session, env_id).name == env_id
        assert _server(session, run.id)[0] == (
            None,
            {"type": STARTING, "text": f"Preparing {env_id}…"},
        )

    def test_the_create_carries_the_sessions_options(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        run = _start(starts, session, project)
        run.agent, run.model, run.reasoning_effort = "worker", "opus", "high"
        run.conversation_id = "conv-1"
        session.flush()

        _run(starts, run)

        assert fake.create_bodies == [
            {
                "cwd": CWD,
                "resume": "conv-1",
                "agent": "worker",
                "model": "opus",
                "reasoningEffort": "high",
            }
        ]

    def test_a_fresh_session_resumes_nothing(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        _run(starts, _start(starts, session, project))

        assert fake.create_bodies == [{"cwd": CWD}]

    def test_a_session_already_created_has_its_brief_sent_alone(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        # A run cut after the create: its rows say the session exists.
        run = _brought_up(starts, session, project)
        env_id = _env(session, run.id)
        name = (
            container.controller_client()
            .create_headless_session(env_id, HeadlessCreateRequest())
            .name
        )
        run.controller_session = name
        session.flush()
        before = len(fake.calls)

        _run(starts, run)

        assert fake.calls[before:] == [
            f"GET /environments/{env_id}/sessions/{name}",
            f"POST /environments/{env_id}/sessions/headless/{name}/messages",
        ]
        assert _read(session, run.id).state_code == SessionState.RUNNING
        assert _server(session, run.id) == [(None, PREPARING)]

    @pytest.mark.parametrize(
        "state", [SessionState.RUNNING, SessionState.FAILED, SessionState.ENDED]
    )
    def test_a_session_no_longer_starting_is_left_alone(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        state: SessionState,
    ) -> None:
        run = _start(starts, session, project)
        run.state_code = state
        session.flush()

        _run(starts, run)

        assert fake.calls == []
        assert _read(session, run.id).state_code == state

    def test_a_stop_between_the_phases_leaves_the_start_where_it_was(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        run = _brought_up(starts, session, project)

        env_id = _env(session, run.id)
        assert fake.environment(env_id).status == "running"
        assert fake.sessions(env_id) == []
        assert run.state_code == SessionState.STARTING
        assert _server(session, run.id) == [(None, PREPARING)]

        _run(starts, run)

        # It goes on in its environment: no second create.
        assert fake.calls.count(CREATE_ENVIRONMENT) == 1
        assert _read(session, run.id).state_code == SessionState.RUNNING
        assert _server(session, run.id) == [(None, PREPARING), (None, CREATING)]

    def test_a_start_whose_environments_bring_up_is_still_to_settle_awaits_it(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        # A start cut after its create's row committed, before its settle was
        # read: the claim's pod is unknown.
        run = _brought_up(starts, session, project)
        env_id = _env(session, run.id)
        row = _row(session, env_id)
        claimed = row.server_started_at
        row.started_pod_at = None
        session.flush()
        before = len(fake.calls)

        _run(starts, run)

        # Its settle awaited, never a second bring-up scheduled.
        assert fake.calls[before].startswith(f"GET /environments/{env_id}?wait=settled")
        assert f"POST /environments/{env_id}/start" not in fake.calls
        assert fake.calls.count(CREATE_ENVIRONMENT) == 1
        row = _row(session, env_id)
        assert row.server_started_at == claimed
        assert row.started_pod_at == fake.environment(env_id).pod_started_at
        assert _read(session, run.id).state_code == SessionState.RUNNING

    def test_a_stop_while_its_environment_is_created_leaves_that_one_stopped_and_free(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        work = _start_work(starts, session, project)
        client = container.controller_client()
        create = client.create_environment

        def stopped_meanwhile(*args: Any) -> Any:
            created = create(*args)
            starts.stop(session, work.id, person)
            session.flush()
            return created

        monkeypatch.setattr(client, "create_environment", stopped_meanwhile)

        _run(starts, _read(session, work.id))
        clear_after_commit_callbacks()

        run = _read(session, work.id)
        assert (run.state_code, run.environment_id) == (SessionState.STOPPED, None)
        (env_id,) = fake.created
        # Pilot's own, free, and holding no node slot.
        assert fake.environment(env_id).status == "stopped"
        row = _row(session, env_id)
        assert (row.repo, row.server_created_at is not None) == (REPO, True)
        assert (row.server_started_at, row.started_pod_at, row.stop_due_at) == (
            None,
            None,
            None,
        )
        assert fake.sessions(env_id) == []
        # Nothing of its start: the stop's record alone.
        assert _server(session, run.id) == [(1, {"type": STOPPED_UNSENT})]


FREE = "example-example-free"


def _free(
    db: DbSession,
    fake: ServedFakeController,
    env_id: str = FREE,
    *,
    name: str | None = None,
    freed_at: datetime | None = None,
    state: EnvironmentStatus = "stopped",
) -> Environment:
    """An environment of Pilot's own made from the repository, free and
    `state`, running under Pilot's claim on its pod, its row as the fleet
    reports it, its delete deadline set from `freed_at`."""
    fake.add_environment(env_id, name=name, repo=REPO, status=state)
    now = datetime.now(UTC)
    row = Environment(
        id=env_id,
        name=name or env_id,
        exempt=False,
        last_state=state,
        use_code=EnvironmentUse.POOL,
        server_created_at=now - timedelta(days=2),
        repo=REPO,
        delete_due_at=(freed_at or now - timedelta(hours=1)) + DELETE_AFTER,
    )
    if state == "running":
        row.server_started_at = now - timedelta(hours=1)
        row.started_pod_at = fake.environment(env_id).pod_started_at
    db.add(row)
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


class TestPilotServerHanded:
    """Every headless create the start makes hands its session Pilot's MCP
    server, with a token minted for that create (TD §4.5; F84; V02)."""

    @pytest.fixture
    def starts(
        self, container: ServiceContainer, fake: _Recording, supervise: Supervise
    ) -> SessionStartService:
        return _services(container, supervise, mcp_url=MCP_URL)[0]

    def test_the_create_carries_the_token_and_the_server_and_the_session_takes_its_hash(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        run = _start(starts, session, project)
        placed = run.token_hash

        _run(starts, run)

        (body,) = fake.create_bodies
        token = _token(body)
        assert body["env"] == [f"PILOT_TOKEN={token}", f"PILOT_MCP_URL={MCP_URL}"]
        (entry,) = body["mcpConfig"]
        assert json.loads(entry) == {
            "mcpServers": {
                "pilot": {
                    "type": "http",
                    "url": MCP_URL,
                    "headers": {"Authorization": "Bearer ${PILOT_TOKEN}"},
                }
            }
        }
        assert "strictMcpConfig" not in body
        assert body["cwd"] == CWD
        run = _read(session, run.id)
        assert run.state_code == SessionState.RUNNING
        assert run.token_hash == token_hash(token)
        assert run.token_hash != placed
        assert run.environment_id is not None and run.controller_session is not None
        created = fake.session(run.environment_id, run.controller_session)
        assert created.create_body == body
        # A check acting as the session is handed what it was (V22).
        assert fake.session_env(run.environment_id, run.controller_session) == {
            "PILOT_TOKEN": token,
            "PILOT_MCP_URL": MCP_URL,
        }

    @pytest.mark.parametrize("kind", ["chat", "job"])
    def test_a_brain_sessions_create_hands_pilot_store(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        kind: str,
    ) -> None:
        fake.add_environment("store-env", name="Store", status="running")
        # A brain session's create is boxed: its cwd and its folder on disk.
        fake.put_file("store-env", "/work/PilotProjects/CLAUDE.md", b"# Pilot\n")
        fake.put_file("store-env", f"/work/Projects/{SLUG}/plan.json", b"{}")
        session.add(Environment(id="store-env", name="Store", exempt=True))
        now = datetime.now(UTC)
        run = models.Session(
            project_id=project.id,
            environment_id="store-env",
            kind_code=kind,
            cwd="/work/PilotProjects",
            token_hash="1" * 64,
            state_code=SessionState.STARTING,
            turns=1,
            turn_started_at=now,
        )
        session.add(run)
        session.flush()
        session.add(
            Turn(
                session_id=run.id,
                seq=1,
                message=BRIEF,
                started_at=now,
                cause_code=TurnCause.BRIEF,
            )
        )
        session.flush()
        if kind == "job":
            container.record_service().place_work(
                project, run, "Placing the next steps", trigger=WorkTrigger.ITEM_DONE
            )

        _run(starts, run)

        (body,) = fake.create_bodies
        (entry,) = body["mcpConfig"]
        assert json.loads(entry)["mcpServers"]["pilot"]["url"] == f"{MCP_URL}/store"

    def test_the_tokens_plaintext_is_in_no_row_record_or_log_line(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        run = _start(starts, session, project)

        with caplog.at_level(logging.DEBUG):
            _run(starts, run)

        token = _token(fake.create_bodies[0])
        assert token not in caplog.text
        for stored in _records(session, run.id):
            assert token not in json.dumps(stored.record.payload)
        row = _read(session, run.id)
        for column in inspect(models.Session).column_attrs:
            assert token not in str(getattr(row, column.key))

    def test_each_start_gets_a_token_of_its_own(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        first = _start(starts, session, project)
        second = _start(starts, session, project)

        _run(starts, first)
        _run(starts, second)

        tokens = {_token(body) for body in fake.create_bodies}
        assert len(tokens) == 2
        assert {
            _read(session, first.id).token_hash,
            _read(session, second.id).token_hash,
        } == {token_hash(token) for token in tokens}

    def test_a_session_already_created_keeps_the_token_its_create_carried(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        # A run cut after the create and its record.
        run = _brought_up(starts, session, project)
        env_id = _env(session, run.id)
        name = (
            container.controller_client()
            .create_headless_session(env_id, HeadlessCreateRequest())
            .name
        )
        run.controller_session = name
        session.flush()
        carried = run.token_hash

        _run(starts, run)

        assert fake.create_bodies == [{}]
        assert _read(session, run.id).token_hash == carried

    def test_a_resume_to_a_controller_session_that_stands_keeps_its_token(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        stopped = _stopped_item(starts, fake, session, project, person)
        carried = stopped.token_hash
        creates = len(fake.create_bodies)

        run = starts.resume(session, stopped.id)
        clear_after_commit_callbacks()
        _run(starts, run)

        run = _read(session, run.id)
        assert run.state_code == SessionState.RUNNING
        assert len(fake.create_bodies) == creates
        assert run.token_hash == carried == token_hash(_token(fake.create_bodies[0]))

    def test_a_resume_whose_controller_session_is_gone_gets_a_token_of_its_own(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        stopped = _stopped_item(starts, fake, session, project, person)
        env_id = _env(session, stopped.id)
        first = _token(fake.create_bodies[0])
        fake.restart(env_id)
        fake.set_status(env_id, "running")

        run = starts.resume(session, stopped.id)
        clear_after_commit_callbacks()
        _run(starts, run)

        run = _read(session, run.id)
        assert run.state_code == SessionState.RUNNING
        body = fake.create_bodies[-1]
        assert body["resume"] == "conv-1"
        assert _token(body) != first
        assert run.token_hash == token_hash(_token(body))

    def test_a_fresh_resume_gets_a_token_of_its_own(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        failed = _failed_before_its_first_line(starts, fake, session, project)
        first = _token(fake.create_bodies[0])

        run = starts.resume(session, failed.id)
        clear_after_commit_callbacks()
        _run(starts, run)

        run = _read(session, run.id)
        assert run.state_code == SessionState.RUNNING
        token = _token(fake.create_bodies[-1])
        assert token != first
        assert run.token_hash == token_hash(token)

    def test_with_no_server_configured_the_create_carries_neither(
        self,
        container: ServiceContainer,
        fake: _Recording,
        supervise: Supervise,
        session: DbSession,
        project: Project,
    ) -> None:
        unhanded = _services(container, supervise)[0]
        run = _start(unhanded, session, project)

        _run(unhanded, run)

        assert fake.create_bodies == [{"cwd": CWD}]
        assert _read(session, run.id).state_code == SessionState.RUNNING


class TestRunTakes:
    """A free environment of Pilot's own taken before one is created, and
    renamed after the taking Project (§13.5; DB 240; refinement D1; V01, V10,
    V17, V18)."""

    def test_a_free_environment_of_its_repository_is_taken_renamed_and_reset(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        _free(session, fake)
        run = _start(starts, session, project)

        _run(starts, run)

        assert fake.created == []
        assert CREATE_ENVIRONMENT not in fake.calls
        assert _env(session, run.id) == FREE
        assert fake.environment(FREE).name == SLUG
        row = _row(session, FREE)
        assert (row.name, row.delete_due_at) == (SLUG, None)
        # Renamed, then reset, stopped as it is: a reset ends in a running pod,
        # and no start follows it; its `202` took the claim.
        assert _calls_on(fake, FREE)[:4] == [
            f"POST /environments/{FREE}/rename",
            f"POST /environments/{FREE}/stop",
            f"POST /environments/{FREE}/reset",
            f"GET /environments/{FREE}?wait=settled&waitMs=3600000",
        ]
        assert f"POST /environments/{FREE}/start" not in fake.calls
        assert fake.environment(FREE).resets == 1
        assert row.server_started_at is not None
        assert row.started_pod_at == fake.environment(FREE).pod_started_at is not None
        run = _read(session, run.id)
        assert run.state_code == SessionState.RUNNING
        assert _server(session, run.id) == [(None, PREPARING), (None, CREATING)]
        (headless,) = fake.sessions(FREE)
        assert _sends(fake, FREE, headless.name) == 1

    def test_the_most_recently_freed_is_taken(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        now = datetime.now(UTC)
        _free(session, fake, "example-example-older", freed_at=now - timedelta(days=3))
        _free(session, fake, FREE, freed_at=now - timedelta(minutes=5))
        run = _start(starts, session, project)

        _run(starts, run)

        assert _env(session, run.id) == FREE
        assert _calls_on(fake, "example-example-older") == []

    def test_a_name_the_fleet_holds_is_suffixed(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        # An operator's environment holds the slug.
        fake.add_environment("operators-env", name=SLUG)
        _free(session, fake)
        run = _start(starts, session, project)

        _run(starts, run)

        assert fake.environment(FREE).name == "camp-2"
        assert _row(session, FREE).name == "camp-2"
        assert _server(session, run.id)[0] == (
            None,
            {"type": STARTING, "text": "Preparing camp-2…"},
        )

    def test_a_drafts_take_clears_the_name(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        person: User,
    ) -> None:
        # Freed since the delete timer's last tick: it still has a name.
        _free(session, fake, name="dune")
        draft = Project(created_by_user_id=person.id)
        session.add(draft)
        session.flush()
        run = _start(starts, session, draft)

        _run(starts, run)

        assert _env(session, run.id) == FREE
        assert fake.environment(FREE).name is None
        assert _row(session, FREE).name == FREE

    def test_a_stopped_work_items_environment_is_never_taken(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        # It may resume there (refinement D1): the next start creates another.
        first = _start(starts, session, project)
        _run(starts, first)
        bound = _env(session, first.id)
        starts.stop(session, first.id, person)
        clear_after_commit_callbacks()
        fake.set_status(bound, "stopped")
        _row(session, bound).last_state = "stopped"
        session.flush()
        calls = len(_calls_on(fake, bound))

        second = _start(starts, session, project)
        _run(starts, second)

        assert len(fake.created) == 2
        assert _env(session, second.id) == fake.created[1] != bound
        assert len(_calls_on(fake, bound)) == calls
        assert _read(session, first.id).environment_id == bound

    def test_an_environment_pilot_did_not_create_is_never_taken_renamed_or_reset(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        # An operator's of the repository, the store, and one a work item placed
        # by id before slice 020 ran in, its turn ended.
        others = ("env-operators", "env-store", "env-placed-by-id")
        for env_id in others:
            fake.add_environment(env_id, name=env_id.upper(), repo=REPO)
            session.add(
                Environment(
                    id=env_id,
                    name=env_id.upper(),
                    exempt=env_id == "env-store",
                    last_state="stopped",
                )
            )
        session.flush()
        session.add(
            models.Session(
                project_id=project.id,
                environment_id="env-placed-by-id",
                kind_code="work",
                cwd=CWD,
                token_hash=uuid.uuid4().hex,
                state_code=SessionState.IDLE,
            )
        )
        session.flush()
        run = _start(starts, session, project)

        _run(starts, run)

        (created,) = fake.created
        assert _env(session, run.id) == created
        for env_id in others:
            assert _calls_on(fake, env_id) == []
            assert fake.environment(env_id).name == env_id.upper()

    def test_a_stop_while_it_is_renamed_leaves_it_bound_to_the_item_under_the_timer(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        _free(session, fake)
        work = _start_work(starts, session, project)
        client = container.controller_client()
        rename = client.rename_environment

        def stopped_meanwhile(*args: Any) -> Any:
            renamed = rename(*args)
            starts.stop(session, work.id, person)
            session.flush()
            return renamed

        monkeypatch.setattr(client, "rename_environment", stopped_meanwhile)

        _run(starts, _read(session, work.id))
        clear_after_commit_callbacks()

        run = _read(session, work.id)
        assert (run.state_code, run.environment_id) == (SessionState.STOPPED, FREE)
        # Nothing of its start: the stop's record alone.
        assert _server(session, run.id) == [(1, {"type": STOPPED_UNSENT})]
        assert fake.sessions(FREE) == []
        # Nothing of it is reset, and the Stop claimed it, its reset still to
        # make: nothing runs there, so the timer stops it.
        assert fake.environment(FREE).resets == 0
        row = _row(session, FREE)
        assert row.server_started_at is not None and row.stop_due_at is not None
        assert row.started_pod_at is None
        assert row.delete_due_at is None

    def test_a_rename_the_controller_does_not_answer_holds_the_start_until_it_does(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        controller_outage: ControllerOutage,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        _free(session, fake)
        run = _start(starts, session, project)
        client = container.controller_client()
        rename = client.rename_environment

        def unanswered(*args: Any) -> Any:
            fake.outage()
            return rename(*args)

        monkeypatch.setattr(client, "rename_environment", unanswered)

        _run(starts, run)

        run = _read(session, run.id)
        assert (run.state_code, run.environment_id) == (SessionState.HELD, FREE)
        assert _server(session, run.id) == []
        row = _row(session, FREE)
        # Taken: its claim and its deadline cleared, its name not yet the slug.
        assert (row.server_started_at, row.delete_due_at, row.name) == (
            None,
            None,
            FREE,
        )
        assert controller_outage.holds

        monkeypatch.undo()
        fake.outage(on=False)
        controller_outage.probe_answered()
        _release(starts)
        _run(starts, run)

        run = _read(session, run.id)
        assert run.state_code == SessionState.RUNNING
        assert fake.environment(FREE).name == SLUG
        assert fake.created == []
        # Its phase is the rename's, in the name the take gave it.
        assert _server(session, run.id) == [(None, PREPARING), (None, CREATING)]

    def test_a_rename_the_controller_refuses_fails_the_start(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        # Its row a report behind: it is deleting.
        _free(session, fake)
        fake.set_status(FREE, "deleting")
        run = _start(starts, session, project)

        _run(starts, run)

        run = _assert_failed(session, run.id)
        assert run.error is not None and "409 conflict" in run.error
        assert run.environment_id == FREE

    def test_a_free_environment_is_taken_by_the_next_start_named_after_its_project(
        self,
        container: ServiceContainer,
        fake: _Recording,
        supervise: Supervise,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        starts, _, pool, _ = _services(container, supervise)
        first = _start(starts, session, project)
        _run(starts, first)
        env_id = _env(session, first.id)
        # Its turn ended: done, the environment free.
        _read(session, first.id).state_code = SessionState.IDLE
        session.flush()

        pool.run_delete_timer(session)

        assert fake.environment(env_id).name is None
        row = _row(session, env_id)
        assert row.name == env_id and row.delete_due_at is not None
        chip = work_status(
            session,
            [first.id],
            unreachable=False,
            halts=starts._halts,
            slots=starts._slots,
            estimates=ESTIMATES,
            uses=container.session_uses(),
        )[first.id]
        assert chip.environment is not None and chip.environment.name == env_id

        # The shutdown timer stopped it, as the fleet reports.
        fake.set_status(env_id, "stopped")
        row.last_state = "stopped"
        session.flush()
        second = _start(starts, session, _project_named(session, person, "dune"))
        _run(starts, second)

        assert fake.created == [env_id]
        assert [each["envId"] for each in fake.managed()] == [env_id]
        assert _env(session, second.id) == env_id
        # The second fresh start runs in it reset; the first, which created it,
        # did not reset it.
        assert fake.environment(env_id).resets == 1
        assert fake.environment(env_id).name == "dune"
        row = _row(session, env_id)
        assert (row.name, row.delete_due_at) == ("dune", None)
        # The env chip shows the row as it stands.
        chip = work_status(
            session,
            [first.id],
            unreachable=False,
            halts=starts._halts,
            slots=starts._slots,
            estimates=ESTIMATES,
            uses=container.session_uses(),
        )[first.id]
        assert chip.environment is not None and chip.environment.name == "dune"


WAIT = "?wait=settled&waitMs=3600000"


def _verbs(fake: ServedFakeController, env_id: str) -> list[str]:
    """The environment's renames, stops, resets and starts, in order."""
    return [
        call.rsplit("/", 1)[1]
        for call in _calls_on(fake, env_id)
        if call.endswith(("/rename", "/stop", "/reset", "/start"))
    ]


class TestRunResets:
    """A start on a new conversation in an environment it took runs in it
    reset: stopped first unless it is, its settled `stopped` awaited, then
    reset, whose `202` takes the claim and which no start follows (§13.5;
    review B3; V02, V05, V19, V20)."""

    @pytest.mark.parametrize("state", ["running", "stopping"])
    def test_one_not_stopped_is_stopped_and_its_stop_awaited_before_its_reset(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        state: EnvironmentStatus,
    ) -> None:
        old_pod = _free(session, fake, state=state).started_pod_at
        run = _start(starts, session, project)

        _run(starts, run)

        assert _calls_on(fake, FREE)[:5] == [
            f"POST /environments/{FREE}/rename",
            f"POST /environments/{FREE}/stop",
            f"GET /environments/{FREE}{WAIT}",
            f"POST /environments/{FREE}/reset",
            f"GET /environments/{FREE}{WAIT}",
        ]
        assert fake.environment(FREE).resets == 1
        assert _read(session, run.id).state_code == SessionState.RUNNING
        # The claim is the reset's, on the pod it brought up.
        row = _row(session, FREE)
        assert row.server_started_at is not None
        assert row.started_pod_at == fake.environment(FREE).pod_started_at
        assert row.started_pod_at not in (None, old_pod)

    def test_a_reset_the_controller_refuses_fails_the_start_unretried(
        self,
        container: ServiceContainer,
        fake: _Recording,
        supervise: Supervise,
        session: DbSession,
        project: Project,
        controller_outage: ControllerOutage,
    ) -> None:
        # No time to stand idle: the next tick is due.
        starts, environments, _, _ = _services(
            container, supervise, stop_after=timedelta(0)
        )
        _free(session, fake)
        fake.capped(FREE)
        run = _start(starts, session, project)

        _run(starts, run)

        run = _assert_failed(session, run.id)
        assert run.error is not None
        assert "refused its reset" in run.error and "environment limit" in run.error
        assert _server(session, run.id) == [
            (None, PREPARING),
            (None, {"type": START_FAILED, "reason": run.error}),
        ]
        assert _verbs(fake, FREE) == ["rename", "stop", "reset"]
        assert fake.environment(FREE).resets == 0
        assert not controller_outage.holds
        # Bound to its item, which shows Resume (D1), and under the timer.
        assert run.environment_id == FREE
        claim_stop(container, environments, supervise).run(session)
        assert _verbs(fake, FREE)[-1] == "stop"
        assert fake.environment(FREE).status == "stopped"

    def test_an_environment_that_settles_error_after_its_reset_fails_the_start(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        _free(session, fake)
        fake.settle_starts(FREE, "error")
        run = _start(starts, session, project)

        _run(starts, run)

        run = _assert_failed(session, run.id)
        assert run.error is not None and "it settled error" in run.error
        assert fake.environment(FREE).resets == 1
        assert fake.create_bodies == []
        # Its Resume is a fresh start: it is stopped, out of `error`, and reset
        # again (review B1).
        fake.settle_starts(FREE, "running")
        starts.resume(session, run.id)
        clear_after_commit_callbacks()
        _run(starts, run)

        assert _read(session, run.id).state_code == SessionState.RUNNING
        assert _verbs(fake, FREE)[-3:] == ["rename", "stop", "reset"]
        assert fake.environment(FREE).resets == 2

    def test_a_reset_whose_202_was_lost_is_made_again(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        controller_outage: ControllerOutage,
    ) -> None:
        _free(session, fake)
        fake.lose_reset = True
        run = _start(starts, session, project)

        _run(starts, run)

        run = _read(session, run.id)
        assert (run.state_code, run.environment_id) == (SessionState.HELD, FREE)
        assert controller_outage.holds
        # Made at the controller, but its rows say no claim: still to make.
        assert fake.environment(FREE).resets == 1
        row = _row(session, FREE)
        assert (row.server_started_at, row.started_pod_at) == (None, None)

        controller_outage.probe_answered()
        _release(starts)
        _run(starts, run)

        assert _read(session, run.id).state_code == SessionState.RUNNING
        # The pod the lost reset brought up is stopped, and the tree made anew
        # a second time: no work runs in an unreset tree.
        assert _verbs(fake, FREE) == [
            "rename",
            "stop",
            "reset",
            "rename",
            "stop",
            "reset",
        ]
        assert fake.environment(FREE).resets == 2
        assert _server(session, run.id) == [
            (None, PREPARING),
            (None, PREPARING),
            (None, CREATING),
        ]
        row = _row(session, FREE)
        assert row.started_pod_at == fake.environment(FREE).pod_started_at

    def test_a_start_cut_after_its_reset_awaits_its_settle_alone(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        controller_outage: ControllerOutage,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        _free(session, fake)
        run = _start(starts, session, project)
        client = container.controller_client()
        reset = client.reset_environment

        def then_down(env_id: str) -> Any:
            reset_answer = reset(env_id)
            fake.outage()
            return reset_answer

        monkeypatch.setattr(client, "reset_environment", then_down)

        _run(starts, run)

        assert _read(session, run.id).state_code == SessionState.HELD
        # Its claim says the reset was made, its settle still to await.
        row = _row(session, FREE)
        claimed = row.server_started_at
        assert claimed is not None and row.started_pod_at is None

        monkeypatch.undo()
        fake.outage(on=False)
        controller_outage.probe_answered()
        _release(starts)
        _run(starts, run)

        assert _read(session, run.id).state_code == SessionState.RUNNING
        assert _verbs(fake, FREE) == ["rename", "stop", "reset"]
        assert fake.environment(FREE).resets == 1
        row = _row(session, FREE)
        assert row.server_started_at == claimed
        assert row.started_pod_at == fake.environment(FREE).pod_started_at
        assert _server(session, run.id) == [
            (None, PREPARING),
            (None, PREPARING),
            (None, CREATING),
        ]

    def test_a_start_held_before_its_reset_and_stopped_leaves_it_under_the_timer(
        self,
        container: ServiceContainer,
        fake: _Recording,
        supervise: Supervise,
        session: DbSession,
        project: Project,
        person: User,
        controller_outage: ControllerOutage,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        # Taken running under Pilot's claim, its claim cleared at the take, and
        # its stop unanswered (V19; D1).
        starts, environments, _, _ = _services(
            container, supervise, stop_after=timedelta(0)
        )
        _free(session, fake, state="running")
        run = _start(starts, session, project)
        client = container.controller_client()
        stop = client.stop_environment

        def unanswered(env_id: str) -> Any:
            fake.outage()
            return stop(env_id)

        monkeypatch.setattr(client, "stop_environment", unanswered)
        _run(starts, run)
        assert _read(session, run.id).state_code == SessionState.HELD
        row = _row(session, FREE)
        assert (row.server_started_at, row.stop_due_at) == (None, None)
        assert fake.environment(FREE).status == "running"
        monkeypatch.undo()
        fake.outage(on=False)
        controller_outage.probe_answered()

        starts.stop(session, run.id, person)
        clear_after_commit_callbacks()

        row = _row(session, FREE)
        assert row.server_started_at is not None and row.stop_due_at is not None
        claim_stop(container, environments, supervise).run(session)
        assert fake.environment(FREE).status == "stopped"
        assert fake.environment(FREE).resets == 0
        row = _row(session, FREE)
        assert (row.server_started_at, row.stop_due_at) == (None, None)
        assert _read(session, run.id).environment_id == FREE


NAMED = "example-other-1a2b3c"
NAMED_NAME = "Other-1"
STARTING_NAMED = {"type": STARTING, "text": f"Starting {NAMED_NAME}…"}


def _not_pilots(
    fake: ServedFakeController, state: EnvironmentStatus = "stopped"
) -> None:
    """An environment of the fleet Pilot did not create, `state`: Pilot has
    no row of it."""
    fake.add_environment(NAMED, name=NAMED_NAME, repo="example/Other", status=state)


def _place_in(
    starts: SessionStartService,
    db: DbSession,
    project: Project,
    env_id: str = NAMED,
) -> models.Session:
    """A work item placed in the environment by name, as `add_item` places
    one: the environment's row made, then the placing."""
    starts.named_environment(db, env_id)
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


class TestNamedEnvironment:
    """The environment a work item is placed in by name is the controller's,
    its row made at the placing (F86.9; DB 344, Environment)."""

    def test_the_first_touch_makes_its_row_from_the_controllers_report(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
    ) -> None:
        _not_pilots(fake, "running")

        starts.named_environment(session, NAMED)

        row = _row(session, NAMED)
        assert (row.name, row.last_state, row.exempt) == (NAMED_NAME, "running", False)
        # Never one of Pilot's own, and under no claim; its repository the
        # one the controller reports (DB 644).
        assert (row.use_code, row.server_created_at) == (None, None)
        assert row.repo == "example/Other"
        assert _claim(row) == (None, None, None)

    def test_a_row_pilot_has_is_left_as_it_is_and_the_controller_still_asked(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
    ) -> None:
        free = _free(session, fake, name="camp")
        fake.calls.clear()

        starts.named_environment(session, FREE)

        assert fake.calls == [f"GET /environments/{FREE}"]
        row = _row(session, FREE)
        assert (row.name, row.repo, row.delete_due_at) == (
            "camp",
            REPO,
            free.delete_due_at,
        )

    @pytest.mark.parametrize("known_to_pilot", [False, True])
    def test_one_the_controller_does_not_have_is_not_found(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        known_to_pilot: bool,
    ) -> None:
        if known_to_pilot:
            # A conversation's caller, named by its id: the controller had no
            # report on it at the opening.
            session.add(Environment(id=NAMED, name=NAMED, exempt=False))
            session.flush()

        with pytest.raises(RecordNotFoundException, match=NAMED):
            starts.named_environment(session, NAMED)

    def test_no_controller_refuses_it(
        self,
        container: ServiceContainer,
        fake: _Recording,
        supervise: Supervise,
        session: DbSession,
    ) -> None:
        _not_pilots(fake)
        starts = _services(container, supervise, controller_configured=False)[0]

        with pytest.raises(
            InvalidOperationException, match="no controller is configured"
        ):
            starts.named_environment(session, NAMED)

        assert fake.calls == []

    def test_a_controller_that_fails_otherwise_is_raised_as_it_is(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
    ) -> None:
        fake.close()

        with pytest.raises(ExternalServiceException) as refused:
            starts.named_environment(session, NAMED)

        assert not isinstance(refused.value, RecordNotFoundException)
        assert session.get(Environment, NAMED) is None


class TestStoreGrants:
    """The store's grants file is read off its checkout, through the
    controller."""

    def test_the_file_is_read_as_the_stores_checkout_holds_it(
        self, starts: SessionStartService, fake: _Recording, session: DbSession
    ) -> None:
        store_grants(fake)
        fake.calls.clear()

        assert starts.store_grants(session) == grants_file()
        assert fake.calls == [
            f"GET /environments/{STORE_ENVIRONMENT_ID}/file"
            "?path=%2Fwork%2FPilotProjects%2Frules%2Fgrants.md"
        ]

    def test_a_stopped_stores_file_is_read_and_a_later_read_is_the_file_then(
        self, starts: SessionStartService, fake: _Recording, session: DbSession
    ) -> None:
        store_grants(fake)
        assert fake.environment(STORE_ENVIRONMENT_ID).status == "stopped"
        starts.store_grants(session)
        put_grants(fake, "# The grants, rewritten — in words\n")

        assert starts.store_grants(session) == "# The grants, rewritten — in words\n"

    def test_the_settings_store_is_read_while_the_record_names_none(
        self,
        container: ServiceContainer,
        supervise: Supervise,
        fake: _Recording,
        session: DbSession,
        store: Environment,
    ) -> None:
        store.last_state = GONE
        session.flush()
        names_the_store(container, OTHER_STORE)
        starts = _services(container, supervise)[0]
        fake.add_environment(OTHER_STORE, name="PilotProjects")
        fake.put_file(OTHER_STORE, GRANTS_FILE, grants_file().encode())

        assert starts.store_grants(session) == grants_file()
        assert fake.calls == [
            f"GET /environments/{OTHER_STORE}/file"
            "?path=%2Fwork%2FPilotProjects%2Frules%2Fgrants.md"
        ]

    def test_with_no_store_it_is_refused(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        store: Environment,
    ) -> None:
        store_grants(fake)
        fake.calls.clear()
        store.last_state = GONE
        session.flush()

        with pytest.raises(InvalidOperationException) as refused:
            starts.store_grants(session)

        assert refused.value.message == (f"Cannot place a work item because {NO_STORE}")
        assert fake.calls == []

    def test_a_checkout_without_the_file_is_the_controllers_refusal(
        self, starts: SessionStartService, fake: _Recording, session: DbSession
    ) -> None:
        fake.add_environment(STORE_ENVIRONMENT_ID, name="PilotProjects")

        with pytest.raises(ControllerProblem) as refused:
            starts.store_grants(session)

        assert refused.value.problem_type is ControllerProblemType.NOT_FOUND
        assert refused.value.operation == (
            f"read {GRANTS_FILE} in environment {STORE_ENVIRONMENT_ID}"
        )

    def test_no_controller_refuses_it(
        self,
        container: ServiceContainer,
        fake: _Recording,
        supervise: Supervise,
        session: DbSession,
    ) -> None:
        store_grants(fake)
        fake.calls.clear()
        starts = _services(container, supervise, controller_configured=False)[0]

        with pytest.raises(InvalidOperationException) as refused:
            starts.store_grants(session)

        assert refused.value.message == (
            "Cannot place a work item because no controller is configured"
        )
        assert fake.calls == []


class TestStartWorkIn:
    """A work item placed in an environment by name (F86.9; DB 344): no
    repository, its Session there from its birth, through the gate as any."""

    def test_its_session_is_in_the_environment_from_its_birth_and_its_work_keeps_no_repository(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        _not_pilots(fake)
        starts.named_environment(session, NAMED)
        fake.calls.clear()

        work = starts.start_work_in(
            session,
            project.id,
            NAMED,
            title="Renaming the badge",
            brief=BRIEF,
            message=BRIEF,
            cwd=CWD,
            agent="reviewer",
            model="opus",
            reasoning_effort="high",
        )

        item = session.get_one(Item, work.id)
        run = _read(session, work.id)
        assert (item.kind_code, item.title, item.seq) == (
            "work",
            "Renaming the badge",
            1,
        )
        assert (work.session_kind_code, work.repo, work.autopilot) == (
            "work",
            None,
            project.autopilot,
        )
        assert work.brief == BRIEF
        assert (run.state_code, run.environment_id, run.kind_code, run.cwd) == (
            SessionState.STARTING,
            NAMED,
            "work",
            CWD,
        )
        assert (run.agent, run.model, run.reasoning_effort) == (
            "reviewer",
            "opus",
            "high",
        )
        assert (run.controller_session, run.conversation_id) == (None, None)
        (brief,) = _turns(session, run.id)
        assert (brief.seq, brief.message, brief.ended_at) == (1, BRIEF, None)
        # It enters the phase that starts the environment: none prepares it.
        assert _server(session, run.id) == [(None, STARTING_NAMED)]
        assert "_LoopStart" in _callbacks()
        clear_after_commit_callbacks()
        # No controller call in the placing.
        assert fake.calls == []

    def test_it_works_on_the_plans_task_and_one_not_in_the_plan_is_not_found(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        _not_pilots(fake)
        starts.named_environment(session, NAMED)

        with pytest.raises(RecordNotFoundException, match="Plan task"):
            starts.start_work_in(
                session,
                project.id,
                NAMED,
                title="Renaming the badge",
                brief=BRIEF,
                message=BRIEF,
                cwd=CWD,
                plan_task_id="nope",
            )

    def test_in_a_paused_project_it_is_held_in_its_environment_with_nothing_run(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        _not_pilots(fake)
        project.paused = True
        session.flush()

        run = _place_in(starts, session, project)

        assert (run.state_code, run.environment_id) == (SessionState.HELD, NAMED)
        held = starts.held(session, run)
        assert held is not None and held.reason == "paused"
        assert _server(session, run.id) == []
        assert _verbs(fake, NAMED) == []

    def test_it_counts_for_the_slot_as_any_work_item(
        self,
        container: ServiceContainer,
        fake: _Recording,
        supervise: Supervise,
        session: DbSession,
        project: Project,
    ) -> None:
        starts = _services(container, supervise, work_max=1)[0]
        _not_pilots(fake)
        first = _place_in(starts, session, project)

        second = _start(starts, session, project)

        assert first.state_code == SessionState.STARTING
        assert second.state_code == SessionState.HELD
        held = starts.held(session, second)
        assert held is not None and (held.reason, held.running) == ("slot", 1)

    def test_two_placed_in_one_environment_are_both_placed(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        _not_pilots(fake)

        first = _place_in(starts, session, project)
        second = _place_in(starts, session, project)

        assert first.id != second.id
        assert [(run.state_code, run.environment_id) for run in (first, second)] == [
            (SessionState.STARTING, NAMED),
            (SessionState.STARTING, NAMED),
        ]

    def test_the_stores_environment_is_refused(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        fake.add_environment(STORE_ENVIRONMENT_ID, name="PilotProjects", exempt=True)
        starts.named_environment(session, STORE_ENVIRONMENT_ID)

        with pytest.raises(InvalidOperationException) as refused:
            starts.start_work_in(
                session,
                project.id,
                STORE_ENVIRONMENT_ID,
                title="Renaming the badge",
                brief=BRIEF,
                message=BRIEF,
                cwd=CWD,
            )

        assert str(refused.value) == (
            f"Cannot place a work item in {STORE_ENVIRONMENT_ID} because {THE_STORE}"
        )
        assert session.scalars(select(Item)).all() == []
        assert session.scalars(select(models.Session)).all() == []

    def test_the_settings_store_is_refused_while_the_record_names_none(
        self,
        container: ServiceContainer,
        supervise: Supervise,
        fake: _Recording,
        session: DbSession,
        project: Project,
        store: Environment,
    ) -> None:
        store.last_state = GONE
        session.flush()
        names_the_store(container, OTHER_STORE)
        starts = _services(container, supervise)[0]
        fake.add_environment(OTHER_STORE, name="PilotProjects", exempt=True)
        starts.named_environment(session, OTHER_STORE)

        with pytest.raises(InvalidOperationException) as refused:
            starts.start_work_in(
                session,
                project.id,
                OTHER_STORE,
                title="Renaming the badge",
                brief=BRIEF,
                message=BRIEF,
                cwd=CWD,
            )

        assert str(refused.value) == (
            f"Cannot place a work item in {OTHER_STORE} because {THE_STORE}"
        )

    def test_the_store_a_create_replaced_is_refused(
        self,
        container: ServiceContainer,
        supervise: Supervise,
        fake: _Recording,
        session: DbSession,
        project: Project,
        store: Environment,
    ) -> None:
        """The record names the store the create made; the setting still the
        one it replaced, which the server never starts again (DB 647)."""
        names_the_store(container, OTHER_STORE)
        starts = _services(container, supervise)[0]
        fake.add_environment(OTHER_STORE, name="PilotProjects", exempt=True)
        starts.named_environment(session, OTHER_STORE)

        with pytest.raises(InvalidOperationException) as refused:
            starts.start_work_in(
                session,
                project.id,
                OTHER_STORE,
                title="Renaming the badge",
                brief=BRIEF,
                message=BRIEF,
                cwd=CWD,
            )

        assert str(refused.value) == (
            f"Cannot place a work item in {OTHER_STORE} because {THE_STORE}"
        )
        assert session.scalars(select(models.Session)).all() == []

    def test_a_store_gone_is_not_the_store(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        store: Environment,
    ) -> None:
        store.last_state = GONE
        session.flush()

        work = starts.start_work_in(
            session,
            project.id,
            STORE_ENVIRONMENT_ID,
            title="Renaming the badge",
            brief=BRIEF,
            message=BRIEF,
            cwd=CWD,
        )

        assert _read(session, work.id).environment_id == STORE_ENVIRONMENT_ID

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
        standing: dict[str, Any],
        refusal: str,
    ) -> None:
        _not_pilots(fake)
        starts.named_environment(session, NAMED)
        for column, value in standing.items():
            setattr(project, column, value)
        session.flush()

        with pytest.raises(
            InvalidOperationException,
            match=f"Cannot place a work item in {NAMED} because {refusal}",
        ):
            starts.start_work_in(
                session,
                project.id,
                NAMED,
                title="Renaming the badge",
                brief=BRIEF,
                message=BRIEF,
                cwd=CWD,
            )

        assert session.scalars(select(Item)).all() == []

    def test_no_controller_refuses_it(
        self,
        container: ServiceContainer,
        fake: _Recording,
        supervise: Supervise,
        session: DbSession,
        project: Project,
    ) -> None:
        starts = _services(container, supervise, controller_configured=False)[0]

        with pytest.raises(
            InvalidOperationException, match="no controller is configured"
        ):
            starts.start_work_in(
                session,
                project.id,
                NAMED,
                title="Renaming the badge",
                brief=BRIEF,
                message=BRIEF,
                cwd=CWD,
            )

    def test_an_unknown_project_is_not_found(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
    ) -> None:
        with pytest.raises(RecordNotFoundException, match="Project"):
            starts.start_work_in(
                session,
                uuid.uuid4(),
                NAMED,
                title="Renaming the badge",
                brief=BRIEF,
                message=BRIEF,
                cwd=CWD,
            )


class TestRunPlacedByName:
    """The start of a work item placed in an environment by name (F86.9; DB
    344): it starts the environment when it is stopped, under the claim, and
    makes, takes, names and resets none, in one Pilot did not create as in
    one of Pilot's own."""

    def test_a_stopped_environment_pilot_did_not_create_is_started_under_the_claim(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        _not_pilots(fake)
        run = _place_in(starts, session, project)

        _run(starts, run)

        run = _read(session, run.id)
        assert (run.state_code, run.environment_id) == (SessionState.RUNNING, NAMED)
        assert _verbs(fake, NAMED) == ["start"]
        assert fake.created == []
        assert CREATE_ENVIRONMENT not in fake.calls
        assert (fake.environment(NAMED).name, fake.environment(NAMED).resets) == (
            NAMED_NAME,
            0,
        )
        row = _row(session, NAMED)
        assert (row.name, row.server_created_at) == (NAMED_NAME, None)
        # F88.1: Pilot started it, so the shutdown timer has it.
        assert row.server_started_at is not None
        assert row.started_pod_at == fake.environment(NAMED).pod_started_at is not None
        assert _server(session, run.id) == [(None, STARTING_NAMED), (None, CREATING)]
        (headless,) = fake.sessions(NAMED)
        assert run.controller_session == headless.name
        assert fake.create_bodies == [{"cwd": CWD}]
        assert _sends(fake, NAMED, headless.name) == 1

    def test_a_running_one_is_left_as_it_runs_under_no_claim(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        _not_pilots(fake, "running")
        pod = fake.environment(NAMED).pod_started_at
        run = _place_in(starts, session, project)

        _run(starts, run)

        assert _read(session, run.id).state_code == SessionState.RUNNING
        assert _verbs(fake, NAMED) == ["start"]
        assert fake.environment(NAMED).pod_started_at == pod
        assert _claim(_row(session, NAMED)) == (None, None, None)

    def test_one_of_pilots_own_holding_an_earlier_work_items_tree_is_started_as_it_stands(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        # P-293: free, so a start by its repository would take and reset it.
        _free(session, fake)
        run = _place_in(starts, session, project, FREE)

        _run(starts, run)

        run = _read(session, run.id)
        assert (run.state_code, run.environment_id) == (SessionState.RUNNING, FREE)
        assert _verbs(fake, FREE) == ["start"]
        assert (fake.environment(FREE).name, fake.environment(FREE).resets) == (None, 0)
        assert fake.created == []
        assert _row(session, FREE).name == FREE
        assert _server(session, run.id) == [
            (None, {"type": STARTING, "text": f"Starting {FREE}…"}),
            (None, CREATING),
        ]

    def test_no_start_by_its_repository_takes_it_while_the_work_is_there(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        _free(session, fake)
        named = _place_in(starts, session, project, FREE)
        _run(starts, named)

        by_repository = _start(starts, session, project)
        _run(starts, by_repository)

        (created,) = fake.created
        assert _env(session, by_repository.id) == created != FREE
        assert _verbs(fake, FREE) == ["start"]
        assert fake.environment(FREE).resets == 0

    def test_the_delete_timer_leaves_it_while_the_work_is_there(
        self,
        container: ServiceContainer,
        fake: _Recording,
        supervise: Supervise,
        session: DbSession,
        project: Project,
    ) -> None:
        starts, _, pool, _ = _services(container, supervise)
        _free(session, fake, freed_at=datetime.now(UTC) - timedelta(days=8))
        _place_in(starts, session, project, FREE)

        pool.run_delete_timer(session)

        assert fake.environment(FREE).status == "stopped"
        row = _row(session, FREE)
        assert (row.last_state, row.delete_due_at) == ("stopped", None)

    def test_one_held_at_the_gate_starts_there_once_it_opens(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        _not_pilots(fake)
        project.paused = True
        session.flush()
        run = _place_in(starts, session, project)
        project.paused = False
        session.flush()

        _release(starts)
        clear_after_commit_callbacks()

        run = _read(session, run.id)
        assert (run.state_code, run.environment_id) == (SessionState.STARTING, NAMED)
        _run(starts, run)
        assert _read(session, run.id).state_code == SessionState.RUNNING
        assert _verbs(fake, NAMED) == ["start"]
        assert _server(session, run.id) == [(None, STARTING_NAMED), (None, CREATING)]

    def test_one_the_controller_no_longer_has_fails_its_start(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        _not_pilots(fake)
        run = _place_in(starts, session, project)
        fake.remove_environment(NAMED)

        _run(starts, run)

        run = _assert_failed(session, run.id)
        assert run.environment_id == NAMED
        assert fake.created == []

    @pytest.mark.parametrize("pilots_own", [False, True])
    def test_its_resume_with_no_conversation_starts_afresh_there_untaken_and_unreset(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        pilots_own: bool,
    ) -> None:
        env_id = FREE if pilots_own else NAMED
        if pilots_own:
            _free(session, fake)
        else:
            _not_pilots(fake)
        fake.refuse_sends = True
        failed = _place_in(starts, session, project, env_id)
        _run(starts, failed)
        fake.refuse_sends = False
        failed = _read(session, failed.id)
        assert failed.state_code == SessionState.FAILED
        assert failed.conversation_id is None
        earlier = failed.controller_session
        assert earlier is not None
        claim = _claim(_row(session, env_id))
        assert claim[0] is not None

        run = starts.resume(session, failed.id)
        clear_after_commit_callbacks()

        # In a headless session of its own, in the environment as it stands:
        # its claim is the one its first start took.
        assert (run.state_code, run.environment_id, run.controller_session) == (
            SessionState.STARTING,
            env_id,
            None,
        )
        assert _claim(_row(session, env_id))[:2] == claim[:2]
        _run(starts, run)
        run = _read(session, run.id)
        assert (run.state_code, run.environment_id) == (SessionState.RUNNING, env_id)
        assert run.controller_session not in (None, earlier)
        assert _verbs(fake, env_id) == ["start", "start"]
        assert fake.environment(env_id).resets == 0
        assert fake.created == []
        assert [turn.message for turn in _turns(session, run.id)] == [BRIEF, BRIEF]
        assert _server(session, run.id)[-2:] == [
            (
                None,
                {"type": STARTING, "text": f"Starting {_row(session, env_id).name}…"},
            ),
            (None, CREATING),
        ]

    def test_a_stopped_one_resumes_its_conversation_there(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        _not_pilots(fake)
        run = _place_in(starts, session, project)
        _run(starts, run)
        clear_after_commit_callbacks()
        run = _read(session, run.id)
        _named(fake, run)
        starts.stop(session, run.id, person)
        clear_after_commit_callbacks()
        _turn_ends(starts, fake, run, "interrupted")
        name = run.controller_session

        resumed = starts.resume(session, run.id)
        clear_after_commit_callbacks()
        _run(starts, resumed)

        resumed = _read(session, run.id)
        assert (resumed.state_code, resumed.environment_id) == (
            SessionState.RUNNING,
            NAMED,
        )
        assert resumed.controller_session == name
        assert [turn.message for turn in _turns(session, run.id)] == [BRIEF, CONTINUE]
        assert _verbs(fake, NAMED) == ["start"]

    def test_one_stopped_while_held_claims_nothing_of_its_environment(
        self,
        container: ServiceContainer,
        fake: _Recording,
        supervise: Supervise,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        # One of Pilot's own with no claim: a start by its repository that
        # ends before its reset claims it for the timer, which this never
        # does (DB 344).
        starts, environments, _, _ = _services(
            container, supervise, stop_after=timedelta(0)
        )
        _free(session, fake)
        project.paused = True
        session.flush()
        run = _place_in(starts, session, project, FREE)
        fake.calls.clear()

        starts.stop(session, run.id, person)
        clear_after_commit_callbacks()
        claim_stop(container, environments, supervise).run(session)

        assert _read(session, run.id).state_code == SessionState.STOPPED
        assert _claim(_row(session, FREE)) == (None, None, None)
        assert _calls_on(fake, FREE) == []


class TestRoomMade:
    """A work item's bring-up refused at the node's cap stops one idle
    environment and is made once more (F171.5, F143.5); the refused start
    fails only where nothing could be stopped (`TestRunFails`)."""

    def test_another_repositorys_free_environment_makes_room_for_its_create(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        # P-429's second gap: a free environment of the pool serves the start
        # of a repository it was not made from.
        other = "example-other-free"
        idle_pool_environment(session, fake, other, repo="example/Other")
        fake.capped()
        run = _start(starts, session, project)

        _run(starts, run)

        run = _read(session, run.id)
        assert run.state_code == SessionState.RUNNING
        assert run.environment_id == fake.created[0]
        assert fake.environment(other).status == "stopped"
        assert fake.calls.count(CREATE_ENVIRONMENT) == 2


class TestRunFails:
    @pytest.mark.parametrize(
        ("refusal", "repo", "problem"),
        [
            ("capped", REPO, "409 admission-blocked"),
            ("not-whitelisted", REPO, "403 namespace-not-whitelisted"),
            ("invalid", "not-a-repository", "422 validation-error"),
        ],
    )
    def test_a_create_the_controller_refuses_fails_the_session_unretried(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        controller_outage: ControllerOutage,
        refusal: str,
        repo: str,
        problem: str,
    ) -> None:
        if refusal == "capped":
            fake.capped()
        elif refusal == "not-whitelisted":
            fake.not_whitelisted("example")
        run = _read(session, _start_work(starts, session, project, repo=repo).id)

        _run(starts, run)

        run = _assert_failed(session, run.id)
        assert run.error is not None and problem in run.error
        assert run.environment_id is None
        assert _server(session, run.id) == [
            (None, {"type": START_FAILED, "reason": run.error}),
        ]
        assert fake.calls.count(CREATE_ENVIRONMENT) == 1
        assert session.scalars(select(Environment.id)).all() == [STORE_ENVIRONMENT_ID]
        assert not controller_outage.holds

    @pytest.mark.parametrize("status", ["error", "stopped"])
    def test_an_environment_that_settles_other_than_running_fails_the_session(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        status: str,
    ) -> None:
        fake.settle_creates(status)
        run = _start(starts, session, project)

        _run(starts, run)

        run = _assert_failed(session, run.id)
        assert run.error is not None and f"it settled {status}" in run.error
        assert _server(session, run.id) == [
            (None, PREPARING),
            (None, {"type": START_FAILED, "reason": run.error}),
        ]
        assert fake.create_bodies == []
        # Bound to its item, which shows Resume (D1).
        assert run.environment_id == fake.created[0]

    def test_a_session_create_the_controller_refuses_fails_the_session(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        controller_outage: ControllerOutage,
    ) -> None:
        fake.during_settle = lambda: fake.unreachable(fake.created[0])
        run = _start(starts, session, project)

        _run(starts, run)

        run = _assert_failed(session, run.id)
        assert run.error is not None and "worker-unreachable" in run.error
        assert run.controller_session is None
        # The controller answered, about one environment (review O2).
        assert not controller_outage.holds
        assert _server(session, run.id) == [
            (None, PREPARING),
            (None, CREATING),
            (None, {"type": START_FAILED, "reason": run.error}),
        ]

    def test_a_brief_whose_send_fails_fails_the_session_with_the_turns_error(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        controller_outage: ControllerOutage,
    ) -> None:
        fake.refuse_sends = True
        run = _start(starts, session, project)

        _run(starts, run)

        (brief,) = _turns(session, run.id)
        assert brief.error is not None and "worker-unreachable" in brief.error
        assert not controller_outage.holds
        run = _assert_failed(session, run.id, brief.error)
        assert run.controller_session is not None
        # The send's own record says so, in the brief's Turn.
        assert _server(session, run.id) == [
            (None, PREPARING),
            (None, CREATING),
            (1, {"type": SEND_FAILED, "reason": brief.error}),
        ]

    @pytest.mark.parametrize("failure", ["create", "send"])
    def test_a_failed_start_has_the_environment_pilot_created_stopped(
        self,
        container: ServiceContainer,
        fake: _Recording,
        supervise: Supervise,
        session: DbSession,
        project: Project,
        failure: str,
    ) -> None:
        # Review r1, B2 (F125): no time to stand idle, so the next tick is due.
        starts, environments, _, _ = _services(
            container, supervise, stop_after=timedelta(0)
        )
        if failure == "create":
            fake.during_settle = lambda: fake.unreachable(fake.created[0])
        else:
            fake.refuse_sends = True
        run = _start(starts, session, project)

        _run(starts, run)

        _assert_failed(session, run.id)
        env_id = _env(session, run.id)
        assert _row(session, env_id).stop_due_at is not None
        claim_stop(container, environments, supervise).run(session)
        assert fake.environment(env_id).status == "stopped"
        row = _row(session, env_id)
        assert (row.stop_due_at, row.server_started_at) == (None, None)

    def test_a_failed_start_leaves_the_timer_unarmed_while_another_session_runs_there(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        run = _brought_up(starts, session, project)
        env_id = _env(session, run.id)
        session.add(
            models.Session(
                project_id=project.id,
                environment_id=env_id,
                kind_code="work",
                cwd=CWD,
                token_hash=uuid.uuid4().hex,
                state_code=SessionState.RUNNING,
            )
        )
        session.flush()
        fake.refuse_sends = True

        _run(starts, run)

        _assert_failed(session, run.id)
        row = _row(session, env_id)
        assert row.server_started_at is not None and row.stop_due_at is None

    def test_a_failed_create_arms_no_timer(
        self,
        container: ServiceContainer,
        fake: _Recording,
        supervise: Supervise,
        session: DbSession,
        project: Project,
    ) -> None:
        starts, environments, _, _ = _services(
            container, supervise, stop_after=timedelta(0)
        )
        fake.capped()
        run = _start(starts, session, project)

        _run(starts, run)
        claim_stop(container, environments, supervise).run(session)

        _assert_failed(session, run.id)
        assert session.scalars(select(Environment.id)).all() == [STORE_ENVIRONMENT_ID]
        assert [call for call in fake.calls if call.endswith("/stop")] == []


def _held(starts: SessionStartService, db: DbSession, project: Project) -> Work:
    """A work item whose start the gate held, written as `_start_work` writes
    one."""
    work = _start_work(starts, db, project)
    assert _read(db, work.id).state_code == SessionState.HELD
    return work


def _release(starts: SessionStartService) -> None:
    """The release loop's run, as its loop calls it."""
    starts.release(LoopHandle("start:held"))


class TestStartThroughTheGate:
    def test_with_the_controller_unreachable_the_start_is_held_and_runs_nothing(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        controller_outage: ControllerOutage,
    ) -> None:
        controller_outage.call_unanswered()

        run = _start(starts, session, project)
        _run(starts, run)

        run = _read(session, run.id)
        assert run.state_code == SessionState.HELD
        assert (
            run.current_line,
            run.error,
            run.controller_session,
            run.environment_id,
        ) == (None, None, None, None)
        (brief,) = _turns(session, run.id)
        assert (brief.message, brief.ended_at, brief.error) == (BRIEF, None, None)
        assert _server(session, run.id) == []
        assert fake.calls == []

    def test_in_a_paused_project_the_start_is_held(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        project.paused = True
        session.flush()

        run = _start(starts, session, project)

        assert run.state_code == SessionState.HELD
        assert _server(session, run.id) == []

    @pytest.mark.parametrize(
        ("paused", "reason"),
        [(True, HeldReason.PAUSED), (False, HeldReason.CONTROLLER_UNREACHABLE)],
    )
    def test_a_held_work_item_is_placed_its_line_saying_why_with_no_environment(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        controller_outage: ControllerOutage,
        paused: bool,
        reason: HeldReason,
    ) -> None:
        project.paused = paused
        session.flush()
        if not paused:
            controller_outage.call_unanswered()

        work = _start_work(starts, session, project)

        assert session.get_one(Item, work.id).done_at is None
        status = work_status(
            session,
            [work.id],
            unreachable=controller_outage.holds,
            halts=starts._halts,
            slots=starts._slots,
            estimates=ESTIMATES,
            uses=starts._uses(),
        )[work.id]
        assert (status.state, status.held_reason) == (SessionState.HELD, reason)
        assert status.current_line is None
        # Held before its start provides one, it has none (DB 107).
        assert status.environment is None


class TestHeld:
    @pytest.mark.parametrize(
        ("paused", "reason"),
        [(True, HeldReason.PAUSED), (False, HeldReason.CONTROLLER_UNREACHABLE)],
    )
    def test_a_held_session_is_held_for_the_gates_reason(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        controller_outage: ControllerOutage,
        paused: bool,
        reason: HeldReason,
    ) -> None:
        project.paused = paused
        session.flush()
        if not paused:
            controller_outage.call_unanswered()

        run = _start(starts, session, project)

        assert starts.held(session, run) == Held(reason)

    def test_a_slot_held_session_is_held_for_the_slot_with_its_count(
        self,
        container: ServiceContainer,
        supervise: Supervise,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        starts = _services(container, supervise, project_max=1)[0]
        _start(starts, session, project)

        run = _start(starts, session, project)

        assert starts.held(session, run) == Held(HeldReason.SLOT, 1)

    def test_a_starting_session_and_one_the_gate_holds_no_longer_are_held_for_nothing(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        starting = _start(starts, session, project)
        project.paused = True
        session.flush()
        held = _start(starts, session, project)
        project.paused = False
        session.flush()

        assert starts.held(session, starting) is None
        assert starts.held(session, held) is None


def _usage(db: DbSession, *, week: float, five_hour: float) -> None:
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


class TestUsageHalt:
    """The usage halts at the gate, its first condition, a work item's alone
    (F135, F135.1, F135.4, F141.5; DB 266; V02, V12)."""

    @pytest.mark.parametrize(
        ("week", "five_hour", "reason"),
        [
            (0.9, 0.1, HeldReason.WEEK_HALT),
            (0.5, 0.75, HeldReason.FIVE_HOUR_HALT),
            (0.95, 0.8, HeldReason.WEEK_HALT),
        ],
    )
    def test_a_work_items_start_is_held_its_line_saying_which_halt(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        week: float,
        five_hour: float,
        reason: HeldReason,
    ) -> None:
        _usage(session, week=week, five_hour=five_hour)

        work = _held(starts, session, project)

        run = _read(session, work.id)
        assert starts.held(session, run) == Held(reason)
        status = work_status(
            session,
            [work.id],
            unreachable=False,
            halts=starts._halts,
            slots=starts._slots,
            estimates=ESTIMATES,
            uses=starts._uses(),
        )[work.id]
        assert status.held_reason == reason
        assert fake.calls == []

    def test_the_halt_comes_before_the_pause_and_the_outage(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        controller_outage: ControllerOutage,
    ) -> None:
        project.paused = True
        session.flush()
        controller_outage.call_unanswered()
        _usage(session, week=0.95, five_hour=0.1)

        run = _read(session, _held(starts, session, project).id)

        assert starts.held(session, run) == Held(HeldReason.WEEK_HALT)

    def test_a_work_items_resume_is_held(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        stopped = _stopped_item(starts, fake, session, project, person)
        _usage(session, week=0.5, five_hour=0.8)

        run = starts.resume(session, stopped.id)

        assert run.state_code == SessionState.HELD
        assert starts.held(session, run) == Held(HeldReason.FIVE_HOUR_HALT)

    def test_a_chats_start_goes_on(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        _usage(session, week=1.2, five_hour=1.2)

        assert _brain(starts, session, project).state_code == SessionState.STARTING

    def test_a_held_jobs_and_chats_go_on_and_a_work_items_stays_held(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        environment: Environment,
        controller_outage: ControllerOutage,
    ) -> None:
        controller_outage.call_unanswered()
        work = _held(starts, session, project)
        job = _job(container, session, project, environment, SessionState.HELD)
        chat = _chat(session, project, environment, SessionState.HELD)
        controller_outage.probe_answered()
        _usage(session, week=0.95, five_hour=0.8)

        _release(starts)

        assert _read(session, work.id).state_code == SessionState.HELD
        assert _read(session, job.id).state_code == SessionState.STARTING
        assert _read(session, chat.id).state_code == SessionState.STARTING

    def test_a_halt_lifted_by_a_reading_lets_the_held_start_go_on(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        _usage(session, week=0.95, five_hour=0.1)
        work = _held(starts, session, project)
        _usage(session, week=0.04, five_hour=0.1)

        _release(starts)

        assert _read(session, work.id).state_code == SessionState.STARTING


class TestRunHeld:
    @pytest.mark.parametrize("answer", ["none", "ingress"])
    @pytest.mark.parametrize(
        ("call", "phases", "created", "claim"),
        [
            ("create", [], False, "no-environment"),
            ("settle", [PREPARING], False, "no-pod"),
            ("session", [PREPARING, CREATING], False, "pod"),
            ("snapshot", [PREPARING, CREATING], True, "pod"),
            ("send", [PREPARING, CREATING], True, "pod"),
        ],
    )
    def test_a_start_whose_call_the_controller_does_not_answer_is_held_where_its_rows_stand(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        controller_outage: ControllerOutage,
        engine_events: list[EngineEvent],
        answer: str,
        call: str,
        phases: list[dict[str, str]],
        created: bool,
        claim: str,
    ) -> None:
        def down() -> None:
            fake.outage(answer=answer)

        run = _start(starts, session, project)
        if call == "create":
            down()
        else:
            hooks = {
                "settle": "during_provision",
                "session": "during_settle",
                "snapshot": "during_create",
                "send": "during_snapshot",
            }
            setattr(fake, hooks[call], down)

        _run(starts, run)

        run = _read(session, run.id)
        assert (run.state_code, run.error) == (SessionState.HELD, None)
        assert (run.controller_session is not None) is created
        (brief,) = _turns(session, run.id)
        assert (brief.ended_at, brief.error) == (None, None)
        assert [payload for _, payload in _server(session, run.id)] == phases
        if claim == "no-environment":
            assert run.environment_id is None
        else:
            row = _row(session, _env(session, run.id))
            assert row.server_started_at is not None
            assert row.started_pod_at == (
                None if claim == "no-pod" else fake.environment(row.id).pod_started_at
            )
        assert controller_outage.holds
        assert _moves(engine_events)[-2:] == [
            WorkMoved(project.id, run.id),
            ProjectChanged(project.id),
        ]


class TestRelease:
    def test_once_the_gate_opens_every_held_start_goes_on(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        controller_outage: ControllerOutage,
    ) -> None:
        controller_outage.call_unanswered()
        held = [_held(starts, session, project) for _ in range(2)]
        controller_outage.probe_answered()

        _release(starts)

        for work in held:
            run = _read(session, work.id)
            assert run.state_code == SessionState.STARTING
            # Its phase is the create's, which its loop makes.
            assert _server(session, run.id) == []
        assert fake.calls == []

    def test_a_held_resume_going_on_clears_its_environments_shutdown_timer(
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
        assert _row(session, env_id).stop_due_at is not None
        controller_outage.call_unanswered()
        starts.resume(session, stopped.id)
        clear_after_commit_callbacks()
        controller_outage.probe_answered()

        _release(starts)

        assert _read(session, stopped.id).state_code == SessionState.STARTING
        assert _row(session, env_id).stop_due_at is None

    def test_nothing_goes_on_while_the_outage_holds(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        controller_outage: ControllerOutage,
    ) -> None:
        controller_outage.call_unanswered()
        work = _held(starts, session, project)

        _release(starts)

        assert _read(session, work.id).state_code == SessionState.HELD

    def test_a_paused_projects_start_stays_held_and_a_chats_goes_on(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        environment: Environment,
        controller_outage: ControllerOutage,
    ) -> None:
        project.paused = True
        session.flush()
        controller_outage.call_unanswered()
        work = _held(starts, session, project)
        chat = _chat(session, project, environment, SessionState.HELD)
        controller_outage.probe_answered()

        _release(starts)

        assert _read(session, work.id).state_code == SessionState.HELD
        assert _read(session, chat.id).state_code == SessionState.STARTING
        # The store is not Pilot's own: its start is no create's.
        assert _server(session, chat.id) == [
            (None, {"type": STARTING, "text": "Starting Example-1…"})
        ]

    @pytest.mark.parametrize("state", [SessionState.STARTING, SessionState.FAILED])
    def test_a_session_no_longer_held_is_left_alone(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        controller_outage: ControllerOutage,
        state: SessionState,
    ) -> None:
        controller_outage.call_unanswered()
        run = _read(session, _held(starts, session, project).id)
        run.state_code = state
        session.flush()
        controller_outage.probe_answered()

        _release(starts)

        assert _read(session, run.id).state_code == state
        assert _server(session, run.id) == []

    def test_a_start_held_once_its_session_was_created_goes_on_to_its_brief_alone(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        controller_outage: ControllerOutage,
    ) -> None:
        fake.during_snapshot = fake.outage
        run = _start(starts, session, project)
        _run(starts, run)
        name = _read(session, run.id).controller_session
        assert name is not None
        fake.outage(on=False)
        controller_outage.probe_answered()

        _release(starts)
        _run(starts, run)

        run = _read(session, run.id)
        assert (run.state_code, run.controller_session) == (SessionState.RUNNING, name)
        assert _server(session, run.id) == [(None, PREPARING), (None, CREATING)]
        assert fake.calls.count(CREATE_ENVIRONMENT) == 1
        assert fake.create_bodies == [{"cwd": CWD}]
        assert _sends(fake, _env(session, run.id), name) == 1

    def test_a_start_held_while_its_environment_came_up_awaits_that_bring_up(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        controller_outage: ControllerOutage,
    ) -> None:
        # Its create's row committed, and its settle cut (review B3).
        fake.during_provision = fake.outage
        run = _start(starts, session, project)
        _run(starts, run)
        env_id = _env(session, run.id)
        claimed = _row(session, env_id).server_started_at
        assert claimed is not None and _row(session, env_id).started_pod_at is None
        fake.outage(on=False)
        controller_outage.probe_answered()

        _release(starts)
        _run(starts, run)

        assert _read(session, run.id).state_code == SessionState.RUNNING
        assert _server(session, run.id) == [
            (None, PREPARING),
            (None, PREPARING),
            (None, CREATING),
        ]
        # No second environment, and no start of this one.
        assert fake.calls.count(CREATE_ENVIRONMENT) == 1
        assert f"POST /environments/{env_id}/start" not in fake.calls
        row = _row(session, env_id)
        assert row.server_started_at == claimed
        assert row.started_pod_at == fake.environment(env_id).pod_started_at


class TestWithdraw:
    """A job held before its brief, withdrawn by its trigger item's Undo:
    stopped by no one with no Turn, so the gate never starts it, its line
    told (F14.1; V29)."""

    def test_it_is_stopped_by_no_one_with_no_turn_and_never_released(
        self,
        container: ServiceContainer,
        session: DbSession,
        starts: SessionStartService,
        project: Project,
        engine_events: list[EngineEvent],
    ) -> None:
        job = models.Session(
            project_id=project.id,
            kind_code="job",
            cwd="/work/PilotProjects",
            token_hash="9" * 64,
            state_code=SessionState.HELD,
        )
        session.add(job)
        session.flush()
        container.record_service().place_work(
            project, job, "Deciding what is next", trigger=WorkTrigger.ITEM_DONE
        )
        at = datetime.now(UTC)
        engine_events.clear()

        starts.withdraw(session, job, at)
        _release(starts)

        job = _read(session, job.id)
        assert (
            job.state_code,
            job.stopped_at,
            job.stopped_by_user_id,
            job.turns,
            job.current_line,
        ) == (SessionState.STOPPED, at, None, 0, None)
        assert _turns(session, job.id) == []
        assert set(_moves(engine_events)) == {
            WorkMoved(project.id, job.id),
            ProjectChanged(project.id),
        }


class TestProbe:
    def test_while_the_outage_does_not_hold_it_calls_nothing(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        controller_outage: ControllerOutage,
    ) -> None:
        # A call would go unanswered, and turn the outage on.
        fake.outage()

        starts.run_probe(session)

        assert not controller_outage.holds

    def test_the_controllers_answer_turns_the_outage_off(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        controller_outage: ControllerOutage,
    ) -> None:
        controller_outage.call_unanswered()

        starts.run_probe(session)

        assert not controller_outage.holds

    @pytest.mark.parametrize("answer", ["none", "ingress"])
    def test_a_controller_still_out_keeps_it_on(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        controller_outage: ControllerOutage,
        answer: str,
    ) -> None:
        controller_outage.call_unanswered()
        since = controller_outage.since
        fake.outage(answer=answer)

        starts.run_probe(session)

        assert controller_outage.since == since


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


def _created_elsewhere(
    container: ServiceContainer, pool: EnvironmentPool, run_id: uuid.UUID
) -> str:
    """The environment a process now gone created for the Session's start,
    its row and the Session's Environment committed, its bring-up's settle
    never read."""
    created = container.controller_client().create_environment(REPO, SLUG)
    with scoped_session(container) as db:
        pool.record_created(db, created, REPO)
        db.get_one(models.Session, run_id).environment_id = created.env_id
    return created.env_id


@pytest.fixture
def committed_fake(committed_app: Flask) -> Iterator[_Recording]:
    served = _Recording(keepalive_seconds=0.2)
    client_of(committed_app.container, served)
    try:
        yield served
    finally:
        served.close()


class TestStartLoop:
    @pytest.fixture
    def loop_log(self) -> Iterator[LogWaiter]:
        with listening(SUPERVISOR_LOGGER) as waiter:
            yield waiter

    def test_a_work_items_start_runs_from_its_commit_to_its_done_and_the_timers_stop(
        self,
        committed_app: Flask,
        committed_fake: _Recording,
        supervise: Supervise,
        loop_log: LogWaiter,
    ) -> None:
        container = committed_app.container
        starts, _, _, coordinator = _services(
            container, supervise, stop_after=timedelta(seconds=0.2)
        )
        project_id = _committed_project(container)
        coordinator.fire_startup()

        work_id = _committed_work(starts, container, project_id)

        loop_log.wait_for(rf"Loop start:{work_id} started")
        loop_log.wait_for(rf"Loop start:{work_id} ended")
        loop_log.wait_for(rf"Loop relay:{work_id} started")
        run = _committed(container, work_id)
        env_id = _committed_env(container, work_id)
        assert run.state_code == SessionState.RUNNING
        assert run.controller_session is not None
        committed_fake.play(env_id, run.controller_session, raw_turn("turn_text"))
        committed_fake.finish(env_id, run.controller_session, "success", "Done.")
        wait_until(
            lambda: _committed(container, work_id).state_code == SessionState.IDLE,
            "the brief's turn ended",
        )
        wait_until(
            lambda: committed_fake.environment(env_id).status == "stopped",
            "the claim's stop stopped the environment",
        )
        with scoped_session(container) as db:
            kinds = [stored.record.kind_code for stored in _records(db, work_id)]
            item = db.get_one(Item, work_id)
            (brief,) = _turns(db, work_id)
            assert (item.done_at, item.done_cause_code, item.done_by_user_id) == (
                brief.ended_at,
                "turn_ended",
                None,
            )
        assert kinds[:2] == [RecordKind.SERVER, RecordKind.SERVER]
        assert kinds[-1] == RecordKind.RESULT
        assert set(kinds[2:-1]) == {RecordKind.CLAUDE}

    def test_startup_resumes_a_start_that_was_cut(
        self,
        committed_app: Flask,
        committed_fake: _Recording,
        supervise: Supervise,
        loop_log: LogWaiter,
    ) -> None:
        container = committed_app.container
        project_id = _committed_project(container)
        # A process that wrote the Session and was gone before its loop ran.
        cut, _, _, _ = _services(container, supervise)
        run_id = _committed_work(cut, container, project_id)
        _, _, _, coordinator = _services(container, supervise)

        with listening(START_LOGGER) as log:
            coordinator.fire_startup()
            log.wait_for(rf"Resuming the start of session {run_id}")

        loop_log.wait_for(rf"Loop relay:{run_id} started")
        run = _committed(container, run_id)
        assert run.state_code == SessionState.RUNNING
        assert run.controller_session is not None
        assert committed_fake.calls.count(CREATE_ENVIRONMENT) == 1
        assert committed_fake.create_bodies == [{"cwd": CWD}]
        assert (
            _sends(committed_fake, run.environment_id or "", run.controller_session)
            == 1
        )

    def test_startup_resumes_a_start_cut_after_its_create_and_creates_no_second_environment(
        self,
        committed_app: Flask,
        committed_fake: _Recording,
        supervise: Supervise,
        loop_log: LogWaiter,
    ) -> None:
        container = committed_app.container
        project_id = _committed_project(container)
        cut, environments, pool, _ = _services(container, supervise)
        run_id = _committed_work(cut, container, project_id)
        env_id = _created_elsewhere(container, pool, run_id)
        _, _, _, coordinator = _services(container, supervise)

        coordinator.fire_startup()

        loop_log.wait_for(rf"Loop relay:{run_id} started")
        assert _committed(container, run_id).state_code == SessionState.RUNNING
        assert committed_fake.calls.count(CREATE_ENVIRONMENT) == 1
        assert f"POST /environments/{env_id}/start" not in committed_fake.calls
        assert [each["envId"] for each in committed_fake.managed()] == [env_id]
        with scoped_session(container) as db:
            assert _row(db, env_id).started_pod_at == (
                committed_fake.environment(env_id).pod_started_at
            )

    def test_a_brief_the_controller_got_before_a_cut_is_not_sent_again(
        self,
        committed_app: Flask,
        committed_fake: _Recording,
        supervise: Supervise,
        loop_log: LogWaiter,
    ) -> None:
        container = committed_app.container
        project_id = _committed_project(container)
        cut, _, pool, _ = _services(container, supervise)
        run_id = _committed_work(cut, container, project_id)
        # The cut process created the environment and the session and sent
        # the brief; the send's commit was lost.
        env_id = _created_elsewhere(container, pool, run_id)
        client = container.controller_client()
        name = client.create_headless_session(env_id, HeadlessCreateRequest()).name
        with scoped_session(container) as db:
            db.get_one(models.Session, run_id).controller_session = name
        client.send_message(env_id, name, BRIEF)
        _, _, _, coordinator = _services(container, supervise)

        coordinator.fire_startup()

        loop_log.wait_for(rf"Loop relay:{run_id} started")
        assert _committed(container, run_id).state_code == SessionState.RUNNING
        assert _sends(committed_fake, env_id, name) == 1
        committed_fake.play(env_id, name, raw_turn("turn_text"))
        committed_fake.finish(env_id, name, "success", "Done.")
        wait_until(
            lambda: _committed(container, run_id).state_code == SessionState.IDLE,
            "the brief's turn ended",
        )

    def test_a_controller_session_another_process_recorded_first_stands(
        self,
        committed_app: Flask,
        committed_fake: _Recording,
        supervise: Supervise,
    ) -> None:
        container = committed_app.container
        starts, _, _, _ = _services(container, supervise)
        project_id = _committed_project(container)
        run_id = _committed_work(starts, container, project_id)
        client = container.controller_client()
        other: list[str] = []

        def another_process_creates() -> None:
            # Its create answered, and its commit, before this run's.
            env_id = _committed_env(container, run_id)
            other.append(
                client.create_headless_session(env_id, HeadlessCreateRequest()).name
            )
            with scoped_session(container) as db:
                run = db.get_one(models.Session, run_id)
                run.controller_session = other[0]
                run.token_hash = "f" * 64

        committed_fake.during_create = another_process_creates

        starts.run(run_id, LoopHandle(f"start:{run_id}"))

        env_id = _committed_env(container, run_id)
        run = _committed(container, run_id)
        assert run.controller_session == other[0]
        # The token the recorded session carries is the one the record knows.
        assert run.token_hash == "f" * 64
        assert run.started_at is None
        assert run.state_code == SessionState.RUNNING
        assert committed_fake.session(env_id, other[0]).status == "busy"
        orphan = [s.name for s in committed_fake.sessions(env_id) if s.name != other[0]]
        assert [committed_fake.session(env_id, n).status for n in orphan] == ["idle"]

    def test_the_tokens_hash_is_committed_before_the_brief_is_sent(
        self,
        committed_app: Flask,
        committed_fake: _Recording,
        supervise: Supervise,
    ) -> None:
        container = committed_app.container
        starts, _, _, _ = _services(container, supervise, mcp_url=MCP_URL)
        project_id = _committed_project(container)
        run_id = _committed_work(starts, container, project_id)
        placed = _committed(container, run_id).token_hash
        at_send: list[str] = []
        committed_fake.during_send = lambda: at_send.append(
            _committed(container, run_id).token_hash
        )

        starts.run(run_id, LoopHandle(f"start:{run_id}"))

        (body,) = committed_fake.create_bodies
        assert at_send == [token_hash(_token(body))]
        assert at_send[0] != placed
        assert _committed(container, run_id).state_code == SessionState.RUNNING

    def test_a_failure_after_another_process_ran_the_session_changes_nothing(
        self,
        committed_app: Flask,
        committed_fake: _Recording,
        supervise: Supervise,
    ) -> None:
        container = committed_app.container
        starts, _, _, _ = _services(container, supervise)
        project_id = _committed_project(container)
        run_id = _committed_work(starts, container, project_id)

        def another_process_runs_it() -> None:
            with scoped_session(container) as db:
                run = db.get_one(models.Session, run_id)
                run.state_code = SessionState.RUNNING
                env_id = run.environment_id
            assert env_id is not None
            committed_fake.unreachable(env_id)

        committed_fake.during_create = another_process_runs_it

        starts.run(run_id, LoopHandle(f"start:{run_id}"))

        run = _committed(container, run_id)
        assert (run.state_code, run.error) == (SessionState.RUNNING, None)
        with scoped_session(container) as db:
            assert [payload for _, payload in _server(db, run_id)] == [
                PREPARING,
                CREATING,
            ]

    @pytest.mark.parametrize("state", [SessionState.RUNNING, SessionState.IDLE])
    def test_a_session_another_process_moved_on_while_its_environment_came_up_is_left_alone(
        self,
        committed_app: Flask,
        committed_fake: _Recording,
        supervise: Supervise,
        state: SessionState,
    ) -> None:
        container = committed_app.container
        starts, _, _, _ = _services(container, supervise)
        project_id = _committed_project(container)
        run_id = _committed_work(starts, container, project_id)
        client = container.controller_client()
        other: list[str] = []
        lines: list[dict[str, Any] | None] = []

        def another_process_runs_it() -> None:
            # Its create and its brief's send committed, and at `idle` the
            # brief's turn ended, before this run's environment settles.
            env_id = _committed_env(container, run_id)
            name = client.create_headless_session(env_id, HeadlessCreateRequest()).name
            client.send_message(env_id, name, BRIEF)
            other.append(name)
            now = datetime.now(UTC)
            lines.append(
                {"state": "thinking", "since": now.isoformat()}
                if state == SessionState.RUNNING
                else None
            )
            with scoped_session(container) as db:
                run = db.get_one(models.Session, run_id)
                run.controller_session = name
                run.state_code = state
                run.current_line = lines[0]
                if state == SessionState.IDLE:
                    _turns(db, run_id)[0].ended_at = now
            if state == SessionState.IDLE:
                committed_fake.finish(env_id, name, "success", "Done.")

        committed_fake.during_settle = another_process_runs_it

        starts.run(run_id, LoopHandle(f"start:{run_id}"))

        env_id = _committed_env(container, run_id)
        run = _committed(container, run_id)
        assert (run.state_code, run.controller_session) == (state, other[0])
        assert run.current_line == lines[0]
        with scoped_session(container) as db:
            assert [payload for _, payload in _server(db, run_id)] == [PREPARING]
        assert [s.name for s in committed_fake.sessions(env_id)] == other
        assert _sends(committed_fake, env_id, other[0]) == 1

    def test_a_controller_session_another_process_recorded_while_its_environment_came_up_gets_the_brief(
        self,
        committed_app: Flask,
        committed_fake: _Recording,
        supervise: Supervise,
    ) -> None:
        container = committed_app.container
        starts, _, _, _ = _services(container, supervise)
        project_id = _committed_project(container)
        run_id = _committed_work(starts, container, project_id)
        client = container.controller_client()
        other: list[str] = []

        def another_process_creates_and_stops() -> None:
            # Its create committed, and its loop told to stop before the send.
            env_id = _committed_env(container, run_id)
            other.append(
                client.create_headless_session(env_id, HeadlessCreateRequest()).name
            )
            with scoped_session(container) as db:
                db.get_one(models.Session, run_id).controller_session = other[0]

        committed_fake.during_settle = another_process_creates_and_stops

        starts.run(run_id, LoopHandle(f"start:{run_id}"))

        env_id = _committed_env(container, run_id)
        run = _committed(container, run_id)
        assert (run.state_code, run.controller_session) == (
            SessionState.RUNNING,
            other[0],
        )
        with scoped_session(container) as db:
            assert [payload for _, payload in _server(db, run_id)] == [PREPARING]
        assert [s.name for s in committed_fake.sessions(env_id)] == other
        assert _sends(committed_fake, env_id, other[0]) == 1

    def test_an_environment_another_process_gave_the_session_first_stands_and_this_runs_is_stopped(
        self,
        committed_app: Flask,
        committed_fake: _Recording,
        supervise: Supervise,
    ) -> None:
        container = committed_app.container
        starts, _, pool, _ = _services(container, supervise)
        project_id = _committed_project(container)
        run_id = _committed_work(starts, container, project_id)
        other: list[str] = []

        def another_process_creates_first() -> None:
            # A roll's overlap (§8.1): its create and its row committed
            # before this run's create is answered.
            other.append(_created_elsewhere(container, pool, run_id))

        committed_fake.during_provision = another_process_creates_first

        starts.run(run_id, LoopHandle(f"start:{run_id}"))

        assert _committed_env(container, run_id) == other[0]
        (mine,) = [env_id for env_id in committed_fake.created if env_id != other[0]]
        assert committed_fake.environment(mine).status == "stopped"
        assert committed_fake.environment(mine).name == "camp-2"
        assert committed_fake.sessions(mine) == []
        with scoped_session(container) as db:
            row = _row(db, mine)
            assert (row.repo, row.server_started_at, row.stop_due_at) == (
                REPO,
                None,
                None,
            )
            assert [payload for _, payload in _server(db, run_id)] == []

    def test_the_take_commits_before_any_controller_call(
        self,
        committed_app: Flask,
        committed_fake: _Recording,
        supervise: Supervise,
    ) -> None:
        container = committed_app.container
        starts, _, _, _ = _services(container, supervise)
        project_id = _committed_project(container)
        with scoped_session(container) as db:
            _free(db, committed_fake)
        run_id = _committed_work(starts, container, project_id)
        seen: list[tuple[Any, ...]] = []

        def read_the_committed_rows() -> None:
            # Another connection, as the take's rename is answered.
            with scoped_session(container) as db:
                row = _row(db, FREE)
                seen.append(
                    (
                        db.get_one(models.Session, run_id).environment_id,
                        row.server_started_at,
                        row.delete_due_at,
                    )
                )

        committed_fake.during_rename = read_the_committed_rows

        starts.run(run_id, LoopHandle(f"start:{run_id}"))

        assert seen == [(FREE, None, None)]
        assert _committed(container, run_id).state_code == SessionState.RUNNING

    def test_an_environment_left_free_is_unnamed_then_deleted_by_the_delete_timer(
        self,
        committed_app: Flask,
        committed_fake: _Recording,
        supervise: Supervise,
        loop_log: LogWaiter,
    ) -> None:
        container = committed_app.container
        starts, _, _, coordinator = _services(
            container, supervise, delete_after=timedelta(seconds=0.5)
        )
        project_id = _committed_project(container)
        coordinator.fire_startup()
        work_id = _committed_work(starts, container, project_id)
        loop_log.wait_for(rf"Loop relay:{work_id} started")
        run = _committed(container, work_id)
        env_id = _committed_env(container, work_id)
        assert run.controller_session is not None

        committed_fake.finish(env_id, run.controller_session, "success", "Done.")

        wait_until(
            lambda: _committed_row(container, env_id).delete_due_at is not None,
            "the delete timer armed the free environment",
        )
        assert committed_fake.environment(env_id).name is None
        wait_until(
            lambda: _committed_row(container, env_id).last_state == "gone",
            "the delete timer deleted it",
        )
        assert f"DELETE /environments/{env_id}" in committed_fake.calls
        assert committed_fake.managed() == []
        row = _committed_row(container, env_id)
        assert (row.name, row.delete_due_at) == (env_id, None)
        assert _committed(container, work_id).environment_id == env_id


def _committed_row(container: ServiceContainer, env_id: str) -> Environment:
    with scoped_session(container) as db:
        row = _row(db, env_id)
        db.expunge(row)
        return row


def _stop_then_resume(
    starts: SessionStartService,
    container: ServiceContainer,
    run_id: uuid.UUID,
    then: Callable[[], None] | None = None,
) -> Callable[[], None]:
    """The work item's Stop and then its Resume, each committed in a
    transaction of its own as the person's two requests make them, then
    `then`."""

    def stop_then_resume() -> None:
        with scoped_session(container) as db:
            person = db.scalars(select(User).where(User.handle == "ada")).one()
            starts.stop(db, run_id, person)
        with scoped_session(container) as db:
            starts.resume(db, run_id)
        if then is not None:
            then()

    return stop_then_resume


def _overtaken_then_resumed(starts: SessionStartService, run_id: uuid.UUID) -> None:
    """The start loop's run that the Stop and the Resume overtake, then the
    run the Resume's `again` asks for once it returns."""
    for _ in range(2):
        starts.run(run_id, LoopHandle(f"start:{run_id}"))


class TestRunOvertaken:
    """A start's run that a Stop and then a Resume with no conversation
    overtake changes nothing of the Resume's start, a fresh one: the run the
    Resume asks for goes on from the rows, in the environment reset under
    Pilot's claim and in a headless session of its own (review B1, B3; V19,
    V23)."""

    @pytest.mark.parametrize("taken", [False, True], ids=["created", "taken"])
    def test_one_overtaken_while_its_environment_comes_up_leaves_it_to_the_resumes_reset_under_the_timer(
        self,
        committed_app: Flask,
        committed_fake: _Recording,
        supervise: Supervise,
        taken: bool,
    ) -> None:
        container = committed_app.container
        starts, environments, _, _ = _services(
            container, supervise, stop_after=timedelta(0)
        )
        project_id = _committed_project(container)
        if taken:
            with scoped_session(container) as db:
                _free(db, committed_fake)
        run_id = _committed_work(starts, container, project_id)
        committed_fake.during_settle = _stop_then_resume(starts, container, run_id)

        _overtaken_then_resumed(starts, run_id)

        env_id = _committed_env(container, run_id)
        run = _committed(container, run_id)
        assert run.state_code == SessionState.RUNNING
        assert run.controller_session is not None
        # The Resume's reset follows the overtaken run's create or reset.
        assert committed_fake.environment(env_id).resets == (2 if taken else 1)
        row = _committed_row(container, env_id)
        assert row.server_started_at is not None
        assert row.started_pod_at == committed_fake.environment(env_id).pod_started_at
        assert [each.name for each in committed_fake.sessions(env_id)] == [
            run.controller_session
        ]
        assert _sends(committed_fake, env_id, run.controller_session) == 1

        _turn_ends(starts, committed_fake, run, "success")
        with scoped_session(container) as db:
            claim_stop(container, environments, supervise).run(db)

        assert committed_fake.environment(env_id).status == "stopped"

    def test_one_overtaken_while_it_creates_its_headless_session_leaves_that_one_unrecorded(
        self,
        committed_app: Flask,
        committed_fake: _Recording,
        supervise: Supervise,
    ) -> None:
        container = committed_app.container
        starts, _, _, _ = _services(container, supervise)
        project_id = _committed_project(container)
        with scoped_session(container) as db:
            _free(db, committed_fake)
        run_id = _committed_work(starts, container, project_id)
        committed_fake.during_create = _stop_then_resume(starts, container, run_id)

        starts.run(run_id, LoopHandle(f"start:{run_id}"))

        (earlier,) = [each.name for each in committed_fake.sessions(FREE)]
        assert _committed(container, run_id).controller_session is None
        assert _sends(committed_fake, FREE, earlier) == 0
        unrecorded = committed_fake.session(FREE, earlier)

        starts.run(run_id, LoopHandle(f"start:{run_id}"))

        run = _committed(container, run_id)
        assert run.state_code == SessionState.RUNNING
        # The reset swept the earlier session; its name is the new one's.
        assert run.controller_session is not None
        assert committed_fake.session(FREE, run.controller_session) is not unrecorded
        assert committed_fake.environment(FREE).resets == 2
        row = _committed_row(container, FREE)
        assert row.server_started_at is not None
        assert row.started_pod_at == committed_fake.environment(FREE).pod_started_at
        assert _sends(committed_fake, FREE, run.controller_session) == 1

    def test_a_failure_of_the_overtaken_run_does_not_fail_the_resumes_start(
        self,
        committed_app: Flask,
        committed_fake: _Recording,
        supervise: Supervise,
    ) -> None:
        container = committed_app.container
        starts, _, _, _ = _services(container, supervise)
        project_id = _committed_project(container)
        run_id = _committed_work(starts, container, project_id)

        def in_error() -> None:
            committed_fake.set_status(_committed_env(container, run_id), "error")

        committed_fake.during_settle = _stop_then_resume(
            starts, container, run_id, then=in_error
        )

        _overtaken_then_resumed(starts, run_id)

        env_id = _committed_env(container, run_id)
        run = _committed(container, run_id)
        assert (run.state_code, run.error) == (SessionState.RUNNING, None)
        assert _verbs(committed_fake, env_id) == ["rename", "stop", "reset"]
        with scoped_session(container) as db:
            assert all(
                payload["type"] != START_FAILED for _, payload in _server(db, run_id)
            )


class TestHeldLoop:
    @pytest.fixture
    def loop_log(self) -> Iterator[LogWaiter]:
        with listening(SUPERVISOR_LOGGER, START_LOGGER) as waiter:
            yield waiter

    def test_a_work_item_started_while_the_controller_is_unreachable_runs_once_it_answers(
        self,
        committed_app: Flask,
        committed_fake: _Recording,
        supervise: Supervise,
        loop_log: LogWaiter,
    ) -> None:
        container = committed_app.container
        outage = container.controller_outage()
        starts, _, _, coordinator = _services(container, supervise)
        project_id = _committed_project(container)
        coordinator.fire_startup()
        committed_fake.outage(answer="ingress")
        outage.call_unanswered()

        work_id = _committed_work(starts, container, project_id)

        assert _committed(container, work_id).state_code == SessionState.HELD
        committed_fake.outage(on=False)
        loop_log.wait_for(rf"Session {work_id} goes on from held")
        loop_log.wait_for(rf"Loop relay:{work_id} started")
        assert _committed(container, work_id).state_code == SessionState.RUNNING
        assert not outage.holds

    def test_a_start_that_meets_the_outage_after_its_create_resumes_from_its_rows_once_the_controller_answers(
        self,
        committed_app: Flask,
        committed_fake: _Recording,
        supervise: Supervise,
        loop_log: LogWaiter,
    ) -> None:
        container = committed_app.container
        starts, _, _, coordinator = _services(container, supervise)
        project_id = _committed_project(container)
        coordinator.fire_startup()
        committed_fake.during_provision = committed_fake.outage

        run_id = _committed_work(starts, container, project_id)

        loop_log.wait_for(rf"Session {run_id} is held: .*")
        env_id = _committed_env(container, run_id)
        with scoped_session(container) as db:
            claimed = _row(db, env_id).server_started_at
        assert claimed is not None
        committed_fake.outage(on=False)
        loop_log.wait_for(rf"Loop relay:{run_id} started")
        run = _committed(container, run_id)
        assert run.state_code == SessionState.RUNNING
        assert run.controller_session is not None
        assert committed_fake.calls.count(CREATE_ENVIRONMENT) == 1
        with scoped_session(container) as db:
            row = _row(db, env_id)
            assert row.server_started_at == claimed
            assert (
                row.started_pod_at == committed_fake.environment(env_id).pod_started_at
            )
        assert committed_fake.create_bodies == [{"cwd": CWD}]
        assert _sends(committed_fake, env_id, run.controller_session) == 1

    def test_held_starts_go_on_in_the_order_they_were_asked(
        self,
        committed_app: Flask,
        committed_fake: _Recording,
        supervise: Supervise,
        loop_log: LogWaiter,
    ) -> None:
        container = committed_app.container
        outage = container.controller_outage()
        # No loop of theirs runs: the supervisor never starts.
        starts, _, _, _ = _services(container, supervise)
        project_id = _committed_project(container)
        outage.call_unanswered()
        ids = [_committed_work(starts, container, project_id) for _ in range(3)]
        # Asked in an order neither their writes' nor their ids'.
        asked = [ids[1], ids[2], ids[0]]
        first = datetime.now(UTC)
        with scoped_session(container) as db:
            for offset, run_id in enumerate(asked):
                run = db.get_one(models.Session, run_id)
                run.created_at = first + timedelta(seconds=offset)
        outage.probe_answered()

        starts.release(LoopHandle("start:held"))

        with scoped_session(container) as db:
            states = {_read(db, run_id).state_code for run_id in ids}
        assert states == {SessionState.STARTING}
        assert loop_log.matching(r"Session .* goes on from held") == [
            f"Session {run_id} goes on from held" for run_id in asked
        ]

    def test_startup_resumes_the_held_starts(
        self,
        committed_app: Flask,
        committed_fake: _Recording,
        supervise: Supervise,
        loop_log: LogWaiter,
    ) -> None:
        container = committed_app.container
        project_id = _committed_project(container)
        # A process that met the outage and was gone before it ended.
        cut_outage = ControllerOutage()
        cut_outage.call_unanswered()
        cut, _, _, _ = _services(container, supervise, outage=cut_outage)
        run_id = _committed_work(cut, container, project_id)
        assert _committed(container, run_id).state_code == SessionState.HELD
        # A fresh process starts with the outage off.
        _, _, _, coordinator = _services(
            container, supervise, outage=ControllerOutage()
        )

        coordinator.fire_startup()

        loop_log.wait_for(rf"Session {run_id} goes on from held")
        loop_log.wait_for(rf"Loop relay:{run_id} started")
        assert _committed(container, run_id).state_code == SessionState.RUNNING

    def test_a_held_write_asks_the_gate_again_once_it_commits(
        self,
        committed_app: Flask,
        committed_fake: _Recording,
        supervise: Supervise,
        loop_log: LogWaiter,
    ) -> None:
        container = committed_app.container
        outage = container.controller_outage()
        starts, _, _, coordinator = _services(container, supervise)
        project_id = _committed_project(container)
        coordinator.fire_startup()
        # The probe's tick finds the controller still out until the write is in.
        committed_fake.outage(answer="ingress")
        outage.call_unanswered()

        with scoped_session(container) as db:
            run_id = starts.start_work(
                db,
                project_id,
                REPO,
                title="Renaming",
                brief=BRIEF,
                message=BRIEF,
                cwd=CWD,
            ).id
            # The controller answering again before this write's commit: the
            # release its off opened found nothing held. The pause cannot
            # lift so, as the write holds the project's row under its lock.
            committed_fake.outage(on=False)
            outage.probe_answered()

        loop_log.wait_for(rf"Session {run_id} goes on from held")
        loop_log.wait_for(rf"Loop relay:{run_id} started")

    def test_a_resume_lets_the_projects_held_starts_go_on_once_it_commits(
        self,
        committed_app: Flask,
        committed_fake: _Recording,
        supervise: Supervise,
        loop_log: LogWaiter,
    ) -> None:
        """The pause lifted from the project's icon (F141.2, F141.5)."""
        container = committed_app.container
        starts, _, _, coordinator = _services(container, supervise)
        project_id = _committed_project(container)
        with scoped_session(container) as db:
            db.get_one(Project, project_id).paused = True
        coordinator.fire_startup()
        run_id = _committed_work(starts, container, project_id)
        assert _committed(container, run_id).state_code == SessionState.HELD
        ada = AuthContext(
            subject="subject-ada", email=None, name="Ada Example", roles={"editor"}
        )

        container.session_start_service.override(providers.Object(starts))
        try:
            with scoped_session(container):
                container.project_service().transition(
                    ada, project_id, TransitionKind.RESUMED
                )
        finally:
            container.session_start_service.reset_last_overriding()

        loop_log.wait_for(rf"Session {run_id} goes on from held")
        loop_log.wait_for(rf"Loop relay:{run_id} started")
        assert _committed(container, run_id).state_code == SessionState.RUNNING


def _running(
    starts: SessionStartService, db: DbSession, project: Project
) -> models.Session:
    """A work item whose start ran to its brief's send: `running`."""
    run = _start(starts, db, project)
    _run(starts, run)
    clear_after_commit_callbacks()
    run = _read(db, run.id)
    assert run.state_code == SessionState.RUNNING
    return run


def _callbacks() -> set[str]:
    """The kinds of the callbacks waiting on the transaction's commit."""
    return {
        type(callback).__name__ for callback in after_commit_module._callbacks.get()
    }


def _naming(conversation: str) -> list[str]:
    """`claude`'s first line of a turn, naming the conversation it carries on."""
    return [
        json.dumps({"type": "system", "subtype": "init", "session_id": conversation})
    ]


def _named(fake: _Recording, run: models.Session, conversation: str = "conv-1") -> None:
    """The run's turn in flight named its conversation: `claude`'s first line,
    which binds its headless session to it, and the Session, as its relay
    takes it from that line."""
    assert run.environment_id is not None and run.controller_session is not None
    fake.play(run.environment_id, run.controller_session, _naming(conversation))
    run.conversation_id = conversation


def _turn_ends(
    starts: SessionStartService,
    fake: _Recording,
    run: models.Session,
    outcome: FinishOutcome,
) -> None:
    """The controller's turn ends as `outcome` says, and the relay records it
    to its `result`, as its loop does."""
    assert run.environment_id is not None and run.controller_session is not None
    fake.finish(
        run.environment_id, run.controller_session, outcome, "The tests failed."
    )
    starts._relays.relay(run.id, LoopHandle(f"relay:{run.id}"))


class TestStop:
    """A work item's Stop (F67.1; review A1; V04)."""

    def test_a_running_work_item_is_stopped_its_turn_left_to_its_relay(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
        engine_events: list[EngineEvent],
    ) -> None:
        run = _running(starts, session, project)
        env_id = _env(session, run.id)
        engine_events.clear()
        before = datetime.now(UTC)

        stopped = starts.stop(session, run.id, person)

        assert stopped.state_code == SessionState.STOPPED
        assert stopped.stopped_by_user_id == person.id
        assert stopped.stopped_at is not None and stopped.stopped_at >= before
        assert stopped.current_line is None
        (brief,) = _turns(session, run.id)
        assert brief.ended_at is None and stopped.turn_ended_at is None
        # Its relay records the interrupt's `result`: no record of the stop.
        assert (1, {"type": STOPPED_UNSENT}) not in _server(session, run.id)
        # The interrupt runs once the stop commits.
        assert "_InterruptStart" in _callbacks()
        name = stopped.controller_session
        assert name is not None and fake.session(env_id, name).status == "busy"
        # Nothing else runs there: Pilot's environment's timer is armed.
        assert _row(session, env_id).stop_due_at is not None
        clear_after_commit_callbacks()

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
        run = _running(starts, session, project)
        engine_events.clear()

        with scoped_session(container) as db:
            starts.stop(db, run.id, person)

        assert _moves(engine_events) == [
            WorkMoved(project.id, run.id),
            ProjectChanged(project.id),
        ]

    def test_a_starting_work_item_is_stopped_and_its_loop_sends_nothing(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        work = _start_work(starts, session, project)

        starts.stop(session, work.id, person)
        assert "_InterruptStart" not in _callbacks()
        clear_after_commit_callbacks()
        _run(starts, _read(session, work.id))

        run = _read(session, work.id)
        assert (run.state_code, run.environment_id) == (SessionState.STOPPED, None)
        (brief,) = _turns(session, run.id)
        assert brief.ended_at == run.stopped_at == run.turn_ended_at
        assert fake.calls == []
        # C13: the unsent Turn's last record says that it was stopped.
        last = _records(session, run.id)[-1]
        assert (last.turn, last.record.kind_code, last.record.payload) == (
            1,
            RecordKind.SERVER,
            {"type": STOPPED_UNSENT},
        )

    def test_a_held_work_item_is_stopped_and_nothing_of_it_starts_afterwards(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
        controller_outage: ControllerOutage,
    ) -> None:
        controller_outage.call_unanswered()
        work = _held(starts, session, project)

        starts.stop(session, work.id, person)
        clear_after_commit_callbacks()
        controller_outage.probe_answered()
        _release(starts)
        _run(starts, _read(session, work.id))

        run = _read(session, work.id)
        assert run.state_code == SessionState.STOPPED
        (brief,) = _turns(session, run.id)
        assert brief.ended_at is not None
        assert fake.calls == []
        # Nothing of its start: the stop's record alone.
        assert _server(session, run.id) == [(1, {"type": STOPPED_UNSENT})]

    def test_a_held_work_item_stopped_has_the_environment_pilot_created_stopped(
        self,
        container: ServiceContainer,
        fake: _Recording,
        supervise: Supervise,
        session: DbSession,
        project: Project,
        person: User,
        controller_outage: ControllerOutage,
    ) -> None:
        # Review r1, F1: its create's row committed, its settle unanswered and
        # its bring-up come to a running pod meanwhile; no time to stand idle.
        starts, environments, _, _ = _services(
            container, supervise, stop_after=timedelta(0)
        )
        fake.during_provision = fake.outage
        run = _start(starts, session, project)
        _run(starts, run)
        assert _read(session, run.id).state_code == SessionState.HELD
        env_id = _env(session, run.id)
        assert _row(session, env_id).started_pod_at is None
        fake.outage(on=False)
        controller_outage.probe_answered()

        starts.stop(session, run.id, person)
        clear_after_commit_callbacks()
        claim_stop(container, environments, supervise).run(session)

        assert fake.environment(env_id).status == "stopped"
        row = _row(session, env_id)
        assert (row.server_started_at, row.stop_due_at) == (None, None)

    def test_a_stop_while_its_session_is_created_sends_nothing(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        work = _start_work(starts, session, project)
        client = container.controller_client()
        create = client.create_headless_session

        def stopped_meanwhile(*args: Any) -> Any:
            created = create(*args)
            starts.stop(session, work.id, person)
            session.flush()
            return created

        monkeypatch.setattr(client, "create_headless_session", stopped_meanwhile)

        _run(starts, _read(session, work.id))
        clear_after_commit_callbacks()

        run = _read(session, work.id)
        assert (run.state_code, run.controller_session) == (SessionState.STOPPED, None)
        env_id = _env(session, run.id)
        (created,) = fake.sessions(env_id)
        assert _sends(fake, env_id, created.name) == 0

    def test_an_idle_work_item_owed_its_nudge_is_stopped_and_owed_it_no_more(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        """W8: a run halted at its turn's end, stopped as Stop and take over
        stops it, not done (D097)."""
        halted = _halted_end(starts, fake, session, project)
        (turn,) = _turns(session, halted.id)
        ended_at = turn.ended_at
        records = len(_records(session, halted.id))
        before = datetime.now(UTC)

        stopped = starts.stop(session, halted.id, person)

        assert (
            stopped.state_code,
            stopped.stopped_by_user_id,
            stopped.nudge_owed_at,
            stopped.turn_ended_at,
        ) == (SessionState.STOPPED, person.id, None, ended_at)
        assert stopped.stopped_at is not None and stopped.stopped_at >= before
        (turn,) = _turns(session, halted.id)
        assert turn.ended_at == ended_at
        # Its turn had ended: nothing to interrupt, nothing more recorded.
        assert "_InterruptStart" not in _callbacks()
        assert len(_records(session, halted.id)) == records
        assert session.get_one(Item, halted.id).done_at is None
        clear_after_commit_callbacks()

        # The halt lifted, nothing carries it on.
        _usage(session, week=0.5, five_hour=0.1)
        _nudge(starts)

        assert _read(session, halted.id).state_code == SessionState.STOPPED
        assert len(_turns(session, halted.id)) == 1

    def test_an_idle_work_items_stop_moves_the_item_and_its_state(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
        engine_events: list[EngineEvent],
    ) -> None:
        halted = _halted_end(starts, fake, session, project)
        engine_events.clear()

        with scoped_session(container) as db:
            starts.stop(db, halted.id, person)

        assert _moves(engine_events) == [
            WorkMoved(project.id, halted.id),
            ProjectChanged(project.id),
        ]

    @pytest.mark.parametrize(
        ("state", "refusal"),
        [
            # Idle with no nudge owed: its run went to its end.
            (SessionState.IDLE, "its turn has ended"),
            (SessionState.STOPPED, "it is stopped already"),
            (SessionState.FAILED, "it has failed"),
            (SessionState.ENDED, "its session has ended"),
        ],
    )
    def test_a_work_item_neither_running_starting_nor_held_is_refused(
        self,
        starts: SessionStartService,
        session: DbSession,
        project: Project,
        person: User,
        state: SessionState,
        refusal: str,
    ) -> None:
        run = _start(starts, session, project)
        run.state_code = state
        session.flush()

        with pytest.raises(InvalidOperationException, match=refusal):
            starts.stop(session, run.id, person)

        assert _read(session, run.id).stopped_at is None

    def test_a_session_with_no_work_item_is_refused(
        self,
        starts: SessionStartService,
        session: DbSession,
        project: Project,
        environment: Environment,
        person: User,
    ) -> None:
        chat = _chat(session, project, environment, SessionState.RUNNING)

        with pytest.raises(InvalidOperationException, match="it is no work item"):
            starts.stop(session, chat.id, person)

    def test_a_job_pilots_own_work_is_refused(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        session: DbSession,
        project: Project,
        environment: Environment,
        person: User,
    ) -> None:
        """F26.3: Pilot's own work has no Stop."""
        job = _job(container, session, project, environment, SessionState.RUNNING)

        with pytest.raises(InvalidOperationException) as raised:
            starts.stop(session, job.id, person)

        assert raised.value.message == (
            "Cannot stop Setting up the project because it is Pilot's own work"
        )
        assert _read(session, job.id).state_code is SessionState.RUNNING

    def test_an_unknown_session_is_not_found(
        self, starts: SessionStartService, session: DbSession, person: User
    ) -> None:
        with pytest.raises(RecordNotFoundException):
            starts.stop(session, uuid.uuid4(), person)


def _chat_in_flight(
    container: ServiceContainer,
    db: DbSession,
    project: Project,
    person: User,
    state: SessionState,
) -> models.Session:
    """A chat of `project` in `state`, a message of `person`'s its Turn."""
    run = open_chat(db, project)
    ChatWriter(db, container.session_record_service(), run).message(person, "Hi")
    run.state_code = state
    db.flush()
    clear_after_commit_callbacks()
    return run


class TestStopChat:
    """The chat's Stop (F44): its Session stopped as a work item's Stop stops
    one, refused in the chat's words when there is nothing to stop."""

    def test_a_running_chat_is_stopped_its_turn_left_to_its_relay(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        run = _chat_in_flight(container, session, project, person, SessionState.RUNNING)

        stopped = starts.stop_chat(session, run.id, person, "stop Pilot in Camp")

        assert (
            stopped.state_code,
            stopped.stopped_by_user_id,
            stopped.current_line,
            stopped.turn_ended_at,
        ) == (SessionState.STOPPED, person.id, None, None)
        (turn,) = _turns(session, run.id)
        assert turn.ended_at is None
        # The interrupt runs once the stop commits.
        assert "_InterruptStart" in _callbacks()
        clear_after_commit_callbacks()

    def test_a_starting_chat_ends_its_turn_unsent_and_moves_the_project(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        session: DbSession,
        project: Project,
        person: User,
        engine_events: list[EngineEvent],
    ) -> None:
        run = _chat_in_flight(
            container, session, project, person, SessionState.STARTING
        )
        engine_events.clear()

        with scoped_session(container) as db:
            starts.stop_chat(db, run.id, person, "stop Pilot in Camp")

        run = _read(session, run.id)
        (turn,) = _turns(session, run.id)
        assert run.state_code == SessionState.STOPPED
        assert turn.ended_at == run.stopped_at == run.turn_ended_at
        # C13: after the person's message, the record of its stop.
        assert [
            (stored.turn, stored.record.kind_code, stored.record.payload)
            for stored in _records(session, run.id)
        ][-1] == (1, RecordKind.SERVER, {"type": STOPPED_UNSENT})
        assert _records(session, run.id)[0].record.kind_code == RecordKind.SEND
        # A chat's Session has no work item; its state's move is the project's.
        assert _moves(engine_events) == [ProjectChanged(project.id)]

    @pytest.mark.parametrize(
        ("state", "refusal"),
        [
            (SessionState.IDLE, "it is not answering"),
            (SessionState.STOPPED, "it was stopped already"),
            (SessionState.ENDED, "its session has ended"),
            (SessionState.FAILED, "its session failed to start"),
        ],
    )
    def test_a_chat_neither_running_starting_nor_held_is_refused(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        session: DbSession,
        project: Project,
        person: User,
        state: SessionState,
        refusal: str,
    ) -> None:
        run = _chat_in_flight(container, session, project, person, state)

        with pytest.raises(InvalidOperationException) as raised:
            starts.stop_chat(session, run.id, person, "stop Pilot in Camp")

        assert raised.value.message == f"Cannot stop Pilot in Camp because {refusal}"
        assert _read(session, run.id).stopped_at is None


class TestStopProject:
    """Finish's and Archive's stop (F5.1, F128.1; V11)."""

    def test_every_session_running_starting_or_held_is_stopped(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        environment: Environment,
        person: User,
        controller_outage: ControllerOutage,
    ) -> None:
        running = _running(starts, session, project)
        starting = _start(starts, session, project)
        chat = _chat(session, project, environment, SessionState.STARTING)
        controller_outage.call_unanswered()
        held = _start(starts, session, project)
        controller_outage.probe_answered()
        idle = _start(starts, session, project)
        idle.state_code = SessionState.IDLE
        other = Project(created_by_user_id=person.id)
        session.add(other)
        session.flush()
        elsewhere = _start(starts, session, other)
        at = datetime.now(UTC)

        starts.stop_project(session, project, person, at)

        for stopped in (running.id, starting.id, chat.id, held.id):
            run = _read(session, stopped)
            assert (run.state_code, run.stopped_at, run.stopped_by_user_id) == (
                SessionState.STOPPED,
                at,
                person.id,
            )
        # A start under way or held: its Turn ended unsent, so recorded.
        for unsent in (starting.id, chat.id, held.id):
            assert _server(session, unsent)[-1] == (1, {"type": STOPPED_UNSENT})
        assert (1, {"type": STOPPED_UNSENT}) not in _server(session, running.id)
        assert _read(session, idle.id).state_code == SessionState.IDLE
        assert _read(session, elsewhere.id).state_code == SessionState.STARTING
        # No controller call in the transaction: the interrupt follows its commit.
        assert "_InterruptStart" in _callbacks()
        clear_after_commit_callbacks()


def _stopped_item(
    starts: SessionStartService,
    fake: _Recording,
    db: DbSession,
    project: Project,
    person: User,
) -> models.Session:
    """A work item stopped under its turn, its relay having recorded the
    interrupt's `result`, with its conversation."""
    run = _running(starts, db, project)
    _named(fake, run)
    starts.stop(db, run.id, person)
    clear_after_commit_callbacks()
    _turn_ends(starts, fake, run, "interrupted")
    run = _read(db, run.id)
    assert run.state_code == SessionState.STOPPED
    assert run.turn_ended_at is not None
    return run


def _failed_before_its_first_line(
    starts: SessionStartService,
    fake: _Recording,
    db: DbSession,
    project: Project,
) -> models.Session:
    """A work item whose start failed before its first line, its brief's send
    refused, in the environment its start created, running, with no
    conversation to continue."""
    fake.refuse_sends = True
    run = _start(starts, db, project)
    _run(starts, run)
    fake.refuse_sends = False
    run = _read(db, run.id)
    assert run.state_code == SessionState.FAILED
    assert run.conversation_id is None and run.controller_session is not None
    return run


def _claim(row: Environment) -> tuple[Any, Any, Any]:
    return (row.server_started_at, row.started_pod_at, row.stop_due_at)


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
    ) -> None:
        # V19, D1: its claim cleared at its Resume, its reset never made.
        starts, environments, _, _ = _services(
            container, supervise, stop_after=timedelta(0)
        )
        failed = _failed_before_its_first_line(starts, fake, session, project)
        env_id = _env(session, failed.id)
        project.paused = True
        session.flush()
        run = starts.resume(session, failed.id)
        clear_after_commit_callbacks()
        assert run.state_code == SessionState.HELD
        assert _claim(_row(session, env_id)) == (None, None, None)

        starts.stop(session, run.id, person)
        clear_after_commit_callbacks()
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
        client = container.controller_client()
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


REASON = "Replaced by the filing that takes the badge's colour in"


def _done(db: DbSession, run_id: uuid.UUID) -> tuple[Any, Any, Any, Any]:
    """How the work item stands done: whether, its cause, by whom and its
    Work's note."""
    item = db.get_one(Item, run_id, populate_existing=True)
    work = db.get_one(Work, run_id, populate_existing=True)
    return (
        item.done_at is not None,
        item.done_cause_code,
        item.done_by_user_id,
        work.done_note,
    )


class TestClose:
    """A work item's close for good (DB 345 to 350; slice 042's D1)."""

    def test_a_persons_close_closes_a_stopped_work_item_for_good(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        stopped = _stopped_item(starts, fake, session, project, person)
        stop = (stopped.stopped_at, stopped.stopped_by_user_id)
        turns = len(_turns(session, stopped.id))

        closed = starts.close(session, stopped.id, person)

        assert _done(session, stopped.id) == (True, "cancelled", person.id, None)
        # The Session stays as its stop left it, and no Turn is sent to it.
        assert closed.state_code == SessionState.STOPPED
        assert (closed.stopped_at, closed.stopped_by_user_id) == stop
        assert len(_turns(session, stopped.id)) == turns
        assert "_LoopStart" not in _callbacks()

    def test_a_close_of_one_no_one_stopped_is_taken(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        """Whoever stopped it: its turn interrupted elsewhere, by no one."""
        run = _running(starts, session, project)
        _named(fake, run)
        _turn_ends(starts, fake, run, "interrupted")
        assert _read(session, run.id).stopped_by_user_id is None

        starts.close(session, run.id, person)

        assert _done(session, run.id) == (True, "cancelled", person.id, None)

    def test_it_moves_the_timeline_and_folds_nothing(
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
        container.record_service().fold(
            project, session.get_one(Item, stopped.id), True
        )
        engine_events.clear()

        with scoped_session(container) as db:
            starts.close(db, stopped.id, person)

        assert ProjectChanged(project.id) in engine_events
        item = session.get_one(Item, stopped.id, populate_existing=True)
        assert (item.done_cause_code, item.folded) == ("cancelled", False)

    def test_a_nudge_owed_to_it_is_owed_no_more(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        """DB 232: a nudge is owed to no done Work, the hard stop's among
        them."""
        stopped = _stopped_item(starts, fake, session, project, person)
        stopped.nudge_owed_at = datetime.now(UTC)
        session.flush()

        closed = starts.close(session, stopped.id, person)

        assert closed.nudge_owed_at is None

    def test_its_environment_is_free_for_the_next_start(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        """DB 347: closed, it holds its environment no more, and the next
        start of its repository takes it."""
        first = _stopped_item(starts, fake, session, project, person)
        bound = _env(session, first.id)
        fake.set_status(bound, "stopped")
        _row(session, bound).last_state = "stopped"
        session.flush()

        starts.close(session, first.id, person)
        second = _start(starts, session, project)
        _run(starts, second)

        assert len(fake.created) == 1
        assert _env(session, second.id) == bound

    def test_the_documents_it_registered_are_read_once_it_commits(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        """DB 349: a stopped run has read nothing, and the close is the end
        of its run. None is closed."""
        stopped = _stopped_item(starts, fake, session, project, person)
        registered = (
            container.document_service()
            .register(project, stopped, "/work/Example/docs/refinement.md")
            .item
        )

        starts.close(session, stopped.id, person)

        assert "_ReadStart" in _callbacks()
        assert registered.done_at is None

    def test_one_closed_under_its_stopped_turn_is_read_once_that_turn_ends(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        run = _running(starts, session, project)
        _named(fake, run)
        container.document_service().register(
            project, run, "/work/Example/docs/refinement.md"
        )
        starts.stop(session, run.id, person)
        clear_after_commit_callbacks()

        starts.close(session, run.id, person)

        assert "_ReadStart" not in _callbacks()

        _turn_ends(starts, fake, run, "interrupted")

        # Its read loop waits for a STARTUP that never fires here, and a
        # second request of it is none.
        assert not starts._supervisor.start_loop(
            READ_JOB, lambda handle: None, key=str(run.id)
        )
        assert _done(session, run.id) == (True, "cancelled", person.id, None)
        assert _jobs_after(session, run.id) == []

    @pytest.mark.parametrize("state", ["running", "held"])
    def test_pilots_close_stops_what_a_stop_takes_and_closes_it_with_its_reason(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        controller_outage: ControllerOutage,
        state: str,
    ) -> None:
        if state == "held":
            controller_outage.call_unanswered()
            run = _read(session, _held(starts, session, project).id)
        else:
            run = _running(starts, session, project)
        pilot = _pilot_id(session)

        closed = starts.close(
            session, run.id, session.get_one(User, pilot), reason=REASON
        )

        assert closed.state_code == SessionState.STOPPED
        assert closed.stopped_by_user_id == pilot
        assert _done(session, run.id) == (True, "cancelled", pilot, REASON)
        assert ("_InterruptStart" in _callbacks()) == (state == "running")

    def test_pilots_close_stops_one_idle_with_its_nudge_owed(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        halted = _halted_end(starts, fake, session, project)
        pilot = _pilot_id(session)

        closed = starts.close(
            session, halted.id, session.get_one(User, pilot), reason=REASON
        )

        assert (closed.state_code, closed.stopped_by_user_id, closed.nudge_owed_at) == (
            SessionState.STOPPED,
            pilot,
            None,
        )
        assert _done(session, halted.id) == (True, "cancelled", pilot, REASON)

    def test_pilots_close_takes_one_stopped_already_as_it_stands(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        """An item stopped earlier, by a person or by Pilot: its stop stays
        whose it was."""
        stopped = _stopped_item(starts, fake, session, project, person)
        stop = (stopped.stopped_at, stopped.stopped_by_user_id)
        pilot = _pilot_id(session)

        closed = starts.close(
            session, stopped.id, session.get_one(User, pilot), reason=REASON
        )

        assert (closed.stopped_at, closed.stopped_by_user_id) == stop
        assert _done(session, stopped.id) == (True, "cancelled", pilot, REASON)

    def test_a_persons_close_of_one_not_stopped_is_refused(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        run = _running(starts, session, project)

        with pytest.raises(InvalidOperationException) as raised:
            starts.close(session, run.id, person)

        assert raised.value.message == (
            "Cannot close Renaming the badge because it is running, and its Stop"
            " comes first"
        )
        assert _read(session, run.id).state_code == SessionState.RUNNING
        assert _done(session, run.id) == (False, None, None, None)

    @pytest.mark.parametrize("pilots", [False, True], ids=["a person's", "Pilot's"])
    def test_a_failed_one_is_closed_as_it_stands(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
        pilots: bool,
    ) -> None:
        """DB 345, 347: its Session stays `failed`, its error as the failure
        wrote it, and no Turn is sent to it."""
        failed = _failed_before_its_first_line(starts, fake, session, project)
        error = failed.error
        turns = len(_turns(session, failed.id))
        user = session.get_one(User, _pilot_id(session)) if pilots else person
        reason = REASON if pilots else None

        closed = starts.close(session, failed.id, user, reason=reason)

        assert _done(session, failed.id) == (True, "cancelled", user.id, reason)
        assert (closed.state_code, closed.error, closed.stopped_by_user_id) == (
            SessionState.FAILED,
            error,
            None,
        )
        assert len(_turns(session, failed.id)) == turns
        assert "_LoopStart" not in _callbacks()

    def test_one_failed_at_the_quota_wall_is_owed_its_nudge_no_more(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        """DB 347: the close clears the nudge its wall owed it, and ends the
        Hold its rest had; the nudge loop then sends it nothing."""
        walled = _walled_end(starts, fake, session, project, week=1.0)
        assert _kinds(session, walled.id) == [(HoldKind.WEEK_HALT, True)]

        closed = starts.close(session, walled.id, person)
        _usage(session, week=0.5, five_hour=0.1)
        _nudge(starts)

        assert (closed.state_code, closed.nudge_owed_at) == (SessionState.FAILED, None)
        assert _kinds(session, walled.id) == [(HoldKind.WEEK_HALT, False)]
        assert len(_turns(session, walled.id)) == 1
        assert _done(session, walled.id) == (True, "cancelled", person.id, None)

    def test_the_documents_a_failed_run_registered_are_read_once_it_commits(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        """DB 349: a run that failed has read nothing, and the close is the
        end of its run."""
        run = _running(starts, session, project)
        _named(fake, run)
        registered = (
            container.document_service()
            .register(project, run, "/work/Example/docs/refinement.md")
            .item
        )
        _turn_ends(starts, fake, run, "error")
        assert _read(session, run.id).state_code == SessionState.FAILED
        clear_after_commit_callbacks()

        starts.close(session, run.id, person)

        assert "_ReadStart" in _callbacks()
        assert registered.done_at is None

    def test_pilots_close_of_one_whose_turn_ended_is_refused(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        run = _running(starts, session, project)
        _named(fake, run)
        _turn_ends(starts, fake, run, "success")
        clear_after_commit_callbacks()

        with pytest.raises(InvalidOperationException) as raised:
            starts.close(
                session,
                run.id,
                session.get_one(User, _pilot_id(session)),
                reason=REASON,
            )

        assert raised.value.message == (
            "Cannot close Renaming the badge because no document of its"
            " conversation is open"
        )

    def test_one_closed_already_is_refused(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        stopped = _stopped_item(starts, fake, session, project, person)
        starts.close(session, stopped.id, person)
        at = session.get_one(Item, stopped.id).done_at

        with pytest.raises(InvalidOperationException) as raised:
            starts.close(
                session,
                stopped.id,
                session.get_one(User, _pilot_id(session)),
                reason=REASON,
            )

        assert raised.value.message == (
            "Cannot close Renaming the badge because it is closed for good"
        )
        assert _done(session, stopped.id) == (True, "cancelled", person.id, None)
        assert session.get_one(Item, stopped.id).done_at == at

    def test_an_archived_project_refuses_it(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        stopped = _stopped_item(starts, fake, session, project, person)
        project.archived = True
        session.flush()

        with pytest.raises(InvalidOperationException) as raised:
            starts.close(session, stopped.id, person)

        assert raised.value.message == (
            "Cannot close Renaming the badge because its project is archived"
        )
        assert _done(session, stopped.id) == (False, None, None, None)

    def test_an_archived_project_refuses_pilots_before_it_stops_anything(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        run = _running(starts, session, project)
        project.archived = True
        session.flush()

        with pytest.raises(InvalidOperationException, match="is archived"):
            starts.close(
                session,
                run.id,
                session.get_one(User, _pilot_id(session)),
                reason=REASON,
            )

        assert _read(session, run.id).state_code == SessionState.RUNNING

    def test_a_session_with_no_work_item_is_refused(
        self,
        starts: SessionStartService,
        session: DbSession,
        project: Project,
        environment: Environment,
        person: User,
    ) -> None:
        chat = _chat(session, project, environment, SessionState.STOPPED)

        with pytest.raises(InvalidOperationException, match="it is no work item"):
            starts.close(session, chat.id, person)

    def test_a_job_pilots_own_work_is_refused(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        session: DbSession,
        project: Project,
        environment: Environment,
        person: User,
    ) -> None:
        """DB 345: a job is never closed so, its Retry being its way on."""
        job = _job(container, session, project, environment, SessionState.STOPPED)

        with pytest.raises(InvalidOperationException) as raised:
            starts.close(session, job.id, person)

        assert raised.value.message == (
            "Cannot close Setting up the project because it is Pilot's own work"
        )
        assert _done(session, job.id) == (False, None, None, None)

    def test_an_unknown_session_is_not_found(
        self, starts: SessionStartService, session: DbSession, person: User
    ) -> None:
        with pytest.raises(RecordNotFoundException):
            starts.close(session, uuid.uuid4(), person)


class TestResumeOfADoneItem:
    """DB 347: a Resume is taken only on a work item that is open."""

    def test_one_closed_for_good_takes_no_resume(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        """Its Session stays `stopped`, the state a Resume is taken from: a
        second browser's Resume, still drawn, is refused."""
        stopped = _stopped_item(starts, fake, session, project, person)
        starts.close(session, stopped.id, person)
        clear_after_commit_callbacks()
        turns = len(_turns(session, stopped.id))

        with pytest.raises(InvalidOperationException) as raised:
            starts.resume(session, stopped.id)

        assert raised.value.message == (
            "Cannot resume Renaming the badge because it is closed for good"
        )
        run = _read(session, stopped.id)
        assert run.state_code == SessionState.STOPPED
        assert len(_turns(session, stopped.id)) == turns
        assert "_LoopStart" not in _callbacks()

    def test_one_finish_closed_takes_none_once_its_project_is_reopened(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        stopped = _stopped_item(starts, fake, session, project, person)
        container.record_service().close_unanswered(project, person, datetime.now(UTC))
        session.flush()

        with pytest.raises(InvalidOperationException) as raised:
            starts.resume(session, stopped.id)

        assert raised.value.message == (
            "Cannot resume Renaming the badge because it is done"
        )


class TestStopLoop:
    """A Stop's commit interrupts the turn, and its relay records it to its
    end (F67.1)."""

    def test_a_stopped_work_item_ends_its_turn_interrupted_and_stays_stopped(
        self,
        committed_app: Flask,
        committed_fake: _Recording,
        supervise: Supervise,
    ) -> None:
        container = committed_app.container
        starts, _, _, coordinator = _services(container, supervise)
        project_id = _committed_project(container)
        coordinator.fire_startup()
        work_id = _committed_work(starts, container, project_id)
        wait_until(
            lambda: _committed(container, work_id).state_code == SessionState.RUNNING,
            "the brief sent",
        )
        env_id = _committed_env(container, work_id)
        name = _committed(container, work_id).controller_session
        assert name is not None
        committed_fake.play(env_id, name, raw_turn("turn_text")[:3])

        with scoped_session(container) as db:
            person = db.scalars(select(User).where(User.handle == "ada")).one()
            starts.stop(db, work_id, person)

        def interrupted() -> bool:
            with scoped_session(container) as db:
                return all(turn.ended_at for turn in _turns(db, work_id))

        wait_until(interrupted, "the stopped turn ended")
        result = committed_fake.session(env_id, name).result
        assert result is not None and result["interrupted"]
        run = _committed(container, work_id)
        assert run.state_code == SessionState.STOPPED
        assert run.current_line is None
        with scoped_session(container) as db:
            assert db.get_one(Item, work_id).done_at is None


HARD_HALTS = UsageHalts(
    week_limit=0.9,
    week_allowance=0.05,
    week_second_limit=0.98,
    five_hour_limit=0.75,
    week_halt=HaltSetting.HARD_STOP,
    five_hour_halt=HaltSetting.COOPERATIVE_STOP,
)
"""The halts at the default limits, the week's the hard stop."""


@pytest.fixture
def hard_starts(
    container: ServiceContainer, fake: _Recording, supervise: Supervise
) -> SessionStartService:
    """The session starts on HARD_HALTS; no loop of theirs ever runs."""
    return _services(container, supervise, halts=HARD_HALTS)[0]


def _hard_stop(starts: SessionStartService) -> None:
    """The hard stop's loop's run, as its loop calls it."""
    starts.stop_halted(LoopHandle(f"{START_JOB}:{HARD_STOP_KEY}"))


def _pilot_id(db: DbSession) -> uuid.UUID:
    return db.scalars(select(User.id).where(User.kind_code == UserKind.AGENT)).one()


class TestHardStop:
    """A usage halt's hard stop: every running work item stopped as Stop
    stops one, by Pilot, the conversation kept, its nudge owed (F135.6; DB
    269; V14)."""

    def test_a_running_work_item_is_stopped_by_pilot_its_nudge_owed(
        self,
        hard_starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        engine_events: list[EngineEvent],
    ) -> None:
        run = _running(hard_starts, session, project)
        env_id = _env(session, run.id)
        name, conversation = run.controller_session, run.conversation_id
        _usage(session, week=0.95, five_hour=0.1)
        engine_events.clear()
        before = datetime.now(UTC)

        _hard_stop(hard_starts)

        stopped = _read(session, run.id)
        assert stopped.state_code == SessionState.STOPPED
        assert stopped.stopped_by_user_id == _pilot_id(session)
        assert stopped.stopped_at is not None and stopped.stopped_at >= before
        assert stopped.nudge_owed_at == stopped.stopped_at
        assert stopped.current_line is None
        # The conversation kept: its controller session, its turn left to the
        # relay the interrupt ends.
        assert (stopped.controller_session, stopped.conversation_id) == (
            name,
            conversation,
        )
        (brief,) = _turns(session, run.id)
        assert brief.ended_at is None
        assert name is not None and fake.session(env_id, name).status == "busy"
        assert _row(session, env_id).stop_due_at is not None
        assert _moves(engine_events) == [
            WorkMoved(project.id, run.id),
            ProjectChanged(project.id),
        ]

    def test_only_the_running_work_items_are_stopped(
        self,
        container: ServiceContainer,
        hard_starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        environment: Environment,
    ) -> None:
        """A chat's and a job's go on (F135); a work item starting or held
        has sent no turn, and the gate holds it from here."""
        running = _running(hard_starts, session, project)
        starting = _start_work(hard_starts, session, project)
        chat = _chat(session, project, environment, SessionState.RUNNING)
        job = _job(container, session, project, environment, SessionState.RUNNING)
        _usage(session, week=0.95, five_hour=0.1)
        held = _held(hard_starts, session, project)

        _hard_stop(hard_starts)

        assert {
            run_id: _read(session, run_id).state_code
            for run_id in (running.id, starting.id, chat.id, job.id, held.id)
        } == {
            running.id: SessionState.STOPPED,
            starting.id: SessionState.STARTING,
            chat.id: SessionState.RUNNING,
            job.id: SessionState.RUNNING,
            held.id: SessionState.HELD,
        }
        assert [
            run_id
            for run_id in (starting.id, chat.id, job.id, held.id)
            if _read(session, run_id).nudge_owed_at is not None
        ] == []

    @pytest.mark.parametrize(
        ("week", "five_hour"),
        [(0.5, 0.1), (0.5, 0.8)],
        ids=["no halt", "the cooperative stop's"],
    )
    def test_no_hard_stop_halt_holding_stops_nothing(
        self,
        hard_starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        week: float,
        five_hour: float,
    ) -> None:
        """Read again under the Session's lock: a halt lifted, or an
        overrule made, since the loop was asked for stops nothing."""
        run = _running(hard_starts, session, project)
        _usage(session, week=week, five_hour=five_hour)

        _hard_stop(hard_starts)

        after = _read(session, run.id)
        assert (after.state_code, after.nudge_owed_at) == (SessionState.RUNNING, None)

    def test_the_week_halts_cooperative_stop_stops_nothing(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        run = _running(starts, session, project)
        _usage(session, week=0.95, five_hour=0.8)

        _hard_stop(starts)

        assert _read(session, run.id).state_code == SessionState.RUNNING

    def test_its_line_is_told_again_at_each_release_and_a_persons_stop_is_not(
        self,
        hard_starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
        engine_events: list[EngineEvent],
    ) -> None:
        """The halt its line names is read at display (decision 66): a
        halt's turn, which asks for the release, may move it."""
        halted = _running(hard_starts, session, project)
        by_a_person = _running(hard_starts, session, project)
        hard_starts.stop(session, by_a_person.id, person)
        clear_after_commit_callbacks()
        _usage(session, week=0.95, five_hour=0.1)
        _hard_stop(hard_starts)
        _usage(session, week=0.5, five_hour=0.8)
        heard = len(engine_events)

        _release(hard_starts)

        assert _moves(engine_events[heard:]) == [WorkMoved(project.id, halted.id)]
        status = work_status(
            session,
            [halted.id],
            unreachable=False,
            halts=hard_starts._halts,
            slots=hard_starts._slots,
            estimates=ESTIMATES,
            uses=hard_starts._uses(),
        )[halted.id]
        assert status.stopped_cause == StopCause.FIVE_HOUR_HALT

    def test_a_loop_told_to_stop_stops_no_more(
        self,
        hard_starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        run = _running(hard_starts, session, project)
        _usage(session, week=0.95, five_hour=0.1)
        handle = LoopHandle(f"{START_JOB}:{HARD_STOP_KEY}")
        handle._request_stop()

        hard_starts.stop_halted(handle)

        assert _read(session, run.id).state_code == SessionState.RUNNING


class TestHardStopLoop:
    """The hard stop's loop, from its ask to the turn its interrupt ends,
    on a database of its own (F135.6, F67.1)."""

    def test_a_running_work_item_ends_its_turn_interrupted_stopped_by_pilot(
        self,
        committed_app: Flask,
        committed_fake: _Recording,
        supervise: Supervise,
    ) -> None:
        container = committed_app.container
        starts, _, _, coordinator = _services(container, supervise, halts=HARD_HALTS)
        project_id = _committed_project(container)
        coordinator.fire_startup()
        work_id = _committed_work(starts, container, project_id)
        wait_until(
            lambda: _committed(container, work_id).state_code == SessionState.RUNNING,
            "the brief sent",
        )
        env_id = _committed_env(container, work_id)
        name = _committed(container, work_id).controller_session
        assert name is not None
        committed_fake.play(env_id, name, raw_turn("turn_text")[:3])
        with scoped_session(container) as db:
            _usage(db, week=0.95, five_hour=0.1)

        starts.hard_stop()

        def interrupted() -> bool:
            with scoped_session(container) as db:
                return all(turn.ended_at for turn in _turns(db, work_id))

        wait_until(interrupted, "the stopped turn ended")
        result = committed_fake.session(env_id, name).result
        assert result is not None and result["interrupted"]
        run = _committed(container, work_id)
        assert run.state_code == SessionState.STOPPED
        assert run.nudge_owed_at is not None
        assert run.controller_session == name
        with scoped_session(container) as db:
            assert run.stopped_by_user_id == _pilot_id(db)
            assert db.get_one(Item, work_id).done_at is None

    @pytest.mark.parametrize("met", ["its turn's end", "its lock let go"])
    def test_it_takes_the_projects_row_before_the_sessions(
        self,
        committed_app: Flask,
        committed_fake: _Recording,
        supervise: Supervise,
        met: str,
    ) -> None:
        """P-356: the hard stop meeting a transaction that holds the
        project's row for update and then takes the Session's, as a worker's
        turn end, a take-over, or Pilot's stop or Finish does, waits on the
        row before it locks the Session. Both commit: a run the other left
        idle is not stopped."""
        container = committed_app.container
        starts, _, _, coordinator = _services(container, supervise, halts=HARD_HALTS)
        project_id = _committed_project(container)
        coordinator.fire_startup()
        work_id = _committed_work(starts, container, project_id)
        wait_until(
            lambda: _committed(container, work_id).state_code == SessionState.RUNNING,
            "the brief sent",
        )
        with scoped_session(container) as db:
            _usage(db, week=0.95, five_hour=0.1)

        holder = container.session_maker()()
        try:
            holder.execute(
                text("SELECT id FROM projects WHERE id = :id FOR UPDATE"),
                {"id": project_id},
            )
            stopping = in_thread(lambda: _hard_stop(starts))
            wait_until(lambda: lock_waits(container) == 1, "the hard stop waiting")
            run = holder.get(models.Session, work_id, with_for_update={"nowait": True})
            assert run is not None
            if met == "its turn's end":
                run.state_code = SessionState.IDLE
                holder.commit()
            else:
                holder.rollback()
        finally:
            holder.close()
        stopping.result()

        after = _committed(container, work_id)
        if met == "its turn's end":
            assert (after.state_code, after.nudge_owed_at) == (SessionState.IDLE, None)
        else:
            assert after.state_code == SessionState.STOPPED
            assert after.nudge_owed_at == after.stopped_at


def _halted_end(
    starts: SessionStartService,
    fake: _Recording,
    db: DbSession,
    project: Project,
    *,
    week: float = 0.95,
) -> models.Session:
    """A work item whose turn ended well while the week's halt, the
    cooperative stop, held at `week`: open, `idle`, its nudge owed, on its
    conversation (DB 232)."""
    run = _running(starts, db, project)
    _named(fake, run)
    _usage(db, week=week, five_hour=0.1)
    _turn_ends(starts, fake, run, "success")
    run = _read(db, run.id)
    assert run.state_code == SessionState.IDLE
    assert run.nudge_owed_at is not None
    return run


def _nudge(starts: SessionStartService) -> None:
    """The nudges' loop's run, as its loop calls it."""
    starts.nudge(LoopHandle(f"{START_JOB}:{NUDGE_KEY}"))


def _stale(db: DbSession, *, week: float, reset_ago: timedelta) -> None:
    """A stale Usage Reading recorded now, its week's reset `reset_ago`."""
    now = datetime.now(UTC)
    reading = UsageReading(taken_at=now, received_at=now, stale=True)
    db.add(reading)
    db.flush()
    db.add_all(
        [
            WindowShare(
                reading_id=reading.id,
                window_code=UsageWindow.SEVEN_DAY,
                share=week,
                resets_at=now - reset_ago,
            ),
            WindowShare(
                reading_id=reading.id,
                window_code=UsageWindow.FIVE_HOUR,
                share=0.1,
                resets_at=now + timedelta(hours=1),
            ),
        ]
    )
    db.flush()


def _transition(
    db: DbSession, project: Project, person: User, kind: TransitionKind
) -> None:
    """The project paused or resumed by `person`, as its switch writes it."""
    db.add(
        ProjectTransition(
            project_id=project.id,
            kind_code=kind,
            at=datetime.now(UTC),
            by_user_id=person.id,
        )
    )
    project.paused = kind is TransitionKind.PAUSED
    db.flush()


def _jobs_after(db: DbSession, run_id: uuid.UUID) -> list[uuid.UUID]:
    """The jobs placed after the run's turn (design 3 D2)."""
    return list(db.scalars(select(Work.id).where(Work.trigger_item_id == run_id)))


def _nudges_asked(
    starts: SessionStartService, monkeypatch: pytest.MonkeyPatch
) -> list[str]:
    """The nudges' loop each time its supervisor is asked for it from now
    on."""
    asked: list[str] = []
    supervisor = starts._supervisor
    start_loop = supervisor.start_loop

    def recording(
        job: str, run: Any, key: str | int | None = None, *, again: bool = False
    ) -> bool:
        if (job, key) == (START_JOB, NUDGE_KEY):
            asked.append(f"{job}:{key}")
        return start_loop(job, run, key, again=again)

    monkeypatch.setattr(supervisor, "start_loop", recording)
    return asked


class TestNudge:
    """The nudge (F135.3, F141.3; DB 232; V04, V07, V23, V25): owed to a work
    item whose turn ended under a cooperative usage halt or its project's
    pause, or that the hard stop stopped, it carries the run on as a Resume
    does, a server Turn through the gate, once nothing holds it."""

    def test_a_reading_that_lifts_the_halt_lets_it_carry_the_run_on(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        engine_events: list[EngineEvent],
    ) -> None:
        halted = _halted_end(starts, fake, session, project)
        env_id, name = _env(session, halted.id), halted.controller_session
        _nudge(starts)
        assert _read(session, halted.id).nudge_owed_at is not None
        assert len(_turns(session, halted.id)) == 1

        _usage(session, week=0.5, five_hour=0.1)
        engine_events.clear()
        _nudge(starts)

        run = _read(session, halted.id)
        assert (run.state_code, run.nudge_owed_at) == (SessionState.STARTING, None)
        _, nudged = _turns(session, run.id)
        assert nudged.cause_code is TurnCause.NUDGE
        assert (nudged.seq, nudged.message, nudged.author_user_id) == (
            2,
            NUDGE,
            None,
        )
        assert (run.turns, run.turn_started_at, run.turn_ended_at) == (
            2,
            nudged.started_at,
            None,
        )
        assert WorkMoved(project.id, run.id) in _moves(engine_events)
        # Its start loop asked for once its transaction committed: a second
        # ask of it is none.
        assert not starts._supervisor.start_loop(
            START_JOB, lambda handle: None, key=str(run.id)
        )

        _run(starts, run)

        run = _read(session, run.id)
        assert run.state_code == SessionState.RUNNING
        # The same run on its conversation: its controller session, its
        # environment, one item.
        assert (run.controller_session, run.environment_id) == (name, env_id)
        assert fake.sent[-1] == NUDGE
        assert session.get_one(Item, run.id).done_at is None

    def test_the_run_is_done_at_the_nudges_normal_end_its_job_placed_then(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        """The ruling on a normal end: done at its first normal turn end
        with no halt or pause holding, its documents read and the job after
        its turn placed then, not at the halted end (decision 44)."""
        halted = _halted_end(starts, fake, session, project)
        assert _jobs_after(session, halted.id) == []
        _usage(session, week=0.5, five_hour=0.1)
        _nudge(starts)
        clear_after_commit_callbacks()
        _run(starts, _read(session, halted.id))

        _turn_ends(starts, fake, _read(session, halted.id), "success")

        run = _read(session, halted.id)
        _, nudged = _turns(session, run.id)
        assert (run.state_code, run.nudge_owed_at) == (SessionState.IDLE, None)
        item = session.get_one(Item, run.id, populate_existing=True)
        assert (item.done_at, item.done_cause_code) == (nudged.ended_at, "turn_ended")
        [job] = _jobs_after(session, run.id)
        assert session.get_one(Item, job).title == NEXT_TITLE

    def test_a_document_registered_in_the_halted_turn_is_read_at_the_nudges_normal_end(
        self,
        starts: SessionStartService,
        fake: _Recording,
        container: ServiceContainer,
        session: DbSession,
        project: Project,
    ) -> None:
        """V23: the run's documents are read at its first normal turn end,
        one it registered in the turn that ended under the halt among them,
        and the job after its turn waits for the read (decision 44; design 3
        D2)."""
        run = _running(starts, session, project)
        _named(fake, run)
        container.document_service().register(project, run, "/work/Example/notes.md")
        _usage(session, week=0.95, five_hour=0.1)
        _turn_ends(starts, fake, run, "success")
        halted = _read(session, run.id)
        assert halted.nudge_owed_at is not None
        _usage(session, week=0.5, five_hour=0.1)
        _nudge(starts)
        clear_after_commit_callbacks()
        _run(starts, _read(session, halted.id))

        _turn_ends(starts, fake, _read(session, halted.id), "success")

        item = session.get_one(Item, halted.id, populate_existing=True)
        assert item.done_cause_code == "turn_ended"
        # Its read loop waits for a STARTUP that never fires here, and a
        # second request of it is none; the job after its turn waits for it.
        assert not starts._supervisor.start_loop(
            READ_JOB, lambda handle: None, key=str(halted.id)
        )
        assert _jobs_after(session, halted.id) == []

    def test_the_stale_fallback_lifts_the_halt_a_minute_past_its_reset(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        """F135.8: a stale reading's window counts as reset a minute past its
        `resets_at`, its halt lifted."""
        halted = _halted_end(starts, fake, session, project)
        _stale(session, week=0.95, reset_ago=timedelta(seconds=30))
        _nudge(starts)
        assert _read(session, halted.id).nudge_owed_at is not None

        _stale(session, week=0.95, reset_ago=timedelta(minutes=2))
        _nudge(starts)

        run = _read(session, halted.id)
        assert (run.state_code, run.nudge_owed_at) == (SessionState.STARTING, None)
        assert _turns(session, run.id)[-1].message == NUDGE

    def test_a_halt_and_the_pause_holding_together_hold_it_until_both_lift(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        halted = _halted_end(starts, fake, session, project)
        _transition(session, project, person, TransitionKind.PAUSED)

        _usage(session, week=0.5, five_hour=0.1)
        _nudge(starts)
        assert _read(session, halted.id).nudge_owed_at is not None

        _usage(session, week=0.95, five_hour=0.1)
        _transition(session, project, person, TransitionKind.RESUMED)
        _nudge(starts)
        assert _read(session, halted.id).nudge_owed_at is not None

        _usage(session, week=0.5, five_hour=0.1)
        _nudge(starts)

        run = _read(session, halted.id)
        assert run.nudge_owed_at is None
        # Found ended under the halt, not the pause: worded for the quota.
        assert _turns(session, run.id)[-1].message == NUDGE

    def test_one_found_ended_under_the_pause_is_nudged_at_its_resume_worded_for_it(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        """F141.3: the pause's nudge, its words read from the Project
        Transitions as they stood when the run was found ended (decision
        53)."""
        run = _running(starts, session, project)
        _named(fake, run)
        _transition(session, project, person, TransitionKind.PAUSED)
        _turn_ends(starts, fake, run, "success")
        assert _read(session, run.id).nudge_owed_at is not None
        _nudge(starts)
        assert _read(session, run.id).nudge_owed_at is not None

        _transition(session, project, person, TransitionKind.RESUMED)
        _nudge(starts)

        run = _read(session, run.id)
        assert (run.state_code, run.nudge_owed_at) == (SessionState.STARTING, None)
        assert _turns(session, run.id)[-1].message == NUDGE_AFTER_A_PAUSE

    def test_the_hard_stops_is_worded_for_the_stop_once_its_stopped_turn_ended(
        self,
        hard_starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        run = _running(hard_starts, session, project)
        _named(fake, run)
        _usage(session, week=0.95, five_hour=0.1)
        _hard_stop(hard_starts)
        clear_after_commit_callbacks()
        _usage(session, week=0.5, five_hour=0.1)

        # Its interrupt still on its way: the next run sends it.
        _nudge(hard_starts)
        assert _read(session, run.id).nudge_owed_at is not None

        _turn_ends(hard_starts, fake, run, "interrupted")
        _nudge(hard_starts)

        run = _read(session, run.id)
        assert (run.state_code, run.nudge_owed_at) == (SessionState.STARTING, None)
        assert _turns(session, run.id)[-1].message == NUDGE_AFTER_A_STOP

    def test_a_persons_resume_while_the_hard_stops_is_owed_stands_in_for_it(
        self,
        hard_starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        """One continuation, never two (DB 232): the Resume clears it, held
        by the halt that still holds, and no nudge follows it."""
        run = _running(hard_starts, session, project)
        _named(fake, run)
        _usage(session, week=0.95, five_hour=0.1)
        _hard_stop(hard_starts)
        _turn_ends(hard_starts, fake, run, "interrupted")
        clear_after_commit_callbacks()

        resumed = hard_starts.resume(session, run.id)
        clear_after_commit_callbacks()

        assert (resumed.state_code, resumed.nudge_owed_at) == (SessionState.HELD, None)
        _usage(session, week=0.5, five_hour=0.1)
        _nudge(hard_starts)
        _release(hard_starts)
        run = _read(session, run.id)
        assert run.state_code == SessionState.STARTING
        assert [turn.message for turn in _turns(session, run.id)] == [BRIEF, CONTINUE]

    def test_it_takes_its_slot_through_the_gate_held_while_none_is_free(
        self,
        container: ServiceContainer,
        fake: _Recording,
        supervise: Supervise,
        session: DbSession,
        project: Project,
    ) -> None:
        """F141.5: the nudge passes the gate as every resume Pilot makes; it
        is sent, and no longer owed, once its Turn is written."""
        starts = _services(container, supervise, project_max=1)[0]
        halted = _halted_end(starts, fake, session, project)
        _usage(session, week=0.5, five_hour=0.1)
        _running(starts, session, project)

        _nudge(starts)

        run = _read(session, halted.id)
        assert (run.state_code, run.nudge_owed_at) == (SessionState.HELD, None)
        assert _turns(session, run.id)[-1].message == NUDGE
        status = work_status(
            session,
            [run.id],
            unreachable=False,
            halts=starts._halts,
            slots=starts._slots,
            estimates=ESTIMATES,
            uses=container.session_uses(),
        )[run.id]
        assert status.held_reason == HeldReason.SLOT

    @pytest.mark.parametrize("closed", ["finished", "archived", "item done"])
    def test_none_goes_to_a_work_item_closed_or_a_project_finished_or_archived(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        closed: str,
    ) -> None:
        """Nothing of such a project starts (F5.1, F128.1), and a Finish
        closes the item, which a Reopen leaves done."""
        halted = _halted_end(starts, fake, session, project)
        _usage(session, week=0.5, five_hour=0.1)
        if closed == "finished":
            project.state_code = ProjectState.FINISHED
        elif closed == "archived":
            project.archived = True
        else:
            item = session.get_one(Item, halted.id)
            item.done_at = datetime.now(UTC)
            item.done_cause_code = "finished"
        session.flush()

        _nudge(starts)

        run = _read(session, halted.id)
        assert run.state_code == SessionState.IDLE
        assert len(_turns(session, run.id)) == 1

    def test_its_line_is_told_again_at_each_release(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        engine_events: list[EngineEvent],
    ) -> None:
        """What holds it is read at display (decision 66): a halt's turn,
        which asks for the release, may move it."""
        halted = _halted_end(starts, fake, session, project)
        heard = len(engine_events)

        _release(starts)

        assert _moves(engine_events[heard:]) == [WorkMoved(project.id, halted.id)]

    def test_a_loop_told_to_stop_sends_no_more(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        halted = _halted_end(starts, fake, session, project)
        _usage(session, week=0.5, five_hour=0.1)
        handle = LoopHandle(f"{START_JOB}:{NUDGE_KEY}")
        handle._request_stop()

        starts.nudge(handle)

        assert _read(session, halted.id).nudge_owed_at is not None


class TestNudgeTimer:
    """The nudges' tick (design 2 §8.2) and the reconcile at STARTUP ask for
    their loop: an owed nudge survives a restart, and one a reading's or a
    resume's ask missed goes at the next tick."""

    def test_the_tick_asks_for_the_loop_while_one_owed_is_held_by_nothing(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        asked = _nudges_asked(starts, monkeypatch)
        starts.run_nudge_timer(session)
        _halted_end(starts, fake, session, project)
        starts.run_nudge_timer(session)
        assert asked == []

        _usage(session, week=0.5, five_hour=0.1)
        starts.run_nudge_timer(session)

        assert asked == [f"{START_JOB}:{NUDGE_KEY}"]

    def test_the_reconcile_asks_for_the_loop(
        self,
        starts: SessionStartService,
        session: DbSession,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        asked = _nudges_asked(starts, monkeypatch)

        starts._reconcile(session)

        assert asked == [f"{START_JOB}:{NUDGE_KEY}"]


class TestNudgeLoop:
    """The nudge from a process's start, on a database of its own: the run
    halted at its turn's end in one process is carried on by the next, and
    done at the nudge's end (DB 232; V04, V23)."""

    def test_an_owed_nudge_goes_after_a_restart_and_the_run_is_done_at_its_end(
        self,
        committed_app: Flask,
        committed_fake: _Recording,
        supervise: Supervise,
    ) -> None:
        container = committed_app.container
        starts, _, _, coordinator = _services(container, supervise)
        project_id = _committed_project(container)
        coordinator.fire_startup()
        work_id = _committed_work(starts, container, project_id)
        wait_until(
            lambda: _committed(container, work_id).state_code == SessionState.RUNNING,
            "the brief sent",
        )
        env_id = _committed_env(container, work_id)
        name = _committed(container, work_id).controller_session
        assert name is not None
        committed_fake.play(env_id, name, _naming("conv-1"))
        with scoped_session(container) as db:
            db.get_one(models.Session, work_id).conversation_id = "conv-1"
            _usage(db, week=0.95, five_hour=0.1)
        committed_fake.finish(env_id, name)
        wait_until(
            lambda: _committed(container, work_id).nudge_owed_at is not None,
            "the turn ended halted, its nudge owed",
        )
        coordinator.shutdown()
        with scoped_session(container) as db:
            _usage(db, week=0.5, five_hour=0.1)

        starts, _, _, coordinator = _services(container, supervise)
        coordinator.fire_startup()
        wait_until(
            lambda: _committed(container, work_id).state_code == SessionState.RUNNING,
            "the nudge sent",
        )
        assert committed_fake.sent[-1] == NUDGE
        assert _committed(container, work_id).nudge_owed_at is None
        committed_fake.finish(env_id, name)

        def done() -> bool:
            with scoped_session(container) as db:
                return db.get_one(Item, work_id).done_at is not None

        wait_until(done, "the run done at the nudge's end")
        with scoped_session(container) as db:
            assert len(_jobs_after(db, work_id)) == 1


LIMIT = "Weekly limit reached ∙ resets Jan 4, 12am"


def _walled_end(
    starts: SessionStartService,
    fake: _Recording,
    db: DbSession,
    project: Project,
    *,
    week: float,
    five_hour: float = 0.1,
) -> models.Session:
    """A work item whose turn died at the quota wall, a reading at `week`
    and `five_hour` the one at its end: `failed`, its nudge owed from its
    turn's end, on its conversation (the ruling on the wall)."""
    run = _running(starts, db, project)
    _named(fake, run)
    _usage(db, week=week, five_hour=five_hour)
    assert run.environment_id is not None and run.controller_session is not None
    fake.play(run.environment_id, run.controller_session, raw_turn("turn_wall"))
    _turn_ends(starts, fake, run, "error")
    run = _read(db, run.id)
    assert run.state_code == SessionState.FAILED
    assert run.nudge_owed_at == _turns(db, run.id)[-1].ended_at is not None
    clear_after_commit_callbacks()
    return run


def _streamed_wall(
    container: ServiceContainer, db: DbSession, run: models.Session, name: str
) -> None:
    """The invented turn at the wall recorded as the Session's last Turn's
    stream on its controller session `name`, as the relay records one."""
    run.controller_session = name
    turn = _turns(db, run.id)[-1]
    offset = 0
    for line in raw_turn("turn_wall"):
        offset += len(line) + 1
        payload = json.loads(line)
        if payload["type"] != "stream_event":
            container.session_record_service().append(
                run.id,
                RecordKind.CLAUDE,
                payload=payload,
                turn_id=turn.id,
                raw_offset=offset,
                controller_session=name,
            )


def _walled_job(
    container: ServiceContainer,
    db: DbSession,
    project: Project,
    environment: Environment,
    *,
    week: float,
    trigger: WorkTrigger = WorkTrigger.SETUP,
) -> models.Session:
    """A job of `trigger` in the store whose turn died at the quota wall, a
    reading at `week` the one at its end: `failed` on its conversation, its
    nudge owed from its turn's end."""
    _usage(db, week=week, five_hour=0.1)
    job = _chat(db, project, environment, SessionState.FAILED)
    job.kind_code = "job"
    job.conversation_id = "conv-job"
    db.flush()
    container.record_service().place_work(
        project, job, "Setting up the project", trigger=trigger
    )
    _streamed_wall(container, db, job, "pilot-job")
    ended = datetime.now(UTC)
    _turns(db, job.id)[0].ended_at = ended
    job.turn_ended_at = job.nudge_owed_at = ended
    db.flush()
    clear_after_commit_callbacks()
    return job


class TestQuotaWall:
    """A work item's or a job's turn that died at the quota wall is nudged
    once a reading confirmed the wall — the one at its end or the next — and
    there is quota again, a work item's once every halt lifted too; one no
    reading confirms is the failed end it is; a person's Resume stands in for
    the nudge (the ruling on the wall; F135.3; DB 232, 266; V04, V24, V25)."""

    def test_a_wall_the_reading_at_its_end_confirms_is_nudged_once_there_is_quota(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        walled = _walled_end(starts, fake, session, project, week=1.0)
        _nudge(starts)
        assert _read(session, walled.id).nudge_owed_at is not None
        assert len(_turns(session, walled.id)) == 1

        _usage(session, week=0.5, five_hour=0.1)
        _nudge(starts)

        run = _read(session, walled.id)
        assert (run.state_code, run.nudge_owed_at, run.error) == (
            SessionState.STARTING,
            None,
            None,
        )
        _, nudged = _turns(session, run.id)
        assert (nudged.message, nudged.author_user_id) == (NUDGE, None)
        assert session.get_one(Item, run.id).done_at is None

    def test_a_wall_the_next_reading_confirms_is_nudged_once_there_is_quota(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        walled = _walled_end(starts, fake, session, project, week=0.5)
        _nudge(starts)
        assert _read(session, walled.id).nudge_owed_at is not None

        _usage(session, week=1.0, five_hour=0.1)
        _nudge(starts)
        assert _read(session, walled.id).nudge_owed_at is not None

        _usage(session, week=0.5, five_hour=0.1)
        _nudge(starts)

        run = _read(session, walled.id)
        assert (run.state_code, run.nudge_owed_at) == (SessionState.STARTING, None)
        assert _turns(session, run.id)[-1].message == NUDGE

    def test_a_wall_no_reading_confirms_is_the_failed_end_it_is(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        engine_events: list[EngineEvent],
    ) -> None:
        """The wall a per-model limit makes, which no reading shows (D071):
        it waits on the person, for a Resume by hand (F125)."""
        walled = _walled_end(starts, fake, session, project, week=0.5)
        _usage(session, week=0.51, five_hour=0.1)
        engine_events.clear()

        _nudge(starts)

        run = _read(session, walled.id)
        assert (run.state_code, run.nudge_owed_at) == (SessionState.FAILED, None)
        assert ProjectChanged(project.id) in _moves(engine_events)
        _usage(session, week=1.0, five_hour=0.1)
        _usage(session, week=0.1, five_hour=0.1)
        _nudge(starts)
        assert len(_turns(session, run.id)) == 1
        assert _read(session, run.id).state_code == SessionState.FAILED

    @pytest.mark.parametrize(
        ("week", "five_hour"),
        [(0.95, 0.1), (0.5, 0.8)],
        ids=["the week's", "the five hours'"],
    )
    def test_a_work_items_waits_for_every_halt_to_lift(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        week: float,
        five_hour: float,
    ) -> None:
        walled = _walled_end(starts, fake, session, project, week=1.0)
        _usage(session, week=week, five_hour=five_hour)
        _nudge(starts)
        assert _read(session, walled.id).nudge_owed_at is not None

        _usage(session, week=0.5, five_hour=0.1)
        _nudge(starts)

        assert _read(session, walled.id).state_code == SessionState.STARTING

    def test_the_stale_fallback_counts_the_window_reset_a_minute_past_its_reset(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        """F135.8; DB 266."""
        walled = _walled_end(starts, fake, session, project, week=1.0)
        _stale(session, week=1.0, reset_ago=timedelta(seconds=30))
        _nudge(starts)
        assert _read(session, walled.id).nudge_owed_at is not None

        _stale(session, week=1.0, reset_ago=timedelta(minutes=2))
        _nudge(starts)

        run = _read(session, walled.id)
        assert (run.state_code, run.nudge_owed_at) == (SessionState.STARTING, None)
        assert _turns(session, run.id)[-1].message == NUDGE

    @pytest.mark.parametrize("week", [1.0, 0.5], ids=["owed", "undecided"])
    def test_a_persons_resume_settles_it_and_no_nudge_follows(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        week: float,
    ) -> None:
        """DB 232: one continuation, never two."""
        walled = _walled_end(starts, fake, session, project, week=week)

        resumed = starts.resume(session, walled.id)

        assert resumed.nudge_owed_at is None
        assert resumed.state_code == (
            SessionState.HELD if week >= 0.9 else SessionState.STARTING
        )
        clear_after_commit_callbacks()
        _usage(session, week=1.0, five_hour=0.1)
        _usage(session, week=0.1, five_hour=0.1)
        _nudge(starts)
        assert [turn.message for turn in _turns(session, walled.id)] == [
            BRIEF,
            CONTINUE,
        ]

    def test_a_jobs_nudge_is_its_continuation_under_a_halt_too(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        session: DbSession,
        project: Project,
        environment: Environment,
    ) -> None:
        """No halt holds a job (F135); its Resume it has none (F26.3)."""
        job = _walled_job(container, session, project, environment, week=1.0)
        _nudge(starts)
        assert _read(session, job.id).state_code == SessionState.FAILED

        _usage(session, week=0.95, five_hour=0.8)
        _nudge(starts)

        run = _read(session, job.id)
        assert (run.state_code, run.nudge_owed_at) == (SessionState.STARTING, None)
        _, nudged = _turns(session, run.id)
        assert (nudged.message, run.controller_session, run.conversation_id) == (
            NUDGE,
            "pilot-job",
            "conv-job",
        )

    def test_a_jobs_nudge_waits_its_turn_behind_its_projects_jobs(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        session: DbSession,
        project: Project,
        environment: Environment,
    ) -> None:
        """F59.2: a job carried on takes its place in its project's queue."""
        job = _walled_job(container, session, project, environment, week=1.0)
        _job(container, session, project, environment, SessionState.RUNNING)
        _usage(session, week=0.5, five_hour=0.1)

        _nudge(starts)

        run = _read(session, job.id)
        assert (run.state_code, run.nudge_owed_at) == (SessionState.HELD, None)
        assert queued(session, [job.id]) == {job.id}

    def test_the_pause_holds_a_jobs_nudge_but_a_setups(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        session: DbSession,
        project: Project,
        environment: Environment,
        person: User,
    ) -> None:
        """The nudge goes as the gate lets the start: a setup through the
        pause, any other job not (F49, F141.3)."""
        setup = _walled_job(container, session, project, environment, week=1.0)
        fired = _walled_job(
            container,
            session,
            project,
            environment,
            week=1.0,
            trigger=WorkTrigger.WAIT_FIRED,
        )
        _transition(session, project, person, TransitionKind.PAUSED)
        _usage(session, week=0.5, five_hour=0.1)

        _nudge(starts)

        assert _read(session, setup.id).state_code == SessionState.STARTING
        assert _read(session, fired.id).state_code == SessionState.FAILED
        assert _read(session, fired.id).nudge_owed_at is not None


class TestQuotaWallTimer:
    """The nudges' tick asks for their loop while a wall's nudge goes, or
    while a wall a reading decided missed is still owed one."""

    def test_the_tick_asks_for_the_loop_once_a_reading_decides_or_lifts_it(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        asked = _nudges_asked(starts, monkeypatch)
        missed = _walled_end(starts, fake, session, project, week=0.5)
        starts.run_nudge_timer(session)
        assert asked == []

        _usage(session, week=0.51, five_hour=0.1)
        starts.run_nudge_timer(session)
        assert asked == [f"{START_JOB}:{NUDGE_KEY}"]

        _nudge(starts)
        assert _read(session, missed.id).nudge_owed_at is None
        asked.clear()
        starts.run_nudge_timer(session)
        assert asked == []


class TestQuotaWallLoop:
    """The wall from a process's start, on a database of its own: the wait
    for the deciding reading holds across a restart (V24)."""

    def test_a_wall_decided_while_no_process_ran_is_nudged_at_the_next_start(
        self,
        committed_app: Flask,
        committed_fake: _Recording,
        supervise: Supervise,
    ) -> None:
        container = committed_app.container
        starts, _, _, coordinator = _services(container, supervise)
        project_id = _committed_project(container)
        coordinator.fire_startup()
        work_id = _committed_work(starts, container, project_id)
        wait_until(
            lambda: _committed(container, work_id).state_code == SessionState.RUNNING,
            "the brief sent",
        )
        env_id = _committed_env(container, work_id)
        name = _committed(container, work_id).controller_session
        assert name is not None
        committed_fake.play(env_id, name, _naming("conv-1"))
        with scoped_session(container) as db:
            db.get_one(models.Session, work_id).conversation_id = "conv-1"
            _usage(db, week=0.5, five_hour=0.1)
        committed_fake.play(env_id, name, raw_turn("turn_wall"))
        committed_fake.finish(env_id, name, "error", LIMIT)
        wait_until(
            lambda: _committed(container, work_id).nudge_owed_at is not None,
            "the turn ended at the wall, its nudge owed",
        )
        coordinator.shutdown()
        with scoped_session(container) as db:
            _usage(db, week=1.0, five_hour=0.1)
            _usage(db, week=0.1, five_hour=0.1)

        starts, _, _, coordinator = _services(container, supervise)
        coordinator.fire_startup()

        wait_until(
            lambda: _committed(container, work_id).state_code == SessionState.RUNNING,
            "the nudge sent",
        )
        assert committed_fake.sent[-1] == NUDGE
        assert _committed(container, work_id).nudge_owed_at is None


class TestStartInAClosedProject:
    """Nothing of a finished or an archived project starts (F5.1, F128.1)."""

    @pytest.mark.parametrize(
        ("standing", "refusal"),
        [
            ({"state_code": ProjectState.FINISHED}, "its project is finished"),
            ({"archived": True}, "its project is archived"),
        ],
    )
    def test_a_work_start_is_refused(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        standing: dict[str, Any],
        refusal: str,
    ) -> None:
        for column, value in standing.items():
            setattr(project, column, value)
        session.flush()

        with pytest.raises(InvalidOperationException, match=refusal):
            _start_work(starts, session, project)

        assert session.scalars(select(Item).where(Item.kind_code == "work")).all() == []
        assert fake.calls == []


def _occupying(
    db: DbSession,
    project: Project,
    count: int,
    state: SessionState = SessionState.RUNNING,
    *,
    kind_code: str = "work",
) -> None:
    """`count` Sessions of the project's in `state`, as their rows have them:
    work items' take their slots running or starting."""
    db.add_all(
        models.Session(
            project_id=project.id,
            kind_code=kind_code,
            cwd=CWD,
            token_hash=uuid.uuid4().hex,
            state_code=state,
        )
        for _ in range(count)
    )
    db.flush()


@pytest.fixture
def slotted(
    container: ServiceContainer, fake: _Recording, supervise: Supervise
) -> SessionStartService:
    """The session starts with 2 slots across every project and 1 in each."""
    return _services(container, supervise, work_max=2, project_max=1)[0]


def _held_for(
    starts: SessionStartService, db: DbSession, work_id: uuid.UUID
) -> tuple[HeldReason | None, int | None]:
    status = work_status(
        db,
        [work_id],
        unreachable=False,
        halts=starts._halts,
        slots=starts._slots,
        estimates=ESTIMATES,
        uses=starts._uses(),
    )[work_id]
    return status.held_reason, status.held_running


class TestSlot:
    """The slot, the gate's fourth condition, for a work item's start alone
    (§13.4, §13.5; F143.4; DB 243; V04)."""

    def test_a_start_waits_for_a_slot_while_the_work_items_of_every_project_fill_it(
        self,
        slotted: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        _occupying(session, _project_named(session, person, "site"), 1)
        _occupying(
            session, _project_named(session, person, "shop"), 1, SessionState.STARTING
        )

        work = _start_work(slotted, session, project)

        run = _read(session, work.id)
        assert (run.state_code, run.environment_id) == (SessionState.HELD, None)
        assert _server(session, run.id) == []
        assert fake.calls == []
        assert _held_for(slotted, session, work.id) == (HeldReason.SLOT, 2)

    def test_a_start_waits_for_a_slot_while_its_projects_work_items_fill_it(
        self,
        slotted: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        _occupying(session, project, 1)

        held = _start_work(slotted, session, project)

        assert _read(session, held.id).state_code == SessionState.HELD
        assert _held_for(slotted, session, held.id) == (HeldReason.SLOT, 1)
        elsewhere = _start_work(
            slotted, session, _project_named(session, person, "site")
        )
        assert _read(session, elsewhere.id).state_code == SessionState.STARTING

    def test_a_chat_a_job_and_a_work_item_that_has_ended_take_no_slot(
        self,
        container: ServiceContainer,
        fake: _Recording,
        supervise: Supervise,
        session: DbSession,
        project: Project,
        environment: Environment,
    ) -> None:
        starts = _services(container, supervise, work_max=1, project_max=1)[0]
        _chat(session, project, environment, SessionState.RUNNING)
        _occupying(session, project, 1, kind_code="job")
        for state in (
            SessionState.HELD,
            SessionState.IDLE,
            SessionState.STOPPED,
            SessionState.FAILED,
        ):
            _occupying(session, project, 1, state)

        work = _start_work(starts, session, project)

        assert _read(session, work.id).state_code == SessionState.STARTING

    def test_the_pause_and_the_outage_come_before_the_slot(
        self,
        slotted: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        controller_outage: ControllerOutage,
    ) -> None:
        _occupying(session, project, 2)
        controller_outage.call_unanswered()

        work = _start_work(slotted, session, project)

        assert _read(session, work.id).state_code == SessionState.HELD
        status = work_status(
            session,
            [work.id],
            unreachable=True,
            halts=slotted._halts,
            slots=slotted._slots,
            estimates=ESTIMATES,
            uses=slotted._uses(),
        )[work.id]
        assert (status.held_reason, status.held_running) == (
            HeldReason.CONTROLLER_UNREACHABLE,
            None,
        )

    def test_a_resume_waits_for_a_slot(
        self,
        slotted: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        stopped = _stopped_item(slotted, fake, session, project, person)
        _occupying(session, project, 1)

        run = slotted.resume(session, stopped.id)
        clear_after_commit_callbacks()

        assert run.state_code == SessionState.HELD
        assert _held_for(slotted, session, run.id) == (HeldReason.SLOT, 1)

    def test_the_release_starts_the_oldest_held_work_items_whose_projects_have_room(
        self,
        slotted: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
        controller_outage: ControllerOutage,
    ) -> None:
        site = _project_named(session, person, "site")
        _occupying(session, project, 1)
        controller_outage.call_unanswered()
        full, first, second = (
            _held(slotted, session, held_in) for held_in in (project, site, site)
        )
        asked = datetime.now(UTC)
        for offset, work in enumerate((full, first, second)):
            _read(session, work.id).created_at = asked + timedelta(seconds=offset)
        session.flush()
        controller_outage.probe_answered()

        _release(slotted)

        # Its project has no room: it is passed over for the next.
        assert _read(session, full.id).state_code == SessionState.HELD
        assert _read(session, first.id).state_code == SessionState.STARTING
        # Then the slots of every project are taken.
        assert _read(session, second.id).state_code == SessionState.HELD
        assert _held_for(slotted, session, full.id) == (HeldReason.SLOT, 2)
        assert _held_for(slotted, session, second.id) == (HeldReason.SLOT, 2)

    def test_a_held_start_goes_on_once_a_work_items_end_frees_its_slot(
        self,
        container: ServiceContainer,
        fake: _Recording,
        supervise: Supervise,
        session: DbSession,
        project: Project,
    ) -> None:
        starts = _services(container, supervise, work_max=1, project_max=1)[0]
        running = _running(starts, session, project)
        waiting = _held(starts, session, project)
        _release(starts)
        assert _read(session, waiting.id).state_code == SessionState.HELD

        _turn_ends(starts, fake, running, "success")
        _release(starts)

        assert _read(session, waiting.id).state_code == SessionState.STARTING


class _Opened:
    """A listener of the slot's open event, counting its calls."""

    def __init__(self) -> None:
        self.calls = 0

    def __call__(self) -> None:
        self.calls += 1


def _opened(starts: SessionStartService) -> _Opened:
    opened = _Opened()
    starts._slots.subscribe(opened)
    return opened


class TestSlotOpens:
    """A work item's end opens the gate: its Stop and its failed start here,
    its turn's `result` and a stop made elsewhere at the relay (§13.5;
    F143.4; V04)."""

    @pytest.mark.parametrize("state", [SessionState.RUNNING, SessionState.STARTING])
    def test_a_stop_opens_the_slot_once_it_commits(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
        state: SessionState,
    ) -> None:
        run = (
            _running(starts, session, project)
            if state == SessionState.RUNNING
            else _start(starts, session, project)
        )
        clear_after_commit_callbacks()
        opened = _opened(starts)

        starts.stop(session, run.id, person)

        assert opened in after_commit_module._callbacks.get()

    def test_a_held_starts_stop_opens_none(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
        controller_outage: ControllerOutage,
    ) -> None:
        controller_outage.call_unanswered()
        held = _held(starts, session, project)
        opened = _opened(starts)

        starts.stop(session, held.id, person)

        assert opened not in after_commit_module._callbacks.get()

    def test_a_failed_start_opens_the_slot_once_it_commits(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        fake.not_whitelisted("example")
        run = _start(starts, session, project)
        opened = _opened(starts)

        _run(starts, run)

        _assert_failed(session, run.id)
        assert opened.calls == 1

    def test_a_start_a_resume_and_a_release_taking_a_slot_tell_it_once_they_commit(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
        controller_outage: ControllerOutage,
    ) -> None:
        stopped = _stopped_item(starts, fake, session, project, person)
        controller_outage.call_unanswered()
        held = _held(starts, session, project)
        controller_outage.probe_answered()
        clear_after_commit_callbacks()
        opened = _opened(starts)

        starts.start_work(
            session,
            project.id,
            REPO,
            title="Renaming",
            brief=BRIEF,
            message=BRIEF,
            cwd=CWD,
        )
        assert opened in after_commit_module._callbacks.get()
        clear_after_commit_callbacks()
        starts.resume(session, stopped.id)
        assert opened in after_commit_module._callbacks.get()
        clear_after_commit_callbacks()
        _release(starts)

        assert _read(session, held.id).state_code == SessionState.STARTING
        assert opened.calls == 1


def _release_asked(
    starts: SessionStartService, monkeypatch: pytest.MonkeyPatch
) -> list[str]:
    """The release's loop each time its supervisor is asked for it from now
    on."""
    asked: list[str] = []
    supervisor = starts._supervisor
    start_loop = supervisor.start_loop

    def recording(
        job: str, run: Any, key: str | int | None = None, *, again: bool = False
    ) -> bool:
        if (job, key) == (START_JOB, RELEASE_KEY):
            asked.append(f"{job}:{key}")
        return start_loop(job, run, key, again=again)

    monkeypatch.setattr(supervisor, "start_loop", recording)
    return asked


class TestHeldLines:
    """A held work item's line is told again whenever its reason or its
    slot's count may have moved, which the browsers hear of from nothing
    else: the outage's every turn and a slot taken or left ask for the
    release, which tells every work item it leaves held (V04)."""

    def test_an_item_the_outage_held_that_the_slot_keeps_held_hears_its_reason_move(
        self,
        container: ServiceContainer,
        fake: _Recording,
        supervise: Supervise,
        session: DbSession,
        project: Project,
        person: User,
        controller_outage: ControllerOutage,
        engine_events: list[EngineEvent],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        starts = _services(container, supervise, work_max=1, project_max=1)[0]
        _occupying(session, _project_named(session, person, "site"), 1)
        controller_outage.call_unanswered()
        held = _held(starts, session, project)
        clear_after_commit_callbacks()
        asked = _release_asked(starts, monkeypatch)
        heard = len(engine_events)

        controller_outage.probe_answered()
        _release(starts)

        assert asked == ["start:held"]
        assert _read(session, held.id).state_code == SessionState.HELD
        assert _held_for(starts, session, held.id) == (HeldReason.SLOT, 1)
        assert _moves(engine_events[heard:]) == [WorkMoved(project.id, held.id)]

    def test_an_item_the_slot_held_hears_the_outage_take_its_place(
        self,
        container: ServiceContainer,
        fake: _Recording,
        supervise: Supervise,
        session: DbSession,
        project: Project,
        person: User,
        controller_outage: ControllerOutage,
        engine_events: list[EngineEvent],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        starts = _services(container, supervise, work_max=1, project_max=1)[0]
        _occupying(session, _project_named(session, person, "site"), 1)
        held = _held(starts, session, project)
        clear_after_commit_callbacks()
        asked = _release_asked(starts, monkeypatch)
        heard = len(engine_events)

        controller_outage.call_unanswered()
        _release(starts)

        assert asked == ["start:held"]
        assert _read(session, held.id).state_code == SessionState.HELD
        status = work_status(
            session,
            [held.id],
            unreachable=True,
            halts=starts._halts,
            slots=starts._slots,
            estimates=ESTIMATES,
            uses=container.session_uses(),
        )
        assert status[held.id].held_reason == HeldReason.CONTROLLER_UNREACHABLE
        assert _moves(engine_events[heard:]) == [WorkMoved(project.id, held.id)]

    def test_an_item_its_projects_slot_holds_hears_the_count_of_every_project_fill(
        self,
        slotted: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
        engine_events: list[EngineEvent],
    ) -> None:
        _occupying(session, project, 1)
        held = _held(slotted, session, project)
        assert _held_for(slotted, session, held.id) == (HeldReason.SLOT, 1)
        clear_after_commit_callbacks()
        opened = _opened(slotted)
        heard = len(engine_events)

        site = _project_named(session, person, "site")
        slotted.start_work(
            session,
            site.id,
            REPO,
            title="Renaming",
            brief=BRIEF,
            message=BRIEF,
            cwd=CWD,
        )
        assert opened in after_commit_module._callbacks.get()
        clear_after_commit_callbacks()
        _release(slotted)

        assert _held_for(slotted, session, held.id) == (HeldReason.SLOT, 2)
        assert WorkMoved(project.id, held.id) in _moves(engine_events[heard:])

    def test_an_item_the_slot_keeps_held_hears_its_count_once_a_work_item_ends(
        self,
        container: ServiceContainer,
        fake: _Recording,
        supervise: Supervise,
        session: DbSession,
        project: Project,
        person: User,
        engine_events: list[EngineEvent],
    ) -> None:
        starts = _services(container, supervise, work_max=2, project_max=1)[0]
        _occupying(session, project, 1)
        running = _running(starts, session, _project_named(session, person, "site"))
        held = _held(starts, session, project)
        assert _held_for(starts, session, held.id) == (HeldReason.SLOT, 2)
        clear_after_commit_callbacks()
        heard = len(engine_events)

        _turn_ends(starts, fake, running, "success")
        _release(starts)

        assert _read(session, held.id).state_code == SessionState.HELD
        assert _held_for(starts, session, held.id) == (HeldReason.SLOT, 1)
        assert WorkMoved(project.id, held.id) in _moves(engine_events[heard:])


class TestSlotLoop:
    @pytest.fixture
    def loop_log(self) -> Iterator[LogWaiter]:
        with listening(SUPERVISOR_LOGGER, START_LOGGER) as waiter:
            yield waiter

    def test_a_work_item_waiting_for_a_slot_starts_once_a_running_one_ends(
        self,
        committed_app: Flask,
        committed_fake: _Recording,
        supervise: Supervise,
        loop_log: LogWaiter,
    ) -> None:
        container = committed_app.container
        starts, _, _, coordinator = _services(
            container, supervise, work_max=1, project_max=1
        )
        project_id = _committed_project(container)
        coordinator.fire_startup()
        first_id = _committed_work(starts, container, project_id)
        loop_log.wait_for(rf"Loop relay:{first_id} started")

        waiting_id = _committed_work(starts, container, project_id)

        assert _committed(container, waiting_id).state_code == SessionState.HELD
        first = _committed(container, first_id)
        assert first.environment_id is not None
        assert first.controller_session is not None
        committed_fake.finish(
            first.environment_id, first.controller_session, "success", "Done."
        )
        loop_log.wait_for(rf"Session {waiting_id} goes on from held")
        loop_log.wait_for(rf"Loop relay:{waiting_id} started")
        assert _committed(container, first_id).state_code == SessionState.IDLE


def _another_project(
    container: ServiceContainer, project_id: uuid.UUID, slug: str
) -> uuid.UUID:
    """A project of the same person's, committed."""
    with scoped_session(container) as db:
        project = Project(
            created_by_user_id=db.get_one(Project, project_id).created_by_user_id,
            state_code=ProjectState.OPEN,
            slug=slug,
        )
        db.add(project)
        db.flush()
        return project.id


OWN = "example-example-own"


def _committed_stopped(
    starts: SessionStartService, container: ServiceContainer, project_id: uuid.UUID
) -> uuid.UUID:
    """A work item stopped under its turn in an environment of Pilot's own,
    with its conversation to continue there, its rows committed: its Resume
    clears that environment's shutdown timer."""
    work_id = _committed_work(starts, container, project_id)
    now = datetime.now(UTC)
    with scoped_session(container) as db:
        db.add(
            Environment(
                id=OWN,
                name=SLUG,
                exempt=False,
                last_state="stopped",
                use_code=EnvironmentUse.POOL,
                server_created_at=now,
                repo=REPO,
            )
        )
        db.flush()
        run = db.get_one(models.Session, work_id)
        run.environment_id = OWN
        run.state_code = SessionState.STOPPED
        run.conversation_id = "conv-1"
        run.turn_ended_at = now
        (brief,) = _turns(db, work_id)
        brief.ended_at = now
    return work_id


def _committed_resume(
    starts: SessionStartService, container: ServiceContainer, run_id: uuid.UUID
) -> None:
    with scoped_session(container) as db:
        starts.resume(db, run_id)


def _seqs(container: ServiceContainer, ids: list[uuid.UUID]) -> list[int]:
    with scoped_session(container) as db:
        return sorted(db.scalars(select(Item.seq).where(Item.id.in_(ids))))


class TestLockOrder:
    """Every start, Resume and the release take their locks in one order, the
    slot counted under its own (P-45; V14). No loop of theirs runs: the
    supervisor never starts."""

    def test_a_resume_and_a_start_in_one_project_both_go_through(
        self,
        committed_app: Flask,
        committed_fake: _Recording,
        supervise: Supervise,
    ) -> None:
        container = committed_app.container
        starts, _, _, _ = _services(container, supervise)
        project_id = _committed_project(container)
        stopped_id = _committed_stopped(starts, container, project_id)
        holder = container.session_maker()()
        try:
            # The Resume waits on its Session's row with its project's locked,
            # and the start then waits on the Resume.
            holder.execute(
                text("SELECT id FROM sessions WHERE id = :id FOR UPDATE"),
                {"id": stopped_id},
            )
            resuming = in_thread(
                lambda: _committed_resume(starts, container, stopped_id)
            )
            wait_until(lambda: lock_waits(container) == 1, "the Resume waiting")
            starting = in_thread(lambda: _committed_work(starts, container, project_id))
            wait_until(lambda: lock_waits(container) == 2, "the start waiting")
            holder.rollback()
        finally:
            holder.close()

        resuming.result()
        placed_id = starting.result()
        assert _committed(container, stopped_id).state_code == SessionState.STARTING
        assert _committed(container, placed_id).state_code == SessionState.STARTING
        assert _seqs(container, [stopped_id, placed_id]) == [1, 2]

    @pytest.mark.parametrize("paused", [False, True])
    def test_no_take_gets_an_environment_a_placement_by_name_has_yet_to_commit(
        self,
        committed_app: Flask,
        committed_fake: _Recording,
        supervise: Supervise,
        paused: bool,
    ) -> None:
        # F86.9: the placed Session's row holds the Environment's against the
        # take, held at the gate or not, so no start by repository resets it.
        container = committed_app.container
        starts, _, pool, _ = _services(container, supervise)
        project_id = _committed_project(container)
        with scoped_session(container) as db:
            _free(db, committed_fake)
            db.get_one(Project, project_id).paused = paused
        placed, release = threading.Event(), threading.Event()

        def place() -> uuid.UUID:
            with scoped_session(container) as db:
                starts.named_environment(db, FREE)
                work_id = starts.start_work_in(
                    db,
                    project_id,
                    FREE,
                    title="Renaming",
                    brief=BRIEF,
                    message=BRIEF,
                    cwd=CWD,
                ).id
                clear_after_commit_callbacks()
                placed.set()
                assert release.wait(timeout=30)
                return work_id

        placing = in_thread(place)
        try:
            assert placed.wait(timeout=30)
            with scoped_session(container) as db:
                assert pool.take(db, REPO) is None
        finally:
            release.set()
        work_id = placing.result()

        with scoped_session(container) as db:
            assert pool.take(db, REPO) is None
        assert _committed(container, work_id).environment_id == FREE

    def test_two_starts_in_one_project_both_go_through(
        self,
        committed_app: Flask,
        committed_fake: _Recording,
        supervise: Supervise,
    ) -> None:
        container = committed_app.container
        starts, _, _, _ = _services(container, supervise)
        project_id = _committed_project(container)
        holder = container.session_maker()()
        try:
            # A Resume's lock on the project's row, which both starts wait on.
            holder.execute(
                text("SELECT id FROM projects WHERE id = :id FOR SHARE"),
                {"id": project_id},
            )
            first, second = (
                in_thread(lambda: _committed_work(starts, container, project_id))
                for _ in range(2)
            )
            wait_until(lambda: lock_waits(container) == 2, "both starts waiting")
            holder.rollback()
        finally:
            holder.close()

        ids = [first.result(), second.result()]
        for run_id in ids:
            assert _committed(container, run_id).state_code == SessionState.STARTING
        assert _seqs(container, ids) == [1, 2]

    def test_two_starts_never_both_take_the_last_slot(
        self,
        committed_app: Flask,
        committed_fake: _Recording,
        supervise: Supervise,
    ) -> None:
        container = committed_app.container
        starts, _, _, _ = _services(container, supervise, work_max=1, project_max=1)
        project_id = _committed_project(container)
        site_id = _another_project(container, project_id, "site")
        counted, proceed = threading.Event(), threading.Event()

        def first_start() -> uuid.UUID:
            with scoped_session(container) as db:
                run_id = starts.start_work(
                    db,
                    project_id,
                    REPO,
                    title="Renaming",
                    brief=BRIEF,
                    message=BRIEF,
                    cwd=CWD,
                ).id
                counted.set()
                assert proceed.wait(WAIT_SECONDS)
                return run_id

        first = in_thread(first_start)
        assert counted.wait(WAIT_SECONDS)
        # The first's Session is `starting`, uncommitted: the second, of
        # another project, waits on the slot until it commits.
        second = in_thread(lambda: _committed_work(starts, container, site_id))
        wait_until(lambda: lock_waits(container) == 1, "the second start waiting")
        proceed.set()

        first_id, second_id = first.result(), second.result()
        assert _committed(container, first_id).state_code == SessionState.STARTING
        assert _committed(container, second_id).state_code == SessionState.HELD
        with scoped_session(container) as db:
            assert _held_for(starts, db, second_id) == (HeldReason.SLOT, 1)

    @pytest.mark.parametrize("asked", ["start", "resume"])
    def test_a_start_and_a_resume_wait_for_a_finish_of_their_project(
        self,
        committed_app: Flask,
        committed_fake: _Recording,
        supervise: Supervise,
        asked: str,
    ) -> None:
        container = committed_app.container
        starts, _, _, _ = _services(container, supervise)
        project_id = _committed_project(container)
        stopped_id = _committed_stopped(starts, container, project_id)
        holder = container.session_maker()()
        try:
            # The lock a Finish or an Archive holds on the project's row.
            holder.execute(
                text("SELECT id FROM projects WHERE id = :id FOR NO KEY UPDATE"),
                {"id": project_id},
            )
            with (
                pytest.raises(OperationalError) as raised,
                scoped_session(container) as db,
            ):
                db.execute(text("SET LOCAL lock_timeout = '200ms'"))
                if asked == "start":
                    starts.start_work(
                        db,
                        project_id,
                        REPO,
                        title="Renaming",
                        brief=BRIEF,
                        message=BRIEF,
                        cwd=CWD,
                    )
                else:
                    starts.resume(db, stopped_id)
            holder.rollback()
        finally:
            holder.close()

        assert isinstance(raised.value.orig, LockNotAvailable)
        assert _committed(container, stopped_id).state_code == SessionState.STOPPED


class _Probing(_Recording):
    """The fake, trying every Project's row as each call it answers comes in,
    as another transaction would lock it: `locked` lists the calls that came
    while one was locked."""

    def __init__(self, container: ServiceContainer) -> None:
        super().__init__(keepalive_seconds=0.2)
        self._maker = container.session_maker()
        self.locked: list[str] = []

    def _respond(self, request: Request) -> Response:
        probe = self._maker()
        try:
            probe.execute(text("SELECT id FROM projects FOR UPDATE NOWAIT"))
        except OperationalError:
            self.locked.append(f"{request.method} {request.path}")
        finally:
            probe.rollback()
            probe.close()
        return super()._respond(request)


class TestNoCallUnderAProjectsLock:
    @pytest.mark.parametrize("free", [True, False])
    def test_a_start_makes_no_controller_call_while_a_projects_row_is_locked(
        self,
        committed_app: Flask,
        supervise: Supervise,
        free: bool,
    ) -> None:
        """P-45; V14: the take, the rename, the stop, the reset, the create and
        their waits, the headless session's create and the brief's send."""
        container = committed_app.container
        probing = _Probing(container)
        client_of(container, probing)
        try:
            starts, _, _, coordinator = _services(container, supervise)
            project_id = _committed_project(container)
            if free:
                with scoped_session(container) as db:
                    _free(db, probing)
            coordinator.fire_startup()

            with listening(SUPERVISOR_LOGGER) as loop_log:
                run_id = _committed_work(starts, container, project_id)
                loop_log.wait_for(rf"Loop relay:{run_id} started")
        finally:
            probing.close()

        assert (_committed_env(container, run_id) == FREE) is free
        assert any("/reset" in call for call in probing.calls) is free
        assert probing.locked == []


RUN_ENV = "camp-run"
CONVERSATION = "conv-run"
REFINEMENT = "/work/Example/docs/refinement.md"
SURVEY = "/work/Example/docs/survey.md"
REFINEMENT_TEXT = """# Two sites for the camp

```decision id=D1
options:
  - The lake
  - The hill
```
"""
SURVEY_TEXT = "# The survey\n\nNine of ten want the lake.\n"
CONTINUED = (
    "Your documents were answered and written back in place:"
    f" {REFINEMENT}, {SURVEY}. Read the answers and continue."
)


@pytest.fixture
def continues(
    container: ServiceContainer, starts: SessionStartService
) -> SessionStartService:
    """`starts`, the start the record's closes continue a run through."""
    container.session_start_service.override(providers.Object(starts))
    return starts


def _ended_run(
    db: DbSession,
    container: ServiceContainer,
    fake: _Recording,
    project: Project,
    plan_task_id: str | None = None,
    *,
    ended_at: datetime | None = None,
) -> models.Session:
    """A work item's run in an environment of Pilot's own, on the plan's task
    `plan_task_id` when given, stopped by its timer, its claim ended, its turn
    ended on its conversation, at `ended_at` when given, else now, and its
    work item done (decision 44)."""
    fake.add_environment(RUN_ENV, name=SLUG, repo=REPO, status="stopped")
    db.add(
        Environment(
            id=RUN_ENV,
            name=SLUG,
            exempt=False,
            last_state="stopped",
            last_seen_at=datetime.now(UTC) - timedelta(days=1),
            use_code=EnvironmentUse.POOL,
            server_created_at=datetime.now(UTC) - timedelta(days=1),
            repo=REPO,
        )
    )
    db.flush()
    run = models.Session(
        project_id=project.id,
        environment_id=RUN_ENV,
        kind_code="work",
        controller_session="pilot-run",
        conversation_id=CONVERSATION,
        cwd=CWD,
        agent="writer",
        model="opus",
        reasoning_effort="high",
        token_hash=uuid.uuid4().hex,
        state_code=SessionState.IDLE,
        turns=1,
    )
    db.add(run)
    db.flush()
    records = container.record_service()
    records.place_work(project, run, "Refining the camp", plan_task_id, repo=REPO)
    records.work_done(run.id, ended_at or datetime.now(UTC))
    return run


def _read_at_its_end(
    db: DbSession,
    container: ServiceContainer,
    fake: _Recording,
    project: Project,
    run: models.Session,
    path: str,
    text: str,
) -> Item:
    """A document the run wrote and registered, read at its end as written."""
    fake.put_file(RUN_ENV, path, text.encode())
    documents = container.document_service()
    item = documents.register(project, run, path).item
    documents.publish_read(db.get_one(Document, item.id), text, run.id)
    return item


def _answered_and_reviewed(
    db: DbSession,
    container: ServiceContainer,
    fake: _Recording,
    project: Project,
    person: User,
    plan_task_id: str | None = None,
) -> tuple[models.Session, Item, Item]:
    """A run's two documents closed, its decision answered and its survey
    reviewed last: the run, on the plan's task `plan_task_id` when given, and
    its documents."""
    run = _ended_run(db, container, fake, project, plan_task_id)
    refinement = _read_at_its_end(
        db, container, fake, project, run, REFINEMENT, REFINEMENT_TEXT
    )
    survey = _read_at_its_end(db, container, fake, project, run, SURVEY, SURVEY_TEXT)
    records = container.record_service()
    records.answer(db.get_one(Document, refinement.id), "D1", person, "The lake")
    records.reviewed(survey, person)
    clear_after_commit_callbacks()
    return run, refinement, survey


def _continuation(db: DbSession, run: models.Session) -> models.Session:
    """The Session of the work item that continues the run."""
    work = db.scalars(
        select(Work)
        .join(Item, Item.id == Work.trigger_item_id)
        .where(Item.created_by_session_id == run.id)
    ).one()
    return _read(db, work.id)


def _plan_task(project: Project, task_id: str) -> PlanTask:
    return PlanTask(
        project_id=project.id,
        task_id=task_id,
        position=1,
        title="The camp",
        status_code=TaskStatus.PENDING,
    )


def _document(db: DbSession, item: Item) -> Document:
    return db.get_one(Document, item.id, populate_existing=True)


def _put(path: str) -> str:
    return f"PUT /environments/{RUN_ENV}/file?path={quote(path, safe='')}"


def _a_folder_at(fake: _Recording, path: str) -> None:
    """The file at `path` made a folder: a write there is refused."""
    fake.remove_file(RUN_ENV, path)
    fake.put_file(RUN_ENV, f"{path}/notes.md", b"Notes.\n")


WRITE_BACK_WAIT = 0.2
"""The continuation tests' wait on a write-back the controller refuses for a
reason of its own."""
ITS_OWN = FakeControllerProblem(500, "something", "its own")


def _write_backs_waiting(
    container: ServiceContainer, supervise: Supervise, wait: float = WRITE_BACK_WAIT
) -> None:
    """The container's write-backs, which a continuation's start makes, a
    write the controller refuses for a reason of its own made again for
    `wait`, on a bus and a supervisor of their own."""
    supervisor, _ = supervise(container)
    container.write_back_service.override(
        providers.Object(
            WriteBackService(
                container=container,
                supervisor=supervisor,
                session_streams=container.session_stream_service(),
                engine_bus=EngineBus(),
                refusal_wait_seconds=wait,
                refusal_retry_seconds=0.01,
            )
        )
    )


def _puts(fake: _Recording) -> list[str]:
    return [call for call in _calls_on(fake, RUN_ENV) if call.startswith("PUT ")]


@pytest.mark.usefixtures("continues")
class TestContinueRun:
    """The close that leaves no document of a work item's ended run open
    places its continuation through the gate, in its transaction (decision
    44; F26.7; review 1; DB 240, 241; V09, V11, V12)."""

    def test_the_last_close_places_it_in_the_runs_environment_on_its_conversation(
        self,
        container: ServiceContainer,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        run, refinement, survey = _answered_and_reviewed(
            session, container, fake, project, person
        )

        continuation = _continuation(session, run)
        assert continuation.state_code == SessionState.STARTING
        assert (
            continuation.environment_id,
            continuation.conversation_id,
            continuation.controller_session,
            continuation.cwd,
            continuation.agent,
            continuation.model,
            continuation.reasoning_effort,
        ) == (RUN_ENV, CONVERSATION, None, CWD, "writer", "opus", "high")
        assert len(continuation.token_hash) == 64
        assert continuation.token_hash != run.token_hash
        (turn,) = _turns(session, continuation.id)
        assert (turn.seq, turn.message, turn.author_user_id, turn.ended_at) == (
            1,
            CONTINUED,
            None,
            None,
        )
        assert turn.cause_code is TurnCause.CONTINUATION
        work = session.get_one(Work, continuation.id)
        assert (work.trigger_item_id, work.trigger_code, work.repo) == (
            survey.id,
            None,
            REPO,
        )
        item = session.get_one(Item, continuation.id)
        assert (item.kind_code, item.title, item.seq) == (
            "work",
            "Refining the camp",
            survey.seq + 1,
        )
        # Its environment is the run's, never reset: started, not prepared.
        assert _server(session, continuation.id) == [(None, STARTING_ENV)]
        assert [refinement.consumed_session_id, survey.consumed_session_id] == [
            continuation.id,
            continuation.id,
        ]
        assert fake.calls == []

    def test_it_starts_with_no_steps_and_the_run_keeps_its_own(
        self,
        container: ServiceContainer,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        """F145.1: each work item a list of its own, a resume after Done
        starting with none."""
        run = _ended_run(session, container, fake, project)
        refinement = _read_at_its_end(
            session, container, fake, project, run, REFINEMENT, REFINEMENT_TEXT
        )
        done = datetime.now(UTC)
        session.add(
            ProgressStep(
                work_id=run.id,
                code="P1.code",
                label="P1 · code",
                position=1,
                state_code=ProgressState.DONE,
                started_at=done,
                ended_at=done,
            )
        )
        session.flush()

        container.record_service().answer(
            session.get_one(Document, refinement.id), "D1", person, "The lake"
        )

        continuation = _continuation(session, run)
        timeline = container.timeline_service()
        assert timeline.work(continuation.id).progress == []
        assert timeline.work(run.id).progress == [
            ProgressStepSchema(
                code="P1.code", label="P1 · code", state=ProgressState.DONE, why=None
            )
        ]

    def test_it_is_placed_on_the_runs_plan_task(
        self,
        container: ServiceContainer,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        session.add(_plan_task(project, "camp"))
        session.flush()

        run, _, _ = _answered_and_reviewed(
            session, container, fake, project, person, "camp"
        )

        continuation = _continuation(session, run)
        assert session.get_one(Item, continuation.id).plan_task_id == "camp"

    def test_a_task_removed_from_the_plan_since_places_it_on_none(
        self,
        container: ServiceContainer,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        task = _plan_task(project, "camp")
        session.add(task)
        session.flush()
        run = _ended_run(session, container, fake, project, "camp")
        refinement = _read_at_its_end(
            session, container, fake, project, run, REFINEMENT, REFINEMENT_TEXT
        )
        task.removed_at = datetime.now(UTC)
        task.position = None
        session.flush()

        container.record_service().answer(
            session.get_one(Document, refinement.id), "D1", person, "The lake"
        )

        continuation = _continuation(session, run)
        assert session.get_one(Item, continuation.id).plan_task_id is None

    @pytest.mark.parametrize(
        ("closed_by", "reason"),
        [
            ("pause", HeldReason.PAUSED),
            ("outage", HeldReason.CONTROLLER_UNREACHABLE),
            ("slot", HeldReason.SLOT),
        ],
    )
    def test_through_a_closed_gate_it_is_held_and_keeps_the_environment_bound(
        self,
        container: ServiceContainer,
        supervise: Supervise,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
        controller_outage: ControllerOutage,
        closed_by: str,
        reason: HeldReason,
    ) -> None:
        starts, _, pool, _ = _services(container, supervise, work_max=1)
        container.session_start_service.override(providers.Object(starts))
        if closed_by == "pause":
            project.paused = True
        elif closed_by == "outage":
            controller_outage.call_unanswered()
        else:
            # Another work item runs: the slot of one is full.
            session.add(
                models.Session(
                    project_id=project.id,
                    kind_code="work",
                    cwd=CWD,
                    token_hash=uuid.uuid4().hex,
                    state_code=SessionState.RUNNING,
                )
            )
        session.flush()

        run, _, _ = _answered_and_reviewed(session, container, fake, project, person)

        continuation = _continuation(session, run)
        assert continuation.state_code == SessionState.HELD
        assert continuation.environment_id == RUN_ENV
        assert _server(session, continuation.id) == []
        status = work_status(
            session,
            [continuation.id],
            unreachable=controller_outage.holds,
            halts=starts._halts,
            slots=starts._slots,
            estimates=ESTIMATES,
            uses=container.session_uses(),
        )[continuation.id]
        assert status.held_reason == reason
        # Bound by the held continuation from the close on (DB 240).
        assert pool.take(session, REPO) is None
        assert fake.calls == []


def _waiting_run(
    db: DbSession,
    container: ServiceContainer,
    fake: _Recording,
    project: Project,
    *,
    ended_at: datetime | None = None,
) -> tuple[models.Session, Item, Item]:
    """A work item's run whose turn ended on its conversation, at `ended_at`
    when given, and waits on its two documents, read at its end and open (DB
    345): the run, its refinement and its survey."""
    run = _ended_run(db, container, fake, project, ended_at=ended_at)
    refinement = _read_at_its_end(
        db, container, fake, project, run, REFINEMENT, REFINEMENT_TEXT
    )
    survey = _read_at_its_end(db, container, fake, project, run, SURVEY, SURVEY_TEXT)
    clear_after_commit_callbacks()
    return run, refinement, survey


def _later_run(
    db: DbSession,
    container: ServiceContainer,
    project: Project,
    run: models.Session,
) -> models.Session:
    """The clarification run of the pass after `run`'s turn, on its
    conversation, its own turn ended and its work item done (DB 254)."""
    pass_ = pass_after(db, container, project, run)
    container.record_service().work_done(pass_.id, datetime.now(UTC))
    later = models.Session(
        project_id=project.id,
        environment_id=run.environment_id,
        kind_code="work",
        conversation_id=run.conversation_id,
        cwd=CWD,
        agent="writer",
        token_hash=uuid.uuid4().hex,
        state_code=SessionState.IDLE,
        turns=1,
    )
    db.add(later)
    db.flush()
    records = container.record_service()
    records.place_work(project, later, "Clarify refinement.md", repo=REPO)
    db.add(ClarificationRun(id=later.id, pass_id=pass_.id))
    records.work_done(later.id, datetime.now(UTC))
    db.flush()
    return later


@pytest.mark.usefixtures("continues")
class TestCloseOfARunWaitingOnItsDocuments:
    """The close for good of a work item whose turn ended, the latest run of
    its conversation, while a document of that conversation is open (DB 345,
    347 to 349, 651; the requirements' D1, "Close on its line")."""

    def test_a_persons_close_takes_it_as_it_stands_and_makes_nothing_again(
        self,
        container: ServiceContainer,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        """DB 651: its done state is written anew at the close; its read, the
        job after its turn and its debrief's notice are its turn's end's, and
        the close makes none of them."""
        run, refinement, survey = _waiting_run(
            session,
            container,
            fake,
            project,
            ended_at=datetime.now(UTC) - timedelta(hours=1),
        )
        give_debrief(session, run)
        before = datetime.now(UTC)

        closed = container.session_start_service().close(session, run.id, person)

        item = session.get_one(Item, run.id)
        assert _done(session, run.id) == (True, "cancelled", person.id, None)
        assert item.done_at is not None
        assert item.done_at >= before.replace(microsecond=0)
        assert closed.state_code == SessionState.IDLE
        assert (refinement.done_at, survey.done_at) == (None, None)
        assert "_ReadStart" not in _callbacks()
        assert _jobs_after(session, run.id) == []
        assert session.get_one(Work, run.id).debrief_notice_id is None

    def test_pilots_close_takes_it_with_its_reason(
        self,
        container: ServiceContainer,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        run, _, _ = _waiting_run(session, container, fake, project)
        pilot = session.get_one(User, _pilot_id(session))

        container.session_start_service().close(session, run.id, pilot, reason=REASON)

        assert _done(session, run.id) == (True, "cancelled", pilot.id, REASON)
        assert _read(session, run.id).state_code == SessionState.IDLE

    def test_its_documents_answered_afterwards_continue_nothing(
        self,
        container: ServiceContainer,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        """DB 348, 651: no close of a document of its conversation continues
        it; each owes its write-back as any other."""
        run, refinement, survey = _waiting_run(session, container, fake, project)
        container.session_start_service().close(session, run.id, person)

        records = container.record_service()
        records.answer(_document(session, refinement), "D1", person, "The lake")
        records.reviewed(survey, person)

        assert (refinement.done_at is not None, survey.done_at is not None) == (
            True,
            True,
        )
        assert (
            session.scalars(
                select(Work).where(Work.trigger_item_id.in_([refinement.id, survey.id]))
            ).all()
            == []
        )
        assert (refinement.consumed_at, survey.consumed_at) == (None, None)

    def test_a_clarification_run_that_is_the_latest_takes_it_for_the_first_runs(
        self,
        container: ServiceContainer,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        """DB 345: the first run's documents keep its conversation waiting on
        the latest run, which takes the close; the first one's conversation
        has gone on."""
        run, refinement, survey = _waiting_run(session, container, fake, project)
        later = _later_run(session, container, project, run)
        starts = container.session_start_service()

        with pytest.raises(InvalidOperationException) as refused:
            starts.close(session, run.id, person)
        starts.close(session, later.id, person)

        assert refused.value.message == (
            "Cannot close Refining the camp because its conversation has gone on"
        )
        assert _done(session, later.id) == (True, "cancelled", person.id, None)
        records = container.record_service()
        records.answer(_document(session, refinement), "D1", person, "The lake")
        records.reviewed(survey, person)
        assert (
            session.scalars(
                select(Work).where(Work.trigger_item_id.in_([refinement.id, survey.id]))
            ).all()
            == []
        )

    def test_one_its_conversation_has_gone_on_from_is_refused(
        self,
        container: ServiceContainer,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        run, _, _ = _answered_and_reviewed(session, container, fake, project, person)
        continuation = _continuation(session, run)

        with pytest.raises(InvalidOperationException) as refused:
            container.session_start_service().close(session, run.id, person)

        assert refused.value.message == (
            "Cannot close Refining the camp because its conversation has gone on"
        )
        assert _done(session, run.id) == (True, "turn_ended", None, None)
        assert _read(session, continuation.id).state_code == SessionState.STARTING

    def test_one_of_an_archived_project_is_refused(
        self,
        container: ServiceContainer,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        run, _, _ = _waiting_run(session, container, fake, project)
        project.archived = True
        session.flush()

        with pytest.raises(InvalidOperationException) as refused:
            container.session_start_service().close(session, run.id, person)

        assert refused.value.message == (
            "Cannot close Refining the camp because its project is archived"
        )
        assert _done(session, run.id) == (True, "turn_ended", None, None)

    def test_one_closed_already_is_refused(
        self,
        container: ServiceContainer,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        run, _, _ = _waiting_run(session, container, fake, project)
        starts = container.session_start_service()
        starts.close(session, run.id, person)

        with pytest.raises(InvalidOperationException) as refused:
            starts.close(
                session,
                run.id,
                session.get_one(User, _pilot_id(session)),
                reason=REASON,
            )

        assert refused.value.message == (
            "Cannot close Refining the camp because it is closed for good"
        )
        assert _done(session, run.id) == (True, "cancelled", person.id, None)


@pytest.mark.usefixtures("continues")
class TestRunContinuation:
    """A continuation's start writes back what the documents it carries owe
    before it brings the run's environment up, never resets it, and sends its
    message on the run's conversation; a write-back the controller refused
    fails it, and its Resume tries again (F65.1, F89, F125; DB 241; V10,
    V11)."""

    def test_it_writes_the_documents_back_then_starts_the_environment_and_sends_its_message(
        self,
        starts: SessionStartService,
        container: ServiceContainer,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        run, refinement, survey = _answered_and_reviewed(
            session, container, fake, project, person
        )
        continuation = _continuation(session, run)

        _run(starts, continuation)

        assert _read(session, continuation.id).state_code == SessionState.RUNNING
        calls = _calls_on(fake, RUN_ENV)
        assert calls[:3] == [
            _put(REFINEMENT),
            _put(SURVEY),
            f"POST /environments/{RUN_ENV}/start",
        ]
        assert _verbs(fake, RUN_ENV) == ["start"]
        assert fake.environment(RUN_ENV).resets == 0
        written = fake.file_text(RUN_ENV, REFINEMENT)
        assert written is not None and "answer: The lake" in written
        assert fake.file_text(RUN_ENV, SURVEY) == SURVEY_TEXT
        assert _document(session, refinement).written_back_at is not None
        assert _document(session, survey).written_back_at is not None
        (body,) = fake.create_bodies
        assert (
            body["cwd"],
            body["resume"],
            body["agent"],
            body["model"],
            body["reasoningEffort"],
        ) == (CWD, CONVERSATION, "writer", "opus", "high")
        assert fake.sent == [CONTINUED]

    def test_a_write_back_the_controller_refuses_fails_the_start_with_its_reason(
        self,
        starts: SessionStartService,
        container: ServiceContainer,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        run, refinement, survey = _answered_and_reviewed(
            session, container, fake, project, person
        )
        _a_folder_at(fake, REFINEMENT)
        continuation = _continuation(session, run)

        _run(starts, continuation)

        (refused,) = [
            payload
            for _, payload in _server(session, run.id)
            if payload["type"] == WRITE_BACK_REFUSED
        ]
        assert refused["item"] == str(refinement.id)
        assert refused["reason"].startswith("the controller answered 409 not-a-file")
        reason = f"Cannot write {REFINEMENT} back because {refused['reason']}"
        _assert_failed(session, continuation.id, reason)
        assert _server(session, continuation.id)[-1] == (
            None,
            {"type": START_FAILED, "reason": reason},
        )
        assert _document(session, survey).written_back_at is not None
        assert _verbs(fake, RUN_ENV) == []
        assert fake.create_bodies == []
        assert fake.sent == []

    def test_one_the_write_backs_loop_met_refused_first_fails_it_too(
        self,
        starts: SessionStartService,
        container: ServiceContainer,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        run, refinement, _ = _answered_and_reviewed(
            session, container, fake, project, person
        )
        _a_folder_at(fake, REFINEMENT)
        container.write_back_service().write_back(
            (run.id,), LoopHandle(f"write-back:{run.id}")
        )
        assert _document(session, refinement).write_back_refused_at is not None
        fake.calls.clear()
        continuation = _continuation(session, run)

        _run(starts, continuation)

        failed = _assert_failed(session, continuation.id)
        assert failed.error is not None
        assert failed.error.startswith(
            f"Cannot write {REFINEMENT} back because the controller answered 409"
            " not-a-file"
        )
        assert _calls_on(fake, RUN_ENV) == []

    def test_its_resume_writes_it_again_and_sends_its_message_not_continue(
        self,
        starts: SessionStartService,
        container: ServiceContainer,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        run, refinement, _ = _answered_and_reviewed(
            session, container, fake, project, person
        )
        _a_folder_at(fake, REFINEMENT)
        continuation = _continuation(session, run)
        _run(starts, continuation)
        fake.remove_file(RUN_ENV, f"{REFINEMENT}/notes.md")

        resumed = starts.resume(session, continuation.id)

        assert resumed.state_code == SessionState.STARTING
        _, again = _turns(session, continuation.id)
        assert (again.seq, again.message) == (2, CONTINUED)
        assert _document(session, refinement).write_back_refused_at is None
        clear_after_commit_callbacks()
        fake.calls.clear()

        _run(starts, resumed)

        assert _read(session, continuation.id).state_code == SessionState.RUNNING
        assert _calls_on(fake, RUN_ENV)[:2] == [
            _put(REFINEMENT),
            f"POST /environments/{RUN_ENV}/start",
        ]
        written = fake.file_text(RUN_ENV, REFINEMENT)
        assert written is not None and "answer: The lake" in written
        assert fake.sent == [CONTINUED]

    def test_a_resume_once_its_message_went_out_sends_continue(
        self,
        starts: SessionStartService,
        container: ServiceContainer,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        run, _, _ = _answered_and_reviewed(session, container, fake, project, person)
        continuation = _continuation(session, run)
        _run(starts, continuation)
        clear_after_commit_callbacks()
        starts.stop(session, continuation.id, person)
        clear_after_commit_callbacks()
        _turn_ends(starts, fake, _read(session, continuation.id), "interrupted")

        starts.resume(session, continuation.id)

        assert [turn.message for turn in _turns(session, continuation.id)] == [
            CONTINUED,
            CONTINUE,
        ]

    def test_a_write_back_the_controller_does_not_answer_holds_the_start(
        self,
        starts: SessionStartService,
        container: ServiceContainer,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
        controller_outage: ControllerOutage,
    ) -> None:
        run, refinement, _ = _answered_and_reviewed(
            session, container, fake, project, person
        )
        continuation = _continuation(session, run)
        fake.outage()

        _run(starts, continuation)

        assert _read(session, continuation.id).state_code == SessionState.HELD
        assert controller_outage.holds
        assert _document(session, refinement).written_back_at is None
        assert fake.create_bodies == []

    @pytest.mark.parametrize(
        ("refuse", "reason"),
        [
            pytest.param(
                lambda fake: fake.set_status(RUN_ENV, "starting"),
                "the controller answered 409 conflict: the controller is building"
                " or removing the environment's /work",
                id="a-conflict",
            ),
            pytest.param(
                lambda fake: fake.unreadable(RUN_ENV),
                "the controller answered 503 environment-unreadable",
                id="unreadable",
            ),
            pytest.param(
                lambda fake: setattr(
                    fake,
                    "refuse_writes",
                    FakeControllerProblem(401, "unauthorized", "no token"),
                ),
                "the controller answered 401 unauthorized: no token",
                id="unauthenticated",
            ),
            pytest.param(
                lambda fake: setattr(
                    fake,
                    "refuse_writes",
                    FakeControllerProblem(422, "validation-error", "invalid"),
                ),
                "the controller answered 422 validation-error: invalid",
                id="invalid",
            ),
            pytest.param(
                lambda fake: setattr(fake, "refuse_writes", ITS_OWN),
                "the controller answered 500 something: its own",
                id="its-own",
            ),
        ],
    )
    def test_a_write_back_refused_for_the_controllers_own_reason_fails_it_once_its_wait_has_passed(
        self,
        starts: SessionStartService,
        container: ServiceContainer,
        supervise: Supervise,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
        refuse: Callable[[_Recording], object],
        reason: str,
    ) -> None:
        run, refinement, survey = _answered_and_reviewed(
            session, container, fake, project, person
        )
        _write_backs_waiting(container, supervise)
        continuation = _continuation(session, run)
        refuse(fake)

        _run(starts, continuation)

        assert len(_puts(fake)) > 2
        refused = [
            payload
            for _, payload in _server(session, run.id)
            if payload["type"] == WRITE_BACK_REFUSED
        ]
        assert [payload["item"] for payload in refused] == [
            str(refinement.id),
            str(survey.id),
        ]
        assert all(payload["reason"].startswith(reason) for payload in refused)
        assert _document(session, refinement).write_back_refused_at is not None
        _assert_failed(
            session,
            continuation.id,
            f"Cannot write {REFINEMENT} back because {refused[0]['reason']};"
            f" Cannot write {SURVEY} back because {refused[1]['reason']}",
        )
        assert _verbs(fake, RUN_ENV) == []
        assert fake.create_bodies == []
        assert fake.sent == []

    def test_its_documents_wait_side_by_side_not_one_after_another(
        self,
        starts: SessionStartService,
        container: ServiceContainer,
        supervise: Supervise,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        run, _, _ = _answered_and_reviewed(session, container, fake, project, person)
        _write_backs_waiting(container, supervise)
        continuation = _continuation(session, run)
        fake.refuse_writes = ITS_OWN

        _run(starts, continuation)

        # Each round makes both writes: their waits start in the first and
        # pass in the last, one wait for the continuation, not one per
        # document.
        puts = _puts(fake)
        rounds = len(puts) // 2
        assert rounds > 1
        assert puts == [_put(REFINEMENT), _put(SURVEY)] * rounds
        _assert_failed(session, continuation.id)

    def test_a_write_back_conflict_that_settles_within_its_wait_lands_and_it_goes_on(
        self,
        starts: SessionStartService,
        container: ServiceContainer,
        supervise: Supervise,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        run, refinement, survey = _answered_and_reviewed(
            session, container, fake, project, person
        )
        _write_backs_waiting(container, supervise, wait=5.0)
        continuation = _continuation(session, run)
        swapped = FakeControllerProblem(409, "conflict", "the path changed")
        fake.refuse_next_writes = [swapped, swapped]

        _run(starts, continuation)

        assert _read(session, continuation.id).state_code == SessionState.RUNNING
        assert _calls_on(fake, RUN_ENV)[:5] == [
            _put(REFINEMENT),
            _put(SURVEY),
            _put(REFINEMENT),
            _put(SURVEY),
            f"POST /environments/{RUN_ENV}/start",
        ]
        assert _document(session, refinement).written_back_at is not None
        assert _document(session, survey).written_back_at is not None
        assert [
            payload
            for _, payload in _server(session, run.id)
            if payload["type"] == WRITE_BACK_REFUSED
        ] == []
        assert fake.sent == [CONTINUED]

    def test_a_stop_during_its_wait_ends_it_with_nothing_brought_up(
        self,
        starts: SessionStartService,
        container: ServiceContainer,
        supervise: Supervise,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        run, refinement, _ = _answered_and_reviewed(
            session, container, fake, project, person
        )
        _write_backs_waiting(container, supervise, wait=5.0)
        continuation = _continuation(session, run)
        fake.refuse_writes = ITS_OWN

        def stopped(waits: int) -> None:
            starts.stop(session, continuation.id, person)
            clear_after_commit_callbacks()

        starts.run(
            continuation.id, RoundsHandle(f"{START_JOB}:{continuation.id}", stopped)
        )

        assert _read(session, continuation.id).state_code == SessionState.STOPPED
        assert _puts(fake) == [_put(REFINEMENT), _put(SURVEY)]
        refused = _document(session, refinement)
        assert (refused.written_back_at, refused.write_back_refused_at) == (None, None)
        assert _verbs(fake, RUN_ENV) == []
        assert fake.create_bodies == []


STORE_REPO = "/work/PilotProjects"
CAMP_FOLDER = "/work/Projects/camp"
CHATTING = "start the chat"
OTHER_STORE = "example-store-2"
"""A store `STORE_ENVIRONMENT_ID` names, the record naming none."""


def _store(fake: _Recording, status: EnvironmentStatus = "running") -> None:
    """The store's environment in the fleet, exempt, with no tree."""
    fake.add_environment(
        STORE_ENVIRONMENT_ID, name="PilotProjects", status=status, exempt=True
    )


def _store_tree(fake: _Recording, *, folder: bool = True) -> None:
    """The store repo's root on the store's tree, and the project's folder
    unless `folder` is false."""
    fake.put_file(STORE_ENVIRONMENT_ID, f"{STORE_REPO}/CLAUDE.md", b"# Pilot\n")
    if folder:
        fake.put_file(STORE_ENVIRONMENT_ID, f"{CAMP_FOLDER}/plan.json", b"{}")


def _brain(
    starts: SessionStartService, db: DbSession, project: Project
) -> models.Session:
    """A chat's rows as its caller writes them, its first Turn the brief, and
    its start through the gate."""
    run = models.Session(
        project_id=project.id,
        kind_code="chat",
        cwd=STORE_REPO,
        model="opus",
        reasoning_effort="xhigh",
        token_hash=uuid.uuid4().hex,
        state_code=SessionState.STARTING,
        turns=1,
        turn_started_at=datetime.now(UTC),
    )
    db.add(run)
    db.flush()
    db.add(
        models.Chat(
            id=run.id,
            project_id=project.id,
            session_kind_code="chat",
            kind_code="project",
        )
    )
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
    starts.start_brain(db, run, CHATTING)
    return _read(db, run.id)


def _env_entries(body: dict[str, Any]) -> dict[str, str]:
    return dict(entry.partition("=")[::2] for entry in body["env"])


class TestStartBrain:
    """A brain session's start through the gate (§13.4; F141.4, F141.5; DB
    229, 243; V25)."""

    def test_it_is_starting_in_no_environment_its_loop_run_once_this_commits(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        run = _brain(starts, session, project)

        assert run.state_code == SessionState.STARTING
        assert (run.environment_id, run.controller_session) == (None, None)
        assert "_LoopStart" in _callbacks()
        assert _server(session, run.id) == []
        assert fake.calls == []

    def test_while_the_controller_is_unreachable_it_is_held(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        controller_outage: ControllerOutage,
    ) -> None:
        controller_outage.call_unanswered()

        run = _brain(starts, session, project)

        assert run.state_code == SessionState.HELD
        assert "_HeldWritten" in _callbacks()
        assert "_LoopStart" not in _callbacks()

    def test_in_a_paused_project_it_is_not_held(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        project.paused = True
        session.flush()

        assert _brain(starts, session, project).state_code == SessionState.STARTING

    def test_it_takes_no_slot(
        self,
        slotted: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        _occupying(session, project, 2)

        assert _brain(slotted, session, project).state_code == SessionState.STARTING
        assert slotted._slots.filled(session, [project.id]) == {project.id: 2}

    @pytest.mark.parametrize(
        ("configured", "state", "refusal"),
        [
            (False, "running", "no controller is configured"),
            (True, GONE, NO_STORE),
        ],
    )
    def test_without_a_controller_or_a_store_it_is_refused(
        self,
        container: ServiceContainer,
        supervise: Supervise,
        fake: _Recording,
        session: DbSession,
        project: Project,
        store: Environment,
        configured: bool,
        state: str,
        refusal: str,
    ) -> None:
        store.last_state = state
        session.flush()
        starts = _services(container, supervise, controller_configured=configured)[0]

        with pytest.raises(
            InvalidOperationException, match=f"Cannot {CHATTING} because {refusal}"
        ):
            _brain(starts, session, project)


@pytest.fixture
def boxing(
    container: ServiceContainer, fake: _Recording, supervise: Supervise
) -> SessionStartService:
    """The session starts handing Pilot's server, their boxed creates made
    again every 0.05 s for 2 s."""
    starts = _services(container, supervise, mcp_url=MCP_URL)[0]
    starts._folder_wait, starts._folder_retry = 2.0, 0.05
    return starts


class TestRunBrain:
    """A brain session's start in the store, boxed (design 3 §12; TD §4.2;
    F50, F81, F125; R16; V02, V13, V16, V25)."""

    def test_it_takes_the_store_starts_it_and_sends_the_brief_from_a_boxed_create(
        self,
        boxing: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        _store(fake, "stopped")
        _store_tree(fake)
        run = _brain(boxing, session, project)

        _run(boxing, run)

        run = _read(session, run.id)
        assert run.environment_id == STORE_ENVIRONMENT_ID
        assert run.state_code == SessionState.RUNNING
        assert f"POST /environments/{STORE_ENVIRONMENT_ID}/start" in fake.calls
        store = _row(session, STORE_ENVIRONMENT_ID)
        assert store.exempt and store.server_started_at is not None
        assert store.stop_due_at is None
        (body,) = fake.create_bodies
        env = _env_entries(body)
        assert body == {
            "cwd": STORE_REPO,
            "model": "opus",
            "reasoningEffort": "xhigh",
            "env": [
                f"PILOT_PROJECT={CAMP_FOLDER}",
                f"PILOT_SESSION={run.id}",
                f"PILOT_TOKEN={env['PILOT_TOKEN']}",
                f"PILOT_MCP_URL={MCP_URL}/store",
            ],
            "mcpConfig": body["mcpConfig"],
            "sandboxReadOnlyCwd": True,
            "sandboxWritableDirs": [CAMP_FOLDER],
        }
        (entry,) = body["mcpConfig"]
        assert json.loads(entry)["mcpServers"]["pilot"]["url"] == f"{MCP_URL}/store"
        assert run.token_hash == token_hash(env["PILOT_TOKEN"])
        assert fake.sent == [BRIEF]
        assert _server(session, run.id) == [
            (None, {"type": STARTING, "text": "Starting PilotProjects…"}),
            (None, CREATING),
        ]

    def test_the_record_names_the_store_whatever_the_setting(
        self,
        container: ServiceContainer,
        supervise: Supervise,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        names_the_store(container, OTHER_STORE)
        starts = _services(container, supervise)[0]
        _store(fake)
        _store_tree(fake)

        run = _brain(starts, session, project)
        _run(starts, run)

        assert _read(session, run.id).environment_id == STORE_ENVIRONMENT_ID
        assert f"GET /environments/{OTHER_STORE}" not in fake.calls

    def test_while_the_record_names_none_it_takes_the_settings_store(
        self,
        container: ServiceContainer,
        supervise: Supervise,
        fake: _Recording,
        session: DbSession,
        project: Project,
        store: Environment,
    ) -> None:
        """F170.2: the hand-made store, before the switch."""
        store.last_state = GONE
        session.flush()
        names_the_store(container, OTHER_STORE)
        starts = _services(container, supervise)[0]
        fake.add_environment(
            OTHER_STORE, name="PilotProjects", status="running", exempt=True
        )
        fake.put_file(OTHER_STORE, f"{STORE_REPO}/CLAUDE.md", b"# Pilot\n")
        fake.put_file(OTHER_STORE, f"{CAMP_FOLDER}/plan.json", b"{}")

        run = _brain(starts, session, project)
        _run(starts, run)

        run = _read(session, run.id)
        assert (run.environment_id, run.state_code) == (
            OTHER_STORE,
            SessionState.RUNNING,
        )
        row = _row(session, OTHER_STORE)
        assert (row.use_code, row.exempt) == (None, True)

    def test_a_start_that_finds_no_store_left_fails(
        self,
        boxing: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        store: Environment,
    ) -> None:
        _store(fake)
        _store_tree(fake)
        run = _brain(boxing, session, project)
        store.last_state = GONE
        session.flush()

        _run(boxing, run)

        failed = _assert_failed(
            session,
            run.id,
            f"Cannot start the store because external service failed: {NO_STORE}",
        )
        assert failed.environment_id is None
        assert fake.calls == []

    def test_a_store_running_already_is_not_claimed(
        self,
        boxing: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        _store(fake)
        _store_tree(fake)

        _run(boxing, _brain(boxing, session, project))

        assert _row(session, STORE_ENVIRONMENT_ID).server_started_at is None
        assert fake.sent == [BRIEF]

    def test_a_422_while_its_folder_is_not_on_disk_is_made_again_until_it_is(
        self,
        boxing: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        _store(fake)
        _store_tree(fake, folder=False)

        def folder_written() -> None:
            fake.put_file(STORE_ENVIRONMENT_ID, f"{CAMP_FOLDER}/plan.json", b"{}")

        def refused_once() -> None:
            fake.during_create = folder_written

        fake.during_create = refused_once
        run = _brain(boxing, session, project)

        with listening(LOOP_LOGGER) as log:
            _run(boxing, run)

        assert len(fake.create_bodies) == 2
        assert _read(session, run.id).state_code == SessionState.RUNNING
        assert fake.sent == [BRIEF]
        assert log.matching(rf"Session {run.id} waits for its folder: .*422.*")

    def test_a_422_past_the_wait_fails_the_start_with_the_controllers_title(
        self,
        boxing: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        _store(fake)
        _store_tree(fake, folder=False)
        boxing._folder_wait = 0.2
        run = _brain(boxing, session, project)

        _run(boxing, run)

        run = _assert_failed(session, run.id)
        assert run.error is not None
        assert "422 validation-error" in run.error
        assert f'sandboxWritableDirs entry "{CAMP_FOLDER}" does not exist' in run.error
        assert len(fake.create_bodies) > 2
        assert _server(session, run.id)[-1] == (
            None,
            {"type": START_FAILED, "reason": run.error},
        )
        assert fake.sent == []

    def test_capability_unavailable_fails_the_start_at_once(
        self,
        boxing: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        _store(fake)
        _store_tree(fake)
        fake.no_sandbox_profile(STORE_ENVIRONMENT_ID)
        run = _brain(boxing, session, project)

        _run(boxing, run)

        run = _assert_failed(session, run.id)
        assert run.error is not None and "409 capability-unavailable" in run.error
        assert len(fake.create_bodies) == 1

    def test_a_loop_told_to_stop_while_it_waits_for_the_folder_leaves_it_starting(
        self,
        boxing: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        _store(fake)
        _store_tree(fake, folder=False)
        run = _brain(boxing, session, project)
        handle = LoopHandle(f"start:{run.id}")
        fake.during_create = handle._request_stop

        boxing.run(run.id, handle)

        run = _read(session, run.id)
        assert (run.state_code, run.controller_session) == (SessionState.STARTING, None)
        assert len(fake.create_bodies) == 1

    def test_a_store_the_controller_does_not_have_fails_the_start(
        self,
        boxing: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        run = _brain(boxing, session, project)

        _run(boxing, run)

        run = _assert_failed(session, run.id)
        assert run.error is not None and "404 not-found" in run.error
        assert run.environment_id is None

    def test_a_start_cut_once_it_took_the_store_goes_on_from_its_rows(
        self,
        boxing: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        """As a restart's reconcile runs it again (§8.2)."""
        _store(fake)
        _store_tree(fake)
        run = _brain(boxing, session, project)
        cut = LoopHandle(f"start:{run.id}")
        cut._request_stop()
        boxing.run(run.id, cut)
        run = _read(session, run.id)
        assert (run.environment_id, run.controller_session) == (
            STORE_ENVIRONMENT_ID,
            None,
        )

        _run(boxing, run)

        run = _read(session, run.id)
        assert run.state_code == SessionState.RUNNING
        assert len(fake.create_bodies) == 1
        assert fake.sent == [BRIEF]

    def test_a_held_chat_starts_once_the_gate_opens(
        self,
        boxing: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        controller_outage: ControllerOutage,
    ) -> None:
        _store(fake)
        _store_tree(fake)
        controller_outage.call_unanswered()
        run = _brain(boxing, session, project)
        clear_after_commit_callbacks()
        controller_outage.probe_answered()

        _release(boxing)

        run = _read(session, run.id)
        assert run.state_code == SessionState.STARTING
        _run(boxing, run)
        assert _read(session, run.id).state_code == SessionState.RUNNING
        assert fake.sent == [BRIEF]


def _pass(
    db: DbSession,
    container: ServiceContainer,
    project: Project,
    run: models.Session,
    *questions: tuple[Item, str, str],
) -> models.Session:
    """The job after the run's turn, the pre-ruling pass, its turn in flight
    having asked the writer `questions`: a document, its block's local id and
    the question each."""
    now = datetime.now(UTC)
    job = models.Session(
        project_id=project.id,
        kind_code="job",
        cwd="/work/PilotProjects",
        token_hash=uuid.uuid4().hex,
        state_code=SessionState.RUNNING,
        turns=1,
        turn_started_at=now,
    )
    db.add(job)
    db.flush()
    turn = Turn(
        session_id=job.id,
        seq=1,
        message="/pre-rule",
        started_at=now,
        cause_code=TurnCause.BRIEF,
    )
    db.add(turn)
    container.record_service().place_work(
        project,
        job,
        "Pre-ruling docs/2",
        trigger=WorkTrigger.WORKER_TURN_ENDED,
        trigger_item_id=run.id,
    )
    for document, local_id, question in questions:
        block = db.scalars(
            select(Block).where(
                Block.document_id == document.id, Block.local_id == local_id
            )
        ).one()
        db.add(WriterQuestion(turn_id=turn.id, block_id=block.id, question=question))
    db.flush()
    clear_after_commit_callbacks()
    return job


def _debrief_notices(db: DbSession, project: Project) -> list[Item]:
    """The project's debrief's notices."""
    db.expire_all()
    return list(
        db.scalars(
            select(Item).where(
                Item.project_id == project.id, Item.kind_code == "debrief_notice"
            )
        )
    )


def _clarifying(db: DbSession, asking: models.Session) -> models.Session:
    """The Session of the clarification run of the pass `asking`."""
    run_id = db.scalars(
        select(ClarificationRun.id).where(ClarificationRun.pass_id == asking.id)
    ).one()
    return _read(db, run_id)


def _released(db: DbSession, closed: Item) -> models.Session:
    """The Session of the work item whose run the close of `closed`
    continued."""
    return _read(
        db, db.scalars(select(Work.id).where(Work.trigger_item_id == closed.id)).one()
    )


def _held_reason(
    db: DbSession, starts: SessionStartService, run: models.Session
) -> HeldReason | None:
    """Why the held Session's line says the gate holds it."""
    return work_status(
        db,
        [run.id],
        unreachable=False,
        halts=starts._halts,
        slots=starts._slots,
        estimates=ESTIMATES,
        uses=starts._uses(),
    )[run.id].held_reason


def _probe(starts: SessionStartService, db: DbSession) -> models.Session:
    """A Session of the tests' own use, on no project, its rows as its caller
    writes them, its first Turn the brief, and its start through the gate."""
    run = models.Session(
        kind_code=PROBE_KIND,
        cwd=STORE_REPO,
        model="opus",
        reasoning_effort="xhigh",
        token_hash=uuid.uuid4().hex,
        state_code=SessionState.STARTING,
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
    starts.start_brain(db, run, CHATTING)
    return _read(db, run.id)


@pytest.mark.usefixtures("probe_use")
class TestStartOfAUseOnNoProject:
    """A use added as a module of its own, its answers naming no project, is
    started by the start loop as it asks it, with no change to the loop
    (design 7 decisions 1 and 7; F184.7)."""

    def test_it_takes_the_store_and_creates_with_its_columns_alone(
        self,
        boxing: SessionStartService,
        fake: _Recording,
        session: DbSession,
    ) -> None:
        _store(fake, "stopped")
        _store_tree(fake)
        run = _probe(boxing, session)

        _run(boxing, run)

        run = _read(session, run.id)
        assert (run.environment_id, run.state_code) == (
            STORE_ENVIRONMENT_ID,
            SessionState.RUNNING,
        )
        assert fake.create_bodies == [
            {"cwd": STORE_REPO, "model": "opus", "reasoningEffort": "xhigh"}
        ]
        assert fake.sent == [BRIEF]

    def test_held_in_a_paused_project_it_goes_on_unbriefed_at_the_release(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        controller_outage: ControllerOutage,
    ) -> None:
        project.paused = True
        session.flush()
        controller_outage.call_unanswered()
        run = _probe(starts, session)
        clear_after_commit_callbacks()
        assert run.state_code == SessionState.HELD
        controller_outage.probe_answered()

        _release(starts)

        assert _read(session, run.id).state_code == SessionState.STARTING
        assert [turn.message for turn in _turns(session, run.id)] == [BRIEF]

    def test_its_failed_start_hands_nothing_and_asks_for_nothing_after(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
    ) -> None:
        run = _probe(starts, session)
        clear_after_commit_callbacks()
        [brief] = _turns(session, run.id)

        starts._fail(session, run.id, brief.id, "refused", recorded=False)

        assert _read(session, run.id).state_code == SessionState.FAILED
        assert "_StartFailed" not in _callbacks()

    def test_its_start_tells_no_project(
        self,
        boxing: SessionStartService,
        fake: _Recording,
        session: DbSession,
        engine_events: list[EngineEvent],
    ) -> None:
        _store(fake, "stopped")
        _store_tree(fake)
        run = _probe(boxing, session)
        clear_after_commit_callbacks()

        _run(boxing, run)

        assert _read(session, run.id).state_code == SessionState.RUNNING
        assert [
            event
            for event in engine_events
            if isinstance(event, WorkMoved | ProjectChanged | TreeHashMoved)
        ] == []

    def test_its_failed_start_takes_no_projects_row(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
    ) -> None:
        run = _probe(starts, session)
        clear_after_commit_callbacks()
        [brief] = _turns(session, run.id)

        with sent(session) as statements:
            starts._fail(session, run.id, brief.id, "refused", recorded=False)

        assert row_locks(statements, "projects") == []


@pytest.mark.usefixtures("continues")
class TestClarify:
    """A pass that asked its writer places its clarification run on the run's
    conversation through the gate, and the run's continuation and it wait for
    each other's turn to end, in either order (DB decision 63; 183, 241,
    254)."""

    def test_it_is_placed_in_the_runs_environment_on_its_conversation_never_reset(
        self,
        container: ServiceContainer,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        session.add(_plan_task(project, "camp"))
        session.flush()
        run = _ended_run(session, container, fake, project, "camp")
        refinement = _read_at_its_end(
            session, container, fake, project, run, REFINEMENT, REFINEMENT_TEXT
        )
        asking = _pass(session, container, project, run, (refinement, "D1", "Which?"))

        container.clarification_service().pass_ended(asking)

        clarifying = _clarifying(session, asking)
        assert clarifying.state_code == SessionState.STARTING
        assert (
            clarifying.environment_id,
            clarifying.conversation_id,
            clarifying.controller_session,
            clarifying.cwd,
            clarifying.agent,
            clarifying.model,
            clarifying.reasoning_effort,
        ) == (RUN_ENV, CONVERSATION, None, CWD, "writer", "opus", "high")
        (turn,) = _turns(session, clarifying.id)
        assert turn.message == (
            f"Pilot asks about {REFINEMENT}:\n"
            "- D1: Which?\n"
            "\n"
            "Answer each under a heading per block id (`## D1`); register nothing,"
            " start nothing; then end your turn."
        )
        work = session.get_one(Work, clarifying.id)
        assert (work.trigger_item_id, work.trigger_code, work.repo) == (
            None,
            None,
            REPO,
        )
        item = session.get_one(Item, clarifying.id)
        assert (item.kind_code, item.title, item.plan_task_id, item.seq) == (
            "work",
            "Clarify refinement.md",
            "camp",
            session.get_one(Item, asking.id).seq + 1,
        )
        # Its environment is the run's, never reset: started, not prepared.
        assert _server(session, clarifying.id) == [(None, STARTING_ENV)]
        # The document stays as it was, its blocks the operator's.
        assert session.get_one(Item, refinement.id).done_at is None
        assert fake.calls == []

    def test_a_document_closed_while_it_runs_has_the_continuation_wait_for_its_turns_end(
        self,
        container: ServiceContainer,
        continues: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        run = _ended_run(session, container, fake, project)
        refinement = _read_at_its_end(
            session, container, fake, project, run, REFINEMENT, REFINEMENT_TEXT
        )
        asking = _pass(session, container, project, run, (refinement, "D1", "Which?"))
        container.clarification_service().pass_ended(asking)
        clarifying = _clarifying(session, asking)
        clarifying.state_code = SessionState.RUNNING
        session.flush()

        container.record_service().answer(
            session.get_one(Document, refinement.id), "D1", person, "The lake"
        )

        continuation = _released(session, refinement)
        assert continuation.state_code == SessionState.HELD
        assert continuation.conversation_id == CONVERSATION
        assert _held_reason(session, continues, continuation) is (
            HeldReason.CONVERSATION
        )
        assert continues.held(session, continuation) == Held(HeldReason.CONVERSATION)
        # The release loop, run on any slot's change, holds it while the run
        # still runs.
        _release(continues)
        assert _read(session, continuation.id).state_code == SessionState.HELD

        clarifying.state_code = SessionState.IDLE
        session.flush()
        _release(continues)

        assert _read(session, continuation.id).state_code == SessionState.STARTING

    def test_with_every_document_closed_while_the_pass_runs_it_waits_for_the_continuations_turn_end(
        self,
        container: ServiceContainer,
        continues: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        run = _ended_run(session, container, fake, project)
        refinement = _read_at_its_end(
            session, container, fake, project, run, REFINEMENT, REFINEMENT_TEXT
        )
        asking = _pass(session, container, project, run, (refinement, "D1", "Which?"))
        container.record_service().answer(
            session.get_one(Document, refinement.id), "D1", person, "The lake"
        )
        continuation = _released(session, refinement)
        assert continuation.state_code == SessionState.STARTING
        continuation.state_code = SessionState.RUNNING
        session.flush()

        container.clarification_service().pass_ended(asking)

        clarifying = _clarifying(session, asking)
        assert clarifying.state_code == SessionState.HELD
        assert _held_reason(session, continues, clarifying) is HeldReason.CONVERSATION
        # It holds the run's environment from its placement on (DB 240).
        assert clarifying.environment_id == RUN_ENV
        # The release loop, run on any slot's change, holds it while the
        # continuation still runs.
        _release(continues)
        assert _read(session, clarifying.id).state_code == SessionState.HELD

        continuation.state_code = SessionState.IDLE
        session.flush()
        _release(continues)

        assert _read(session, clarifying.id).state_code == SessionState.STARTING

    def test_a_resume_of_a_stopped_continuation_waits_for_it_too(
        self,
        container: ServiceContainer,
        continues: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        run = _ended_run(session, container, fake, project)
        refinement = _read_at_its_end(
            session, container, fake, project, run, REFINEMENT, REFINEMENT_TEXT
        )
        asking = _pass(session, container, project, run, (refinement, "D1", "Which?"))
        container.record_service().answer(
            session.get_one(Document, refinement.id), "D1", person, "The lake"
        )
        continuation = _released(session, refinement)
        continuation.state_code = SessionState.STOPPED
        for turn in _turns(session, continuation.id):
            turn.ended_at = datetime.now(UTC)
        session.flush()
        container.clarification_service().pass_ended(asking)
        _clarifying(session, asking).state_code = SessionState.RUNNING
        session.flush()

        resumed = continues.resume(session, continuation.id)

        assert resumed.state_code == SessionState.HELD
        assert _held_reason(session, continues, resumed) is HeldReason.CONVERSATION


@pytest.mark.usefixtures("continues")
class TestQuotaWallsPass:
    """A pass whose turn died at the quota wall puts its questions to the
    writer once, when the run its nudge continues ends, or when a reading
    decides the wall missed (DB 254; the ruling on a session dead at the
    wall; V25)."""

    def _walled_pass(
        self,
        container: ServiceContainer,
        fake: _Recording,
        db: DbSession,
        project: Project,
    ) -> models.Session:
        """The pass after a run's turn, which gave a debrief that completes,
        asking its writer, `failed` at the wall with its nudge owed, a
        reading at 0.5 the one at its end."""
        run = _ended_run(db, container, fake, project)
        give_debrief(db, run)
        refinement = _read_at_its_end(
            db, container, fake, project, run, REFINEMENT, REFINEMENT_TEXT
        )
        asking = _pass(db, container, project, run, (refinement, "D1", "Which?"))
        asking.conversation_id = "conv-pass"
        _streamed_wall(container, db, asking, "pilot-pass")
        _usage(db, week=0.5, five_hour=0.1)
        ended = datetime.now(UTC)
        _turns(db, asking.id)[0].ended_at = ended
        asking.state_code = SessionState.FAILED
        asking.turn_ended_at = asking.nudge_owed_at = ended
        db.flush()
        return asking

    def test_a_reading_that_decides_the_wall_missed_asks_the_writer_then(
        self,
        container: ServiceContainer,
        continues: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        """And places the debrief's notice of the run whose turn it took
        (DB 609), before the clarification run."""
        asking = self._walled_pass(container, fake, session, project)
        _nudge(continues)
        assert (
            session.scalars(
                select(ClarificationRun).where(ClarificationRun.pass_id == asking.id)
            ).all()
            == []
        )
        assert _debrief_notices(session, project) == []

        _usage(session, week=0.51, five_hour=0.1)
        _nudge(continues)

        assert _read(session, asking.id).nudge_owed_at is None
        clarifying = _clarifying(session, asking)
        assert clarifying.state_code == SessionState.STARTING
        [notice] = _debrief_notices(session, project)
        assert session.get_one(Item, clarifying.id).seq == notice.seq + 1

    @pytest.mark.parametrize(
        "standing",
        [{"state_code": ProjectState.FINISHED}, {"archived": True}],
        ids=["finished", "archived"],
    )
    def test_a_wall_missed_in_a_closed_project_asks_no_one_and_holds_no_nudge(
        self,
        container: ServiceContainer,
        continues: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        environment: Environment,
        person: User,
        standing: dict[str, Any],
    ) -> None:
        """Nothing of a closed project starts (F5.1, F128.1), its pass's
        clarification run with it, and the nudges owed elsewhere go on."""
        elsewhere = _walled_job(
            container,
            session,
            _project_named(session, person, "elsewhere"),
            environment,
            week=1.0,
        )
        asking = self._walled_pass(container, fake, session, project)
        for column, value in standing.items():
            setattr(project, column, value)
        _usage(session, week=0.51, five_hour=0.1)

        _nudge(continues)

        settled = _read(session, asking.id)
        assert (settled.state_code, settled.nudge_owed_at) == (
            SessionState.FAILED,
            None,
        )
        assert (
            session.scalars(
                select(ClarificationRun).where(ClarificationRun.pass_id == asking.id)
            ).all()
            == []
        )
        assert _debrief_notices(session, project) == []
        assert _read(session, elsewhere.id).state_code == SessionState.STARTING

    def test_a_continuation_that_fails_to_start_asks_the_writer_once_it_commits(
        self,
        container: ServiceContainer,
        continues: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        asking = self._walled_pass(container, fake, session, project)
        _usage(session, week=1.0, five_hour=0.1)
        _usage(session, week=0.1, five_hour=0.1)
        _nudge(continues)
        clear_after_commit_callbacks()
        nudged = _turns(session, asking.id)[-1]
        assert (_read(session, asking.id).state_code, nudged.message) == (
            SessionState.STARTING,
            NUDGE,
        )

        asked = session.scalars(select(Block).where(Block.local_id == "D1")).one()
        assert _handed_at(session, asked) is None

        continues._fail(session, asking.id, nudged.id, "refused", recorded=False)

        name, ends = _asked_at_commit(continues, "_StartFailed")
        assert name == f"{START_JOB}:{START_FAILED_KEY}:{asking.id}"
        # The failed pass leaves its document to the person, until its
        # questions go to the writer.
        assert _handed_at(session, asked) == _turns(session, asking.id)[-1].ended_at
        assert (
            session.scalars(
                select(ClarificationRun).where(ClarificationRun.pass_id == asking.id)
            ).all()
            == []
        )
        assert _debrief_notices(session, project) == []
        clear_after_commit_callbacks()
        ends(LoopHandle(name))
        assert _clarifying(session, asking).state_code == SessionState.STARTING
        assert _handed_at(session, asked) is None
        # The pass's end, with the debrief's notice of the run it followed.
        assert len(_debrief_notices(session, project)) == 1


def _asked_at_commit(starts: SessionStartService, kind: str) -> tuple[str, LoopRun]:
    """The loop the waiting callback of `kind` asks the start's supervisor
    for, as the commit runs it: its name and the run it hands over, not
    run."""
    [callback] = [
        callback
        for callback in after_commit_module._callbacks.get()
        if type(callback).__name__ == kind
    ]
    with pytest.MonkeyPatch.context() as patch:
        asked = loops_asked(starts._supervisor, patch)
        callback()
    [(name, run)] = asked.items()
    return name, run


class TestPassEndsOffItsTurnsEnd:
    """An end of a pass that is no turn's end, and that nothing of the
    server's retries, places the debrief's notice of the run it followed: its
    first turn's failed start, and a stop made elsewhere, each once its
    transaction has committed, on a loop of its own (F26.12; DB 609; decision
    85, "Every way the pass can end places the notice")."""

    def _starting_pass(
        self,
        container: ServiceContainer,
        fake: _Recording,
        db: DbSession,
        project: Project,
    ) -> tuple[models.Session, models.Session, Turn]:
        """A run whose debrief completes, done, and the pass after its turn,
        `starting` to send its brief, with that Turn."""
        run = _ended_run(db, container, fake, project)
        give_debrief(db, run)
        asking = _pass(db, container, project, run)
        asking.state_code = SessionState.STARTING
        db.flush()
        [brief] = _turns(db, asking.id)
        return run, asking, brief

    def test_a_first_turn_that_fails_to_start_places_it_once_the_failure_commits(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        run, asking, brief = self._starting_pass(container, fake, session, project)

        starts._fail(session, asking.id, brief.id, "refused", recorded=False)

        assert _read(session, asking.id).state_code == SessionState.FAILED
        name, ends = _asked_at_commit(starts, "_StartFailed")
        assert name == f"{START_JOB}:{START_FAILED_KEY}:{asking.id}"
        assert _debrief_notices(session, project) == []
        clear_after_commit_callbacks()
        ends(LoopHandle(name))
        [notice] = _debrief_notices(session, project)
        assert session.get_one(Work, run.id).debrief_notice_id == notice.id
        assert notice.seq == session.get_one(Item, asking.id).seq + 1
        # It asked nothing, and no clarification run follows it.
        assert (
            session.scalars(
                select(ClarificationRun).where(ClarificationRun.pass_id == asking.id)
            ).all()
            == []
        )

    def test_a_failed_starts_end_runs_on_a_loop_of_its_own_never_under_the_commit(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """A `scoped_session` opened by a callback of the commit would run
        that commit's callbacks again at its own, this one among them."""
        _, asking, brief = self._starting_pass(container, fake, session, project)
        asked = loops_asked(starts._supervisor, monkeypatch)
        clear_after_commit_callbacks()

        with scoped_session(container) as db:
            starts._fail(db, asking.id, brief.id, "refused", recorded=False)

        assert f"{START_JOB}:{START_FAILED_KEY}:{asking.id}" in asked
        assert _debrief_notices(session, project) == []

    def test_a_pass_stopped_elsewhere_has_it_placed_once_the_stop_commits(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        run = _ended_run(session, container, fake, project)
        give_debrief(session, run)
        asking = _pass(session, container, project, run)
        asked = loops_asked(starts._supervisor, monkeypatch)

        with scoped_session(container) as db:
            starts.pass_stopped(db, db.get_one(models.Session, asking.id))

        name = f"{START_JOB}:{PASS_STOPPED_KEY}:{asking.id}"
        assert list(asked) == [name]
        assert _debrief_notices(session, project) == []
        asked[name](LoopHandle(name))
        [notice] = _debrief_notices(session, project)
        assert session.get_one(Work, run.id).debrief_notice_id == notice.id
        # Once per Work (DB 607): a second run of the loop places no other.
        asked[name](LoopHandle(name))
        assert _debrief_notices(session, project) == [notice]

    def test_a_job_of_another_trigger_stopped_elsewhere_asks_for_no_placement(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        session: DbSession,
        project: Project,
        environment: Environment,
    ) -> None:
        setup = _job(container, session, project, environment, SessionState.STOPPED)
        clear_after_commit_callbacks()

        starts.pass_stopped(session, setup)

        assert "_PassStopped" not in _callbacks()

    @pytest.mark.parametrize(
        "standing",
        [{"state_code": ProjectState.FINISHED}, {"archived": True}],
        ids=["finished", "archived"],
    )
    def test_a_pass_stopped_in_a_project_closed_since_gets_none(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        standing: dict[str, Any],
    ) -> None:
        """DB 609: none in a project finished before the pass ended, nor in
        one archived, whose Bring back leaves the notice to a Retry's end."""
        run = _ended_run(session, container, fake, project)
        give_debrief(session, run)
        asking = _pass(session, container, project, run)
        for column, value in standing.items():
            setattr(project, column, value)
        session.flush()

        starts._pass_stopped(asking.id, LoopHandle("pass-stopped"))

        assert _debrief_notices(session, project) == []


def _fired_job(
    container: ServiceContainer,
    db: DbSession,
    project: Project,
    environment: Environment,
) -> models.Session:
    """A job a wait's firing placed, held at the gate in the store, its
    brief written: no setup, so the pause holds it."""
    job = _chat(db, project, environment, SessionState.HELD)
    job.kind_code = "job"
    db.flush()
    container.record_service().place_work(
        project, job, "Checking the forecast", trigger=WorkTrigger.WAIT_FIRED
    )
    return job


def _owed_job(
    container: ServiceContainer,
    db: DbSession,
    project: Project,
    environment: Environment,
) -> models.Session:
    """A job whose turn ended well while its project was paused, since
    resumed: `idle` on its conversation, its nudge owed (F141.3)."""
    job = _job(container, db, project, environment, SessionState.IDLE)
    job.conversation_id = "conv-job"
    ended = datetime.now(UTC)
    _turns(db, job.id)[0].ended_at = ended
    job.turn_ended_at = job.nudge_owed_at = ended
    db.flush()
    clear_after_commit_callbacks()
    return job


class TestUnderTheStoresUpdate:
    """While a Store Update is unlifted the gate holds a job's and a Chat's
    start, on every path a start passes, and never a work item's (design 5
    D3; F144.2; DB 282)."""

    def test_a_chats_start_is_held_for_it_and_goes_on_once_it_is_lifted(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        update = hold(session)

        chat = _brain(starts, session, project)

        assert chat.state_code == SessionState.HELD
        assert starts.held(session, chat) == Held(HeldReason.STORE_UPDATE)
        clear_after_commit_callbacks()
        _release(starts)
        assert _read(session, chat.id).state_code == SessionState.HELD

        lift(session, update)
        _release(starts)

        assert _read(session, chat.id).state_code == SessionState.STARTING
        assert fake.calls == []

    def test_a_held_jobs_release_keeps_it_held_its_line_saying_why_until_the_lift(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        environment: Environment,
        controller_outage: ControllerOutage,
    ) -> None:
        job = _job(container, session, project, environment, SessionState.HELD)
        update = hold(session)

        _release(starts)

        assert _read(session, job.id).state_code == SessionState.HELD
        assert _held_reason(session, starts, job) is HeldReason.STORE_UPDATE
        lift(session, update)
        _release(starts)
        assert _read(session, job.id).state_code == SessionState.STARTING

    def test_it_comes_after_the_pause_and_before_the_outage(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
        environment: Environment,
        controller_outage: ControllerOutage,
    ) -> None:
        job = _fired_job(container, session, project, environment)
        _transition(session, project, person, TransitionKind.PAUSED)
        controller_outage.call_unanswered()
        update = hold(session)

        assert starts.held(session, job) == Held(HeldReason.PAUSED)
        assert _held_reason(session, starts, job) is HeldReason.PAUSED
        _transition(session, project, person, TransitionKind.RESUMED)
        assert starts.held(session, job) == Held(HeldReason.STORE_UPDATE)
        assert _held_reason(session, starts, job) is HeldReason.STORE_UPDATE
        lift(session, update)
        assert starts.held(session, job) == Held(HeldReason.CONTROLLER_UNREACHABLE)

    def test_the_setup_goes_through_the_pause_and_not_through_it(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
        environment: Environment,
    ) -> None:
        setup = _job(container, session, project, environment, SessionState.HELD)
        _transition(session, project, person, TransitionKind.PAUSED)
        hold(session)

        assert starts.held(session, setup) == Held(HeldReason.STORE_UPDATE)

    def test_a_jobs_nudge_at_the_quota_wall_waits_for_the_lift(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        session: DbSession,
        project: Project,
        environment: Environment,
    ) -> None:
        job = _walled_job(container, session, project, environment, week=1.0)
        update = hold(session)
        _usage(session, week=0.5, five_hour=0.1)

        _nudge(starts)

        run = _read(session, job.id)
        assert run.state_code == SessionState.FAILED
        assert run.nudge_owed_at is not None
        lift(session, update)
        _nudge(starts)
        run = _read(session, job.id)
        assert (run.state_code, run.nudge_owed_at) == (SessionState.STARTING, None)

    def test_a_jobs_owed_nudge_waits_for_the_lift_its_line_and_its_tick_saying_so(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        session: DbSession,
        project: Project,
        environment: Environment,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        job = _owed_job(container, session, project, environment)
        update = hold(session)
        asked = _nudges_asked(starts, monkeypatch)

        starts.run_nudge_timer(session)
        _nudge(starts)

        assert asked == []
        run = _read(session, job.id)
        assert (run.state_code, run.nudge_owed_at) == (
            SessionState.IDLE,
            job.turn_ended_at,
        )
        # The timeline's read of an idle Session whose nudge is owed.
        assert _held_reason(session, starts, job) is HeldReason.STORE_UPDATE
        lift(session, update)
        assert _held_reason(session, starts, job) is None
        starts.run_nudge_timer(session)
        assert asked == [f"{START_JOB}:{NUDGE_KEY}"]
        _nudge(starts)
        run = _read(session, job.id)
        assert (run.state_code, run.nudge_owed_at) == (SessionState.STARTING, None)

    def test_a_work_items_start_and_resume_go_on(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        stopped = _stopped_item(starts, fake, session, project, person)
        hold(session)

        started = _start(starts, session, project)
        resumed = starts.resume(session, stopped.id)

        assert started.state_code == SessionState.STARTING
        assert resumed.state_code == SessionState.STARTING

    def test_a_work_items_nudge_goes_on(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        halted = _halted_end(starts, fake, session, project)
        hold(session)
        _usage(session, week=0.5, five_hour=0.1)

        _nudge(starts)

        run = _read(session, halted.id)
        assert (run.state_code, run.nudge_owed_at) == (SessionState.STARTING, None)

    def test_a_runs_continuation_and_its_clarification_run_go_on(
        self,
        container: ServiceContainer,
        continues: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        run = _ended_run(session, container, fake, project)
        refinement = _read_at_its_end(
            session, container, fake, project, run, REFINEMENT, REFINEMENT_TEXT
        )
        asking = _pass(session, container, project, run, (refinement, "D1", "Which?"))
        hold(session)

        container.clarification_service().pass_ended(asking)

        clarifying = _clarifying(session, asking)
        assert clarifying.state_code == SessionState.STARTING
        clarifying.state_code = SessionState.IDLE
        session.flush()
        container.record_service().answer(
            session.get_one(Document, refinement.id), "D1", person, "The lake"
        )
        assert _released(session, refinement).state_code == SessionState.STARTING


class TestStopForUpdate:
    """The store's update's stops: every job's, Chat's and Conversation's
    Session running or starting, by Pilot, as a Stop stops one, a held one
    left held and a Chat and a Conversation left open (design 5 D4; F144.3;
    DB 279, 280)."""

    def test_it_names_the_running_and_starting_jobs_and_chats_in_created_at_order(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        session: DbSession,
        project: Project,
        environment: Environment,
    ) -> None:
        running_chat = _chat(session, project, environment, SessionState.RUNNING)
        starting_job = _job(
            container, session, project, environment, SessionState.STARTING
        )
        for state in (
            SessionState.HELD,
            SessionState.IDLE,
            SessionState.STOPPED,
            SessionState.FAILED,
        ):
            _job(container, session, project, environment, state)
        _running(starts, session, project)
        # One transaction's rows share its `now()`: the later one's made later.
        running_chat.created_at = datetime.now(UTC) - timedelta(minutes=2)
        starting_job.created_at = datetime.now(UTC) - timedelta(minutes=1)
        session.flush()

        assert starts.stoppable_for_update(session) == [
            running_chat.id,
            starting_job.id,
        ]

    def test_a_running_chat_is_stopped_by_pilot_its_turn_left_to_its_relay(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        run = _chat_in_flight(container, session, project, person, SessionState.RUNNING)
        before = datetime.now(UTC)

        starts.stop_for_update(session, run.id)

        stopped = _read(session, run.id)
        assert (
            stopped.state_code,
            stopped.stopped_by_user_id,
            stopped.current_line,
            stopped.turn_ended_at,
        ) == (SessionState.STOPPED, _pilot_id(session), None, None)
        assert stopped.stopped_at is not None and stopped.stopped_at >= before
        (turn,) = _turns(session, run.id)
        assert turn.ended_at is None
        # The interrupt runs once the stop commits; the chat stays open.
        assert "_InterruptStart" in _callbacks()
        assert session.get_one(models.Chat, run.id).closed_at is None
        clear_after_commit_callbacks()

    @pytest.mark.parametrize("state", [SessionState.RUNNING, SessionState.STARTING])
    def test_a_conversation_running_or_starting_is_named_and_stopped_by_pilot_and_stays_open(
        self,
        starts: SessionStartService,
        session: DbSession,
        project: Project,
        environment: Environment,
        state: SessionState,
    ) -> None:
        """DB 335."""
        run = _chat(session, project, environment, state)
        run.kind_code = "conversation"
        session.flush()
        session.add(
            Conversation(
                id=run.id,
                project_id=project.id,
                session_kind_code="conversation",
                caller_environment_id=environment.id,
            )
        )
        held = _chat(session, project, environment, SessionState.HELD)
        held.kind_code = "conversation"
        session.flush()

        assert starts.stoppable_for_update(session) == [run.id]
        starts.stop_for_update(session, run.id)
        starts.stop_for_update(session, held.id)

        stopped = _read(session, run.id)
        assert (stopped.state_code, stopped.stopped_by_user_id) == (
            SessionState.STOPPED,
            _pilot_id(session),
        )
        assert ("_InterruptStart" in _callbacks()) == (state is SessionState.RUNNING)
        assert session.get_one(Conversation, run.id).closed_at is None
        assert _read(session, held.id).state_code == SessionState.HELD
        clear_after_commit_callbacks()

    def test_a_starting_job_ends_its_turn_unsent(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        session: DbSession,
        project: Project,
        environment: Environment,
        engine_events: list[EngineEvent],
    ) -> None:
        job = _job(container, session, project, environment, SessionState.STARTING)
        engine_events.clear()

        with scoped_session(container) as db:
            starts.stop_for_update(db, job.id)

        stopped = _read(session, job.id)
        (brief,) = _turns(session, job.id)
        assert (stopped.state_code, stopped.stopped_by_user_id) == (
            SessionState.STOPPED,
            _pilot_id(session),
        )
        assert brief.ended_at == stopped.stopped_at == stopped.turn_ended_at
        assert stopped.nudge_owed_at is None
        moves = _moves(engine_events)
        assert len(moves) == 2
        assert WorkMoved(project.id, job.id) in moves
        assert ProjectChanged(project.id) in moves

    @pytest.mark.parametrize(
        "state", [SessionState.HELD, SessionState.IDLE, SessionState.STOPPED]
    )
    def test_a_job_neither_running_nor_starting_is_left_as_it_is(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        session: DbSession,
        project: Project,
        environment: Environment,
        state: SessionState,
    ) -> None:
        """Read under its lock: a held job goes on at the lift, and one that
        ended or was stopped since it was named is not stopped again."""
        job = _job(container, session, project, environment, state)

        starts.stop_for_update(session, job.id)

        after = _read(session, job.id)
        assert (after.state_code, after.stopped_by_user_id) == (state, None)

    def test_a_running_work_item_is_never_stopped_by_it(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        run = _running(starts, session, project)

        starts.stop_for_update(session, run.id)

        after = _read(session, run.id)
        assert (after.state_code, after.stopped_at) == (SessionState.RUNNING, None)

    @pytest.mark.parametrize("where", ELSEWHERE)
    @pytest.mark.parametrize("kind", ["job", "chat", "conversation"])
    @pytest.mark.parametrize("state", [SessionState.RUNNING, SessionState.STARTING])
    def test_one_in_a_store_the_record_does_not_name_is_named_and_stopped(
        self,
        container: ServiceContainer,
        supervise: Supervise,
        fake: _Recording,
        session: DbSession,
        project: Project,
        where: str,
        kind: str,
        state: SessionState,
    ) -> None:
        """The store is every Environment that is or was it (DB decision
        96): the hand-made one, and one the record named and lost; a work
        item, in an environment of its own, is not."""
        store = session.get_one(Environment, store_elsewhere(container, session, where))
        starts = _services(container, supervise)[0]
        if kind == "job":
            run = _job(container, session, project, store, state)
        else:
            run = _chat(session, project, store, state)
        if kind == "conversation":
            run.kind_code = "conversation"
            session.flush()
            session.add(
                Conversation(
                    id=run.id,
                    project_id=project.id,
                    session_kind_code="conversation",
                    caller_environment_id=store.id,
                )
            )
        work = _running(starts, session, project)

        assert starts.stoppable_for_update(session) == [run.id]
        starts.stop_for_update(session, run.id)
        starts.stop_for_update(session, work.id)

        stopped = _read(session, run.id)
        assert (stopped.state_code, stopped.stopped_by_user_id) == (
            SessionState.STOPPED,
            _pilot_id(session),
        )
        assert _read(session, work.id).state_code == SessionState.RUNNING
        clear_after_commit_callbacks()


@pytest.mark.usefixtures("person")
class TestTakeOver:
    """A person's Stop and take over of the Works that make a document
    Pilot's, a job's among them (F28.9, F26.3; DB 294)."""

    @pytest.fixture
    def camp(self, container: ServiceContainer, session: DbSession) -> Camp:
        return Camp(container, session)

    def _pass(self, camp: Camp, state: SessionState) -> models.Session:
        run = camp.worker()
        camp.registered(run, "# Where?\n\n```question id=Q1\n```\n")
        camp.ended(run)
        return camp.job_after(run, state)

    def test_a_running_job_is_stopped_by_the_person_its_turn_left_to_its_relay(
        self, starts: SessionStartService, camp: Camp, person: User
    ) -> None:
        job = self._pass(camp, SessionState.RUNNING)
        before = datetime.now(UTC)

        starts.take_over(camp.session, [job.id], person)

        assert job.state_code == SessionState.STOPPED
        assert job.stopped_by_user_id == person.id
        assert job.stopped_at is not None and job.stopped_at >= before
        assert "_InterruptStart" in _callbacks()

    def test_a_job_queued_at_the_gate_is_stopped_before_its_brief(
        self, starts: SessionStartService, camp: Camp, person: User
    ) -> None:
        job = self._pass(camp, SessionState.HELD)

        starts.take_over(camp.session, [job.id], person)

        assert (job.state_code, job.stopped_by_user_id) == (
            SessionState.STOPPED,
            person.id,
        )
        assert "_InterruptStart" not in _callbacks()

    def test_a_work_item_idle_on_its_nudge_is_stopped_its_nudge_owed_no_more(
        self, starts: SessionStartService, camp: Camp, person: User
    ) -> None:
        run = camp.worker(SessionState.IDLE)
        run.nudge_owed_at = run.turn_ended_at = AT
        camp.session.flush()

        starts.take_over(camp.session, [run.id], person)

        assert (run.state_code, run.stopped_by_user_id, run.nudge_owed_at) == (
            SessionState.STOPPED,
            person.id,
            None,
        )
        assert run.turn_ended_at == AT

    def test_one_the_hard_stop_stopped_is_the_persons_stop_its_nudge_owed_no_more(
        self, starts: SessionStartService, camp: Camp, person: User
    ) -> None:
        run = camp.worker()
        camp.stopped(run, by=camp.pilot())
        run.nudge_owed_at = AT
        camp.session.flush()
        before = datetime.now(UTC)

        starts.take_over(camp.session, [run.id], person)

        assert (run.state_code, run.stopped_by_user_id, run.nudge_owed_at) == (
            SessionState.STOPPED,
            person.id,
            None,
        )
        assert run.stopped_at is not None and run.stopped_at >= before

    def test_a_job_the_unlifted_update_stopped_is_one_its_lift_retries_no_more(
        self, starts: SessionStartService, camp: Camp, person: User
    ) -> None:
        update = StoreUpdate(act_code=StoreUpdateAct.RESET, made_at=AT)
        camp.session.add(update)
        job = self._pass(camp, SessionState.RUNNING)
        camp.stopped(job, by=camp.pilot())
        job.stopped_at = datetime.now(UTC)
        camp.session.flush()
        stopped_for_it = select(models.Session.id).where(
            stopped_by(update), models.Session.id == job.id
        )
        assert camp.session.scalar(stopped_for_it) == job.id

        starts.take_over(camp.session, [job.id], person)

        assert (job.state_code, job.stopped_by_user_id) == (
            SessionState.STOPPED,
            person.id,
        )
        assert camp.session.scalar(stopped_for_it) is None

    def test_one_failed_at_the_quota_wall_stays_failed_its_nudge_owed_no_more(
        self, starts: SessionStartService, camp: Camp, person: User
    ) -> None:
        job = self._pass(camp, SessionState.FAILED)
        job.nudge_owed_at = AT
        camp.session.flush()

        starts.take_over(camp.session, [job.id], person)

        assert (job.state_code, job.stopped_by_user_id, job.nudge_owed_at) == (
            SessionState.FAILED,
            None,
            None,
        )

    @pytest.mark.parametrize(
        "found", ["running", "held", "walled", "stopped for the store's update"]
    )
    def test_a_pass_taken_over_has_the_debriefs_notice_of_its_run_placed_then(
        self, starts: SessionStartService, camp: Camp, person: User, found: str
    ) -> None:
        """Whatever state the pass is found in: nothing of the server's runs
        it again, the lift's retry included (F26.12; DB 609, 281)."""
        run = camp.worker()
        camp.registered(run, "# Where?\n\n```question id=Q1\n```\n")
        give_debrief(camp.session, run)
        camp.ended(run)
        if found == "stopped for the store's update":
            camp.session.add(StoreUpdate(act_code=StoreUpdateAct.RESET, made_at=AT))
            job = camp.job_after(run)
            camp.stopped(job, by=camp.pilot())
            job.stopped_at = datetime.now(UTC)
        elif found == "walled":
            job = camp.job_after(run, SessionState.FAILED)
            job.nudge_owed_at = AT
        else:
            job = camp.job_after(
                run,
                SessionState.RUNNING if found == "running" else SessionState.HELD,
            )
        camp.session.flush()
        assert _debrief_notices(camp.session, camp.project) == []

        starts.take_over(camp.session, [job.id], person)

        [notice] = _debrief_notices(camp.session, camp.project)
        assert camp.session.get_one(Work, run.id).debrief_notice_id == notice.id
        assert notice.seq == camp.line(job).seq + 1

    def test_a_take_over_of_no_pass_places_no_debriefs_notice(
        self, starts: SessionStartService, camp: Camp, person: User
    ) -> None:
        """A run's own continuation holds the document: its debrief's notice
        waits for the pass after its turn."""
        run = camp.worker()
        give_debrief(camp.session, run)

        starts.take_over(camp.session, [run.id], person)

        assert run.state_code == SessionState.STOPPED
        assert _debrief_notices(camp.session, camp.project) == []

    def test_one_no_longer_in_flight_under_its_lock_is_left_as_it_is(
        self, starts: SessionStartService, camp: Camp, person: User
    ) -> None:
        ended = camp.worker()
        camp.ended(ended)
        stopped = camp.worker()
        camp.stopped(stopped)

        starts.take_over(camp.session, [ended.id, stopped.id], person)

        assert (ended.state_code, ended.stopped_at) == (SessionState.IDLE, None)
        assert (stopped.stopped_at, stopped.stopped_by_user_id) == (AT, None)

    def test_it_moves_each_item_and_its_state(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        camp: Camp,
        person: User,
        engine_events: list[EngineEvent],
    ) -> None:
        job = self._pass(camp, SessionState.FAILED)
        job.nudge_owed_at = AT
        run = camp.worker()
        engine_events.clear()

        with scoped_session(container) as db:
            starts.take_over(db, [job.id, run.id], person)

        moves = _moves(engine_events)
        assert WorkMoved(camp.project.id, job.id) in moves
        assert WorkMoved(camp.project.id, run.id) in moves
        assert ProjectChanged(camp.project.id) in moves


def _holds(db: DbSession, run_id: uuid.UUID) -> list[Hold]:
    """The Session's Holds, in the order written."""
    return list(
        db.scalars(select(Hold).where(Hold.session_id == run_id).order_by(Hold.id))
    )


def _kinds(db: DbSession, run_id: uuid.UUID) -> list[tuple[HoldKind, bool]]:
    """The kind of each of the Session's Holds, in the order written, and
    whether it is open."""
    return [(hold.kind_code, hold.ended_at is None) for hold in _holds(db, run_id)]


def _queued_job(
    container: ServiceContainer, db: DbSession, project: Project
) -> models.Session:
    """A job held before its brief, as its placement writes one: its rows
    alone, the gate not yet read for it."""
    job = models.Session(
        project_id=project.id,
        kind_code="job",
        cwd=STORE_REPO,
        token_hash=uuid.uuid4().hex,
        state_code=SessionState.HELD,
    )
    db.add(job)
    db.flush()
    container.record_service().place_work(
        project, job, "Deciding what is next", trigger=WorkTrigger.ITEM_DONE
    )
    return job


class TestHoldOpens:
    """A Hold opens where a Session is written `held`, of the kind of the
    gate's reason, in the gate's order (DB 360, 362; V05)."""

    def test_a_start_the_gate_lets_go_has_none(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        run = _start(starts, session, project)

        assert run.state_code == SessionState.STARTING
        assert _holds(session, run.id) == []

    @pytest.mark.parametrize(
        ("week", "five_hour", "kind"),
        [
            (0.9, 0.1, HoldKind.WEEK_HALT),
            (0.5, 0.75, HoldKind.FIVE_HOUR_HALT),
            (0.95, 0.8, HoldKind.WEEK_HALT),
        ],
    )
    def test_a_start_under_a_usage_halt_is_held_by_that_halt(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        week: float,
        five_hour: float,
        kind: HoldKind,
    ) -> None:
        _usage(session, week=week, five_hour=five_hour)

        work = _held(starts, session, project)

        (hold,) = _holds(session, work.id)
        assert (hold.kind_code, hold.ended_at) == (kind, None)
        # The moment its Session was written `held`.
        assert hold.started_at == _read(session, work.id).turn_started_at

    def test_a_start_in_a_paused_project_is_held_by_the_pause(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        project.paused = True
        session.flush()

        work = _held(starts, session, project)

        assert _kinds(session, work.id) == [(HoldKind.PAUSE, True)]

    def test_a_start_while_the_controller_is_unreachable_is_held_by_the_outage(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        controller_outage: ControllerOutage,
    ) -> None:
        controller_outage.call_unanswered()

        work = _held(starts, session, project)

        assert _kinds(session, work.id) == [(HoldKind.OUTAGE, True)]

    def test_a_start_with_no_slot_free_is_held_by_the_slot(
        self,
        slotted: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        _occupying(session, project, 1)

        work = _held(slotted, session, project)

        assert _kinds(session, work.id) == [(HoldKind.SLOT, True)]

    def test_the_kind_is_the_first_reason_in_the_gates_order(
        self,
        slotted: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        controller_outage: ControllerOutage,
    ) -> None:
        """Three Sessions the pause holds are three Holds, whatever else
        would hold each."""
        _occupying(session, project, 1)
        controller_outage.call_unanswered()
        project.paused = True
        session.flush()

        works = [_held(slotted, session, project) for _ in range(3)]

        assert [_kinds(session, work.id) for work in works] == [
            [(HoldKind.PAUSE, True)]
        ] * 3

    def test_a_chats_start_under_the_stores_update_is_held_by_it(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        hold(session)

        chat = _brain(starts, session, project)
        clear_after_commit_callbacks()

        assert chat.state_code == SessionState.HELD
        assert _kinds(session, chat.id) == [(HoldKind.STORE_UPDATE, True)]

    def test_a_chat_the_gate_lets_go_has_none(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        chat = _brain(starts, session, project)
        clear_after_commit_callbacks()

        assert chat.state_code == SessionState.STARTING
        assert _holds(session, chat.id) == []

    def test_a_job_behind_another_of_its_project_is_held_by_the_queue(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        environment: Environment,
    ) -> None:
        _job(container, session, project, environment, SessionState.RUNNING)
        job = _queued_job(container, session, project)

        starts.start_brain(session, job, "place the job")
        clear_after_commit_callbacks()

        assert _read(session, job.id).state_code == SessionState.HELD
        assert _kinds(session, job.id) == [(HoldKind.QUEUE, True)]

    @pytest.mark.usefixtures("continues")
    def test_a_continuation_waiting_for_its_conversation_is_held_by_it(
        self,
        container: ServiceContainer,
        continues: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        run = _ended_run(session, container, fake, project)
        refinement = _read_at_its_end(
            session, container, fake, project, run, REFINEMENT, REFINEMENT_TEXT
        )
        asking = _pass(session, container, project, run, (refinement, "D1", "Which?"))
        container.clarification_service().pass_ended(asking)
        clarifying = _clarifying(session, asking)
        clarifying.state_code = SessionState.RUNNING
        session.flush()

        container.record_service().answer(
            session.get_one(Document, refinement.id), "D1", person, "The lake"
        )
        clear_after_commit_callbacks()

        continuation = _released(session, refinement)
        assert continuation.state_code == SessionState.HELD
        assert _kinds(session, continuation.id) == [(HoldKind.CONVERSATION, True)]
        # The clarification run, which the gate let go, has none.
        assert _holds(session, clarifying.id) == []

        clarifying.state_code = SessionState.IDLE
        session.flush()
        _release(continues)

        assert _read(session, continuation.id).state_code == SessionState.STARTING
        assert _kinds(session, continuation.id) == [(HoldKind.CONVERSATION, False)]

    def test_a_resume_the_gate_holds_opens_one(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
        controller_outage: ControllerOutage,
    ) -> None:
        stopped = _stopped_item(starts, fake, session, project, person)
        controller_outage.call_unanswered()

        run = starts.resume(session, stopped.id)
        clear_after_commit_callbacks()

        assert run.state_code == SessionState.HELD
        (held,) = _holds(session, run.id)
        assert (held.kind_code, held.ended_at) == (HoldKind.OUTAGE, None)
        assert held.started_at == _turns(session, run.id)[-1].started_at

    def test_a_resume_the_gate_lets_go_opens_none(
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

        assert run.state_code == SessionState.STARTING
        assert _holds(session, run.id) == []

    def test_a_nudge_the_gate_holds_leaves_the_session_one_open_hold(
        self,
        container: ServiceContainer,
        fake: _Recording,
        supervise: Supervise,
        session: DbSession,
        project: Project,
    ) -> None:
        starts = _services(container, supervise, project_max=1)[0]
        halted = _halted_end(starts, fake, session, project)
        _usage(session, week=0.5, five_hour=0.1)
        _running(starts, session, project)

        _nudge(starts)
        clear_after_commit_callbacks()

        assert _read(session, halted.id).state_code == SessionState.HELD
        assert [
            hold.kind_code
            for hold in _holds(session, halted.id)
            if hold.ended_at is None
        ] == [HoldKind.SLOT]


class TestHoldOfAStartSentBack:
    """A `starting` Session a call the controller does not answer sends back
    to `held` (DB 230) is held by the gate's reason as it then reads."""

    def test_it_is_held_by_the_outage(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        controller_outage: ControllerOutage,
    ) -> None:
        run = _start(starts, session, project)
        assert _holds(session, run.id) == []
        fake.outage(answer="none")

        _run(starts, run)
        clear_after_commit_callbacks()

        assert _read(session, run.id).state_code == SessionState.HELD
        assert controller_outage.holds
        assert _kinds(session, run.id) == [(HoldKind.OUTAGE, True)]

    def test_a_pause_made_since_its_start_comes_before_the_outage(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        run = _start(starts, session, project)
        project.paused = True
        session.flush()
        fake.outage(answer="none")

        _run(starts, run)
        clear_after_commit_callbacks()

        assert _read(session, run.id).state_code == SessionState.HELD
        assert _kinds(session, run.id) == [(HoldKind.PAUSE, True)]

    def test_one_whose_gate_reads_no_outage_is_held_by_the_outage_its_call_met(
        self,
        container: ServiceContainer,
        fake: _Recording,
        supervise: Supervise,
        session: DbSession,
        project: Project,
        controller_outage: ControllerOutage,
    ) -> None:
        """The outage is one process's memory: the gate that reads the
        Session may hold none by the time the Session is written back."""
        starts = _services(container, supervise, outage=ControllerOutage())[0]
        run = _start(starts, session, project)
        fake.outage(answer="none")

        _run(starts, run)
        clear_after_commit_callbacks()

        assert controller_outage.holds
        assert _read(session, run.id).state_code == SessionState.HELD
        assert starts.held(session, _read(session, run.id)) is None
        assert _kinds(session, run.id) == [(HoldKind.OUTAGE, True)]

    def test_a_job_sent_back_behind_none_is_held_by_the_outage(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        environment: Environment,
    ) -> None:
        job = _job(container, session, project, environment, SessionState.STARTING)
        fake.outage(answer="none")

        _run(starts, _read(session, job.id))
        clear_after_commit_callbacks()

        assert _read(session, job.id).state_code == SessionState.HELD
        assert _kinds(session, job.id) == [(HoldKind.OUTAGE, True)]


class TestHoldTurns:
    """A reason that changes while a Session waits ends its Hold and starts
    the next at the same moment (DB 362), where the release reads the gate
    for it: every move of the gate asks for the release."""

    def test_the_slot_takes_the_outages_place(
        self,
        container: ServiceContainer,
        fake: _Recording,
        supervise: Supervise,
        session: DbSession,
        project: Project,
        person: User,
        controller_outage: ControllerOutage,
    ) -> None:
        starts = _services(container, supervise, work_max=1, project_max=1)[0]
        _occupying(session, _project_named(session, person, "site"), 1)
        controller_outage.call_unanswered()
        work = _held(starts, session, project)

        controller_outage.probe_answered()
        _release(starts)

        assert _read(session, work.id).state_code == SessionState.HELD
        outage, slot = _holds(session, work.id)
        assert (outage.kind_code, slot.kind_code) == (HoldKind.OUTAGE, HoldKind.SLOT)
        assert outage.started_at < slot.started_at
        assert (outage.ended_at, slot.ended_at) == (slot.started_at, None)

    def test_a_pause_takes_the_slots_place_and_gives_it_back_at_the_resume(
        self,
        slotted: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        _occupying(session, project, 1)
        work = _held(slotted, session, project)

        _transition(session, project, person, TransitionKind.PAUSED)
        _release(slotted)

        assert _kinds(session, work.id) == [
            (HoldKind.SLOT, False),
            (HoldKind.PAUSE, True),
        ]

        _transition(session, project, person, TransitionKind.RESUMED)
        _release(slotted)

        assert _read(session, work.id).state_code == SessionState.HELD
        assert _kinds(session, work.id) == [
            (HoldKind.SLOT, False),
            (HoldKind.PAUSE, False),
            (HoldKind.SLOT, True),
        ]
        first, pause, second = _holds(session, work.id)
        assert (first.ended_at, pause.ended_at) == (pause.started_at, second.started_at)

    def test_a_halt_takes_the_pauses_place(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        project.paused = True
        session.flush()
        work = _held(starts, session, project)

        _usage(session, week=0.95, five_hour=0.1)
        _release(starts)

        assert _kinds(session, work.id) == [
            (HoldKind.PAUSE, False),
            (HoldKind.WEEK_HALT, True),
        ]

    def test_the_five_hour_halt_takes_the_weeks_place(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        _usage(session, week=0.95, five_hour=0.8)
        work = _held(starts, session, project)

        _usage(session, week=0.5, five_hour=0.8)
        _release(starts)

        assert _kinds(session, work.id) == [
            (HoldKind.WEEK_HALT, False),
            (HoldKind.FIVE_HOUR_HALT, True),
        ]

    def test_a_store_updates_start_takes_the_outages_place_and_its_lift_gives_it_back(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        controller_outage: ControllerOutage,
    ) -> None:
        controller_outage.call_unanswered()
        chat = _brain(starts, session, project)
        clear_after_commit_callbacks()
        assert _kinds(session, chat.id) == [(HoldKind.OUTAGE, True)]

        update = hold(session)
        _release(starts)

        assert _kinds(session, chat.id) == [
            (HoldKind.OUTAGE, False),
            (HoldKind.STORE_UPDATE, True),
        ]

        lift(session, update)
        _release(starts)

        assert _read(session, chat.id).state_code == SessionState.HELD
        assert _kinds(session, chat.id) == [
            (HoldKind.OUTAGE, False),
            (HoldKind.STORE_UPDATE, False),
            (HoldKind.OUTAGE, True),
        ]

    def test_the_queue_takes_the_pauses_place(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
        environment: Environment,
    ) -> None:
        _job(container, session, project, environment, SessionState.RUNNING)
        _transition(session, project, person, TransitionKind.PAUSED)
        job = _queued_job(container, session, project)
        starts.start_brain(session, job, "place the job")
        clear_after_commit_callbacks()

        _transition(session, project, person, TransitionKind.RESUMED)
        _release(starts)

        assert _read(session, job.id).state_code == SessionState.HELD
        assert _kinds(session, job.id) == [
            (HoldKind.PAUSE, False),
            (HoldKind.QUEUE, True),
        ]

    def test_the_reason_read_again_keeps_its_hold(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        controller_outage: ControllerOutage,
    ) -> None:
        controller_outage.call_unanswered()
        work = _held(starts, session, project)
        (opened,) = _holds(session, work.id)
        started = opened.started_at

        _release(starts)
        _release(starts)

        (kept,) = _holds(session, work.id)
        assert (kept.id, kept.started_at, kept.ended_at) == (opened.id, started, None)

    def test_a_session_held_with_no_hold_gets_one_at_the_gates_next_read(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
        environment: Environment,
    ) -> None:
        """No Hold is back-filled: a Session held before Holds were written
        has one from the release's first read of it on."""
        job = _fired_job(container, session, project, environment)
        _transition(session, project, person, TransitionKind.PAUSED)
        assert _holds(session, job.id) == []
        before = datetime.now(UTC)

        _release(starts)

        (opened,) = _holds(session, job.id)
        assert (opened.kind_code, opened.ended_at) == (HoldKind.PAUSE, None)
        assert opened.started_at >= before

    @pytest.mark.parametrize(
        ("project_max", "state", "kinds"),
        [
            (3, SessionState.STARTING, [(HoldKind.OUTAGE, False)]),
            (
                1,
                SessionState.HELD,
                [(HoldKind.OUTAGE, False), (HoldKind.SLOT, True)],
            ),
        ],
    )
    def test_an_outage_hold_is_ended_or_turned_by_the_process_whose_gate_reads_it_next(
        self,
        container: ServiceContainer,
        fake: _Recording,
        supervise: Supervise,
        session: DbSession,
        project: Project,
        project_max: int,
        state: SessionState,
        kinds: list[tuple[HoldKind, bool]],
    ) -> None:
        """The outage is one process's memory: another's, or the next one's
        after it died, reads the gate with its own."""
        met = ControllerOutage()
        first = _services(container, supervise, outage=met)[0]
        met.call_unanswered()
        work = _held(first, session, project)
        assert _kinds(session, work.id) == [(HoldKind.OUTAGE, True)]
        _occupying(session, project, 1)
        second = _services(
            container, supervise, outage=ControllerOutage(), project_max=project_max
        )[0]

        _release(second)
        clear_after_commit_callbacks()

        assert met.holds
        assert _read(session, work.id).state_code == state
        assert _kinds(session, work.id) == kinds


class TestHoldEnds:
    """Each way out of `held` ends the Session's Hold, at that moment."""

    def test_the_release_that_lets_it_go_ends_it(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        controller_outage: ControllerOutage,
    ) -> None:
        controller_outage.call_unanswered()
        work = _held(starts, session, project)
        controller_outage.probe_answered()
        before = datetime.now(UTC)

        _release(starts)
        clear_after_commit_callbacks()

        assert _read(session, work.id).state_code == SessionState.STARTING
        (ended,) = _holds(session, work.id)
        assert ended.kind_code == HoldKind.OUTAGE
        assert ended.ended_at is not None and ended.ended_at >= before

    def test_a_stop_ends_it_at_the_stop(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
        controller_outage: ControllerOutage,
    ) -> None:
        controller_outage.call_unanswered()
        work = _held(starts, session, project)

        starts.stop(session, work.id, person)
        clear_after_commit_callbacks()

        run = _read(session, work.id)
        (ended,) = _holds(session, work.id)
        assert run.state_code == SessionState.STOPPED
        assert ended.ended_at == run.stopped_at
        # Stopped, the release reads the gate for it no more.
        _release(starts)
        assert _kinds(session, work.id) == [(HoldKind.OUTAGE, False)]

    def test_a_stop_of_a_starting_session_writes_none(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        run = _start(starts, session, project)

        starts.stop(session, run.id, person)
        clear_after_commit_callbacks()

        assert _read(session, run.id).state_code == SessionState.STOPPED
        assert _holds(session, run.id) == []

    def test_pilots_close_of_a_held_work_item_ends_it(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        controller_outage: ControllerOutage,
    ) -> None:
        controller_outage.call_unanswered()
        work = _held(starts, session, project)
        pilot = session.get_one(User, _pilot_id(session))

        starts.close(session, work.id, pilot, reason="Superseded by the new plan")
        clear_after_commit_callbacks()

        run = _read(session, work.id)
        (ended,) = _holds(session, work.id)
        assert run.state_code == SessionState.STOPPED
        assert (ended.kind_code, ended.ended_at) == (HoldKind.OUTAGE, run.stopped_at)

    def test_a_chats_stop_ends_it(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        hold(session)
        chat = _brain(starts, session, project)
        clear_after_commit_callbacks()

        starts.stop_chat(session, chat.id, person, "stop Pilot's answer")
        clear_after_commit_callbacks()

        run = _read(session, chat.id)
        (ended,) = _holds(session, chat.id)
        assert run.state_code == SessionState.STOPPED
        assert (ended.kind_code, ended.ended_at) == (
            HoldKind.STORE_UPDATE,
            run.stopped_at,
        )

    def test_a_projects_stop_ends_each_of_its_held_sessions(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        """A Finish's and an Archive's: the pause that held three Sessions
        leaves three ended Holds."""
        project.paused = True
        session.flush()
        works = [_held(starts, session, project) for _ in range(3)]
        at = datetime.now(UTC)

        starts.stop_project(session, project, person, at)
        clear_after_commit_callbacks()

        for work in works:
            (ended,) = _holds(session, work.id)
            assert (ended.kind_code, ended.ended_at) == (HoldKind.PAUSE, at)

    def test_a_stop_and_take_over_ends_a_held_jobs(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
        controller_outage: ControllerOutage,
    ) -> None:
        controller_outage.call_unanswered()
        job = _queued_job(container, session, project)
        starts.start_brain(session, job, "place the job")
        clear_after_commit_callbacks()
        assert _kinds(session, job.id) == [(HoldKind.OUTAGE, True)]

        starts.take_over(session, [job.id], person)
        clear_after_commit_callbacks()

        run = _read(session, job.id)
        (ended,) = _holds(session, job.id)
        assert (run.state_code, run.stopped_by_user_id) == (
            SessionState.STOPPED,
            person.id,
        )
        assert ended.ended_at == run.stopped_at

    def test_a_withdrawal_ends_it(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        _transition(session, project, person, TransitionKind.PAUSED)
        job = _queued_job(container, session, project)
        starts.start_brain(session, job, "place the job")
        clear_after_commit_callbacks()
        at = datetime.now(UTC)

        starts.withdraw(session, job, at)
        clear_after_commit_callbacks()

        (ended,) = _holds(session, job.id)
        assert _read(session, job.id).state_code == SessionState.STOPPED
        assert (ended.kind_code, ended.ended_at) == (HoldKind.PAUSE, at)


class TestHoldsAtOnce:
    """Each Hold is written under its Session's lock, so writers at once
    leave the Session one open Hold (DB 362, 559). No loop of theirs runs:
    the supervisor never starts."""

    def test_two_releases_at_once_turn_a_hold_once(
        self,
        committed_app: Flask,
        committed_fake: _Recording,
        supervise: Supervise,
    ) -> None:
        container = committed_app.container
        starts, _, _, _ = _services(container, supervise)
        project_id = _committed_project(container)
        with scoped_session(container) as db:
            db.get_one(Project, project_id).paused = True
        work_id = _committed_work(starts, container, project_id)
        with scoped_session(container) as db:
            assert _kinds(db, work_id) == [(HoldKind.PAUSE, True)]
            # The pause's place taken by the outage, which both releases read.
            db.get_one(Project, project_id).paused = False
        container.controller_outage().call_unanswered()
        holder = container.session_maker()()
        try:
            holder.execute(
                text("SELECT id FROM sessions WHERE id = :id FOR UPDATE"),
                {"id": work_id},
            )
            releases = [in_thread(lambda: _release(starts)) for _ in range(2)]
            wait_until(lambda: lock_waits(container) == 2, "both releases waiting")
            holder.rollback()
        finally:
            holder.close()

        for release in releases:
            release.result()
        assert _committed(container, work_id).state_code == SessionState.HELD
        with scoped_session(container) as db:
            pause, outage = _holds(db, work_id)
            assert (pause.kind_code, outage.kind_code) == (
                HoldKind.PAUSE,
                HoldKind.OUTAGE,
            )
            assert (pause.ended_at, outage.ended_at) == (outage.started_at, None)

    def test_a_stop_and_a_release_at_once_leave_it_ended(
        self,
        committed_app: Flask,
        committed_fake: _Recording,
        supervise: Supervise,
    ) -> None:
        container = committed_app.container
        starts, _, _, _ = _services(container, supervise)
        project_id = _committed_project(container)
        container.controller_outage().call_unanswered()
        work_id = _committed_work(starts, container, project_id)

        def stop() -> None:
            with scoped_session(container) as db:
                person = db.scalars(
                    select(User).where(User.kind_code == UserKind.PERSON)
                ).one()
                starts.stop(db, work_id, person)

        holder = container.session_maker()()
        try:
            holder.execute(
                text("SELECT id FROM sessions WHERE id = :id FOR UPDATE"),
                {"id": work_id},
            )
            stopping = in_thread(stop)
            wait_until(lambda: lock_waits(container) == 1, "the Stop waiting")
            releasing = in_thread(lambda: _release(starts))
            wait_until(lambda: lock_waits(container) == 2, "the release waiting")
            holder.rollback()
        finally:
            holder.close()

        stopping.result()
        releasing.result()
        assert _committed(container, work_id).state_code == SessionState.STOPPED
        with scoped_session(container) as db:
            assert _kinds(db, work_id) == [(HoldKind.OUTAGE, False)]


def _paused_end(
    starts: SessionStartService,
    fake: _Recording,
    db: DbSession,
    project: Project,
    person: User,
) -> models.Session:
    """A work item whose turn ended well while its project was paused: open,
    `idle`, its nudge owed, on its conversation (DB 232)."""
    run = _running(starts, db, project)
    _named(fake, run)
    _transition(db, project, person, TransitionKind.PAUSED)
    _turn_ends(starts, fake, run, "success")
    clear_after_commit_callbacks()
    run = _read(db, run.id)
    assert run.state_code == SessionState.IDLE
    assert run.nudge_owed_at is not None
    return run


def _hard_stopped(
    hard_starts: SessionStartService,
    fake: _Recording,
    db: DbSession,
    project: Project,
) -> models.Session:
    """A work item the week's hard stop stopped, its stopped turn ended:
    `stopped` by Pilot, its nudge owed (DB 269)."""
    run = _running(hard_starts, db, project)
    _named(fake, run)
    _usage(db, week=0.95, five_hour=0.1)
    _hard_stop(hard_starts)
    _turn_ends(hard_starts, fake, run, "interrupted")
    clear_after_commit_callbacks()
    run = _read(db, run.id)
    assert run.state_code == SessionState.STOPPED
    assert run.nudge_owed_at is not None
    return run


class TestRestHoldOpens:
    """A Session at rest that is owed its nudge is held while a usage halt, its
    project's pause or a Store Update withholds the nudge (DB Usage, Hold)."""

    def test_a_turn_ended_under_the_pause_is_held_by_it_from_its_end(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        run = _paused_end(starts, fake, session, project, person)

        (held,) = _holds(session, run.id)
        assert (held.kind_code, held.ended_at) == (HoldKind.PAUSE, None)
        assert held.started_at == run.nudge_owed_at == run.turn_ended_at

    def test_a_turn_ended_under_a_cooperative_halt_is_held_by_that_halt(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        run = _halted_end(starts, fake, session, project)

        (held,) = _holds(session, run.id)
        assert (held.kind_code, held.ended_at) == (HoldKind.WEEK_HALT, None)
        assert held.started_at == run.nudge_owed_at

    def test_one_the_hard_stop_stopped_is_held_by_the_halt_from_its_stop(
        self,
        hard_starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        run = _running(hard_starts, session, project)
        _usage(session, week=0.95, five_hour=0.1)

        _hard_stop(hard_starts)
        clear_after_commit_callbacks()

        run = _read(session, run.id)
        (held,) = _holds(session, run.id)
        assert (held.kind_code, held.ended_at) == (HoldKind.WEEK_HALT, None)
        assert held.started_at == run.stopped_at == run.nudge_owed_at

    def test_a_turn_ended_under_a_halt_and_the_pause_is_held_by_the_halt(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        """The first reason in the gate's order."""
        run = _running(starts, session, project)
        _named(fake, run)
        _transition(session, project, person, TransitionKind.PAUSED)
        _usage(session, week=0.95, five_hour=0.8)

        _turn_ends(starts, fake, run, "success")
        clear_after_commit_callbacks()

        assert _kinds(session, run.id) == [(HoldKind.WEEK_HALT, True)]

    def test_a_turn_ended_well_with_nothing_holding_has_none(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        run = _running(starts, session, project)
        _named(fake, run)

        _turn_ends(starts, fake, run, "success")
        clear_after_commit_callbacks()

        assert _read(session, run.id).nudge_owed_at is None
        assert _holds(session, run.id) == []

    def test_the_quota_walls_wait_is_none(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        environment: Environment,
    ) -> None:
        """A work item's with no halt holding, and a job's, which no halt
        holds: each waits for quota alone."""
        walled = _walled_end(starts, fake, session, project, week=0.5)
        job = _walled_job(container, session, project, environment, week=0.5)

        _release(starts)
        clear_after_commit_callbacks()

        assert _read(session, walled.id).nudge_owed_at is not None
        assert _holds(session, walled.id) == []
        assert _holds(session, job.id) == []

    def test_a_wall_met_under_a_halt_is_held_by_the_halt(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        walled = _walled_end(starts, fake, session, project, week=1.0)

        (held,) = _holds(session, walled.id)
        assert (held.kind_code, held.ended_at) == (HoldKind.WEEK_HALT, None)
        assert held.started_at == walled.nudge_owed_at

    def test_a_pause_made_over_one_at_the_wall_holds_it(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        """A reason that starts over a Session already at rest: the pause
        asks for the release, which opens its Hold."""
        walled = _walled_end(starts, fake, session, project, week=0.5)
        assert _holds(session, walled.id) == []
        _transition(session, project, person, TransitionKind.PAUSED)
        before = datetime.now(UTC)

        _release(starts)
        clear_after_commit_callbacks()

        (held,) = _holds(session, walled.id)
        assert (held.kind_code, held.ended_at) == (HoldKind.PAUSE, None)
        assert held.started_at >= before

    def test_the_pause_holds_a_job_at_the_wall_but_a_setup(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        session: DbSession,
        project: Project,
        environment: Environment,
        person: User,
    ) -> None:
        setup = _walled_job(container, session, project, environment, week=1.0)
        fired = _walled_job(
            container,
            session,
            project,
            environment,
            week=1.0,
            trigger=WorkTrigger.WAIT_FIRED,
        )
        _transition(session, project, person, TransitionKind.PAUSED)

        _release(starts)
        clear_after_commit_callbacks()

        assert _holds(session, setup.id) == []
        assert _kinds(session, fired.id) == [(HoldKind.PAUSE, True)]

    def test_a_store_update_holds_a_job_at_the_wall_until_its_lift(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        environment: Environment,
    ) -> None:
        """A job's alone: the update holds no work item's nudge."""
        job = _walled_job(container, session, project, environment, week=0.5)
        walled = _walled_end(starts, fake, session, project, week=0.5)
        update = hold(session)

        _release(starts)
        clear_after_commit_callbacks()

        assert _kinds(session, job.id) == [(HoldKind.STORE_UPDATE, True)]
        assert _holds(session, walled.id) == []

        lift(session, update)
        _release(starts)
        clear_after_commit_callbacks()

        assert _read(session, job.id).nudge_owed_at is not None
        assert _kinds(session, job.id) == [(HoldKind.STORE_UPDATE, False)]


class TestRestHoldTurns:
    """The Hold of a Session at rest is of the first reason, in the gate's
    order, that withholds its nudge: the halt before the pause. Each move of
    those reasons asks for the release, which turns it (DB 362)."""

    def test_a_pause_made_under_the_halt_and_its_lift_turn_nothing(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        halted = _halted_end(starts, fake, session, project)
        (opened,) = _holds(session, halted.id)

        _transition(session, project, person, TransitionKind.PAUSED)
        _release(starts)
        assert _kinds(session, halted.id) == [(HoldKind.WEEK_HALT, True)]

        _transition(session, project, person, TransitionKind.RESUMED)
        _release(starts)
        clear_after_commit_callbacks()

        (standing,) = _holds(session, halted.id)
        assert (standing.id, standing.kind_code, standing.ended_at) == (
            opened.id,
            HoldKind.WEEK_HALT,
            None,
        )

    def test_the_halts_lift_under_the_pause_turns_it_to_the_pause(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        halted = _halted_end(starts, fake, session, project)
        _transition(session, project, person, TransitionKind.PAUSED)

        _usage(session, week=0.5, five_hour=0.1)
        _release(starts)
        clear_after_commit_callbacks()

        halt, pause = _holds(session, halted.id)
        assert (halt.kind_code, pause.kind_code) == (
            HoldKind.WEEK_HALT,
            HoldKind.PAUSE,
        )
        assert (halt.ended_at, pause.ended_at) == (pause.started_at, None)
        assert _read(session, halted.id).nudge_owed_at is not None

    def test_a_halt_that_starts_over_a_paused_rest_takes_the_pauses_place(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        run = _paused_end(starts, fake, session, project, person)

        _usage(session, week=0.95, five_hour=0.1)
        _release(starts)
        clear_after_commit_callbacks()

        pause, halt = _holds(session, run.id)
        assert (pause.kind_code, halt.kind_code) == (
            HoldKind.PAUSE,
            HoldKind.WEEK_HALT,
        )
        assert (pause.ended_at, halt.ended_at) == (halt.started_at, None)

    def test_the_five_hour_halt_takes_the_weeks_place(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        halted = _halted_end(starts, fake, session, project)

        _usage(session, week=0.5, five_hour=0.8)
        _release(starts)
        clear_after_commit_callbacks()

        assert _kinds(session, halted.id) == [
            (HoldKind.WEEK_HALT, False),
            (HoldKind.FIVE_HOUR_HALT, True),
        ]

    def test_the_reason_read_again_keeps_its_hold(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        halted = _halted_end(starts, fake, session, project)
        (opened,) = _holds(session, halted.id)

        _release(starts)
        _release(starts)
        clear_after_commit_callbacks()

        (standing,) = _holds(session, halted.id)
        assert (standing.id, standing.started_at, standing.ended_at) == (
            opened.id,
            opened.started_at,
            None,
        )


class TestRestHoldEnds:
    """The Hold of a Session at rest ends at the first of: its last reason
    lifting, its nudge going out, anything else after which the nudge is
    owed no more, and its project's Finish or Archive."""

    def test_the_last_reasons_lift_ends_it_the_nudge_still_owed(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        halted = _halted_end(starts, fake, session, project)
        _usage(session, week=0.5, five_hour=0.1)
        before = datetime.now(UTC)

        _release(starts)
        clear_after_commit_callbacks()

        (ended,) = _holds(session, halted.id)
        assert ended.kind_code == HoldKind.WEEK_HALT
        assert ended.ended_at is not None and ended.ended_at >= before
        run = _read(session, halted.id)
        assert (run.state_code, run.nudge_owed_at is None) == (
            SessionState.IDLE,
            False,
        )

    def test_the_nudge_that_goes_out_ends_it_at_its_turns_start(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        halted = _halted_end(starts, fake, session, project)
        _usage(session, week=0.5, five_hour=0.1)

        _nudge(starts)
        clear_after_commit_callbacks()

        assert _read(session, halted.id).state_code == SessionState.STARTING
        (ended,) = _holds(session, halted.id)
        assert ended.kind_code == HoldKind.WEEK_HALT
        assert ended.ended_at == _turns(session, halted.id)[-1].started_at

    def test_a_nudge_the_gate_holds_opens_the_held_starts_as_it_ends(
        self,
        container: ServiceContainer,
        fake: _Recording,
        supervise: Supervise,
        session: DbSession,
        project: Project,
    ) -> None:
        starts = _services(container, supervise, project_max=1)[0]
        halted = _halted_end(starts, fake, session, project)
        _usage(session, week=0.5, five_hour=0.1)
        _running(starts, session, project)

        _nudge(starts)
        clear_after_commit_callbacks()

        assert _read(session, halted.id).state_code == SessionState.HELD
        rest, start = _holds(session, halted.id)
        assert (rest.kind_code, start.kind_code) == (
            HoldKind.WEEK_HALT,
            HoldKind.SLOT,
        )
        assert (rest.ended_at, start.ended_at) == (start.started_at, None)

    def test_a_resume_while_the_halt_holds_ends_it_and_opens_the_held_starts(
        self,
        hard_starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        """The Resume stands in for the nudge (DB 232): the rest's Hold ends
        though the gate holds the Turn for the same halt, and the Session has
        one open Hold."""
        stopped = _hard_stopped(hard_starts, fake, session, project)

        resumed = hard_starts.resume(session, stopped.id)
        clear_after_commit_callbacks()

        assert (resumed.state_code, resumed.nudge_owed_at) == (
            SessionState.HELD,
            None,
        )
        rest, start = _holds(session, stopped.id)
        assert (rest.kind_code, start.kind_code) == (
            HoldKind.WEEK_HALT,
            HoldKind.WEEK_HALT,
        )
        assert rest.started_at == stopped.stopped_at
        assert (rest.ended_at, start.ended_at) == (start.started_at, None)
        assert start.started_at == _turns(session, stopped.id)[-1].started_at

    def test_a_resume_the_gate_lets_go_ends_it(
        self,
        hard_starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        stopped = _hard_stopped(hard_starts, fake, session, project)
        _usage(session, week=0.5, five_hour=0.1)

        resumed = hard_starts.resume(session, stopped.id)
        clear_after_commit_callbacks()

        assert resumed.state_code == SessionState.STARTING
        (ended,) = _holds(session, stopped.id)
        assert ended.ended_at == _turns(session, stopped.id)[-1].started_at

    def test_a_stop_ends_it_at_the_stop(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        halted = _halted_end(starts, fake, session, project)

        stopped = starts.stop(session, halted.id, person)
        clear_after_commit_callbacks()

        (ended,) = _holds(session, halted.id)
        assert ended.ended_at == stopped.stopped_at is not None

    def test_pilots_close_of_one_idle_ends_it(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        halted = _halted_end(starts, fake, session, project)

        closed = starts.close(
            session,
            halted.id,
            session.get_one(User, _pilot_id(session)),
            reason=REASON,
        )
        clear_after_commit_callbacks()

        (ended,) = _holds(session, halted.id)
        assert ended.ended_at == closed.stopped_at is not None

    def test_a_persons_close_of_one_the_hard_stop_stopped_ends_it(
        self,
        hard_starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        stopped = _hard_stopped(hard_starts, fake, session, project)
        before = datetime.now(UTC)

        closed = hard_starts.close(session, stopped.id, person)
        clear_after_commit_callbacks()

        assert closed.nudge_owed_at is None
        (ended,) = _holds(session, stopped.id)
        assert ended.ended_at is not None and ended.ended_at >= before

    def test_a_stop_and_take_over_ends_it(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        """One idle, stopped as it is taken over, and one failed at the
        quota wall, which stays `failed`."""
        walled = _walled_end(starts, fake, session, project, week=0.5)
        halted = _halted_end(starts, fake, session, project)
        _transition(session, project, person, TransitionKind.PAUSED)
        _release(starts)
        clear_after_commit_callbacks()
        assert _kinds(session, halted.id) == [(HoldKind.WEEK_HALT, True)]
        assert _kinds(session, walled.id) == [(HoldKind.WEEK_HALT, True)]
        before = datetime.now(UTC)

        starts.take_over(session, [halted.id, walled.id], person)
        clear_after_commit_callbacks()

        taken = _read(session, halted.id)
        assert (taken.state_code, taken.nudge_owed_at) == (
            SessionState.STOPPED,
            None,
        )
        (ended,) = _holds(session, halted.id)
        assert ended.ended_at == taken.stopped_at
        failed = _read(session, walled.id)
        assert (failed.state_code, failed.nudge_owed_at) == (
            SessionState.FAILED,
            None,
        )
        (ended,) = _holds(session, walled.id)
        assert ended.ended_at is not None and ended.ended_at >= before

    def test_the_walls_settle_of_one_a_reading_decided_missed_ends_it(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        walled = _walled_end(starts, fake, session, project, week=0.5)
        _transition(session, project, person, TransitionKind.PAUSED)
        _release(starts)
        assert _kinds(session, walled.id) == [(HoldKind.PAUSE, True)]
        _usage(session, week=0.51, five_hour=0.1)
        before = datetime.now(UTC)

        _nudge(starts)
        clear_after_commit_callbacks()

        settled = _read(session, walled.id)
        assert (settled.state_code, settled.nudge_owed_at) == (
            SessionState.FAILED,
            None,
        )
        (ended,) = _holds(session, walled.id)
        assert ended.ended_at is not None and ended.ended_at >= before

    @pytest.mark.parametrize(
        "standing",
        [{"state_code": ProjectState.FINISHED}, {"archived": True}],
        ids=["finished", "archived"],
    )
    def test_a_finish_and_an_archive_end_it_and_what_brings_the_project_back_opens_one(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
        standing: dict[str, Any],
    ) -> None:
        """The nudge goes out no more in a project finished or archived, and
        may again in one reopened or brought back, while the halt holds."""
        halted = _halted_end(starts, fake, session, project)
        at = datetime.now(UTC)
        for column, value in standing.items():
            setattr(project, column, value)

        starts.stop_project(session, project, person, at)
        clear_after_commit_callbacks()

        closed = _read(session, halted.id)
        assert (closed.state_code, closed.nudge_owed_at is None) == (
            SessionState.IDLE,
            False,
        )
        (ended,) = _holds(session, halted.id)
        assert (ended.kind_code, ended.ended_at) == (HoldKind.WEEK_HALT, at)

        project.state_code = ProjectState.OPEN
        project.archived = False
        session.flush()
        _release(starts)
        clear_after_commit_callbacks()

        assert _kinds(session, halted.id) == [
            (HoldKind.WEEK_HALT, False),
            (HoldKind.WEEK_HALT, True),
        ]

    def test_a_reopen_opens_one_at_the_reopen(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        halted = _halted_end(starts, fake, session, project)
        project.state_code = ProjectState.FINISHED
        starts.stop_project(session, project, person, datetime.now(UTC))
        project.state_code = ProjectState.OPEN
        at = datetime.now(UTC)

        starts.stop_project(session, project, person, at)
        clear_after_commit_callbacks()

        _, opened = _holds(session, halted.id)
        assert (opened.kind_code, opened.started_at, opened.ended_at) == (
            HoldKind.WEEK_HALT,
            at,
            None,
        )

    def test_an_item_done_ends_it_at_the_next_release(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        halted = _halted_end(starts, fake, session, project)
        container.record_service().work_done(halted.id, datetime.now(UTC))
        session.flush()

        _release(starts)
        clear_after_commit_callbacks()

        assert _kinds(session, halted.id) == [(HoldKind.WEEK_HALT, False)]

    def test_the_release_ends_an_open_hold_of_a_session_that_went_on(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        """A Session a process that writes no Hold carried on from rest:
        running, owed no nudge, its Hold still open."""
        run = _running(starts, session, project)
        session.add(
            Hold(
                session_id=run.id,
                kind_code=HoldKind.PAUSE,
                started_at=datetime.now(UTC) - timedelta(minutes=5),
            )
        )
        session.flush()

        _release(starts)
        clear_after_commit_callbacks()

        assert _read(session, run.id).state_code == SessionState.RUNNING
        assert _kinds(session, run.id) == [(HoldKind.PAUSE, False)]

    def test_the_rests_turn_leaves_a_held_starts_hold_to_the_gate(
        self,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        controller_outage: ControllerOutage,
    ) -> None:
        controller_outage.call_unanswered()
        work = _held(starts, session, project)
        (opened,) = _holds(session, work.id)

        starts._rest_one(session, work.id)

        (standing,) = _holds(session, work.id)
        assert (standing.id, standing.kind_code, standing.ended_at) == (
            opened.id,
            HoldKind.OUTAGE,
            None,
        )


CUT_OVER_TEXT = """# The cut-over

```action id=A1
answer: Pilot does it
by: agent
at: 2026-11-02T09:00:00Z
```
"""


def _claim_of(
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
        cwd=CWD,
        token_hash=uuid.uuid4().hex,
        state_code=SessionState.IDLE,
    )
    db.add(writer)
    db.flush()
    records = container.record_service()
    records.place_work(project, writer, "Writing the cut-over", repo=REPO)
    records.work_done(writer.id, datetime.now(UTC))
    documents = container.document_service()
    item = documents.register(project, writer, "/work/Example/docs/cut-over.md").item
    documents.publish_read(db.get_one(Document, item.id), CUT_OVER_TEXT, writer.id)
    block = db.scalars(select(Block).where(Block.document_id == item.id)).one()
    db.add(ClaimAssignment(work_id=run.id, block_id=block.id))
    db.flush()
    clear_after_commit_callbacks()
    return block


def _handed_at(db: DbSession, block: Block) -> datetime | None:
    db.expire_all()
    return db.get_one(Block, block.id).handed_at


class TestHandedAt:
    """A Block's `handed_at` at the moves of the work item whose run holds it
    (DB decision 79): written when the move leaves the Block to a person,
    none again once the run holds it."""

    def test_a_stop_hands_the_block_its_run_held_at_the_stop(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        run = _running(starts, session, project)
        block = _claim_of(session, container, project, run)
        assert _handed_at(session, block) is None

        stopped = starts.stop(session, run.id, person)

        assert stopped.stopped_at is not None
        assert _handed_at(session, block) == stopped.stopped_at

    def test_a_resume_takes_the_block_back_and_its_next_stop_hands_it_later(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        run = _running(starts, session, project)
        _named(fake, run)
        block = _claim_of(session, container, project, run)
        starts.stop(session, run.id, person)
        clear_after_commit_callbacks()
        _turn_ends(starts, fake, run, "interrupted")
        first = _handed_at(session, block)
        assert first == _read(session, run.id).stopped_at

        starts.resume(session, run.id)

        assert _handed_at(session, block) is None
        again = starts.stop(session, run.id, person)
        assert again.stopped_at is not None and again.stopped_at > first
        assert _handed_at(session, block) == again.stopped_at

    def test_pilots_close_of_a_running_work_item_hands_it_at_the_close(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        session: DbSession,
        project: Project,
    ) -> None:
        run = _running(starts, session, project)
        block = _claim_of(session, container, project, run)

        closed = starts.close(
            session,
            run.id,
            session.get_one(User, _pilot_id(session)),
            reason="Replaced by another work item.",
        )

        assert closed.stopped_at is not None
        assert _handed_at(session, block) == closed.stopped_at

    def test_a_turn_that_ends_in_error_hands_it_at_the_turns_end(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        run = _running(starts, session, project)
        _named(fake, run)
        block = _claim_of(session, container, project, run)

        _turn_ends(starts, fake, run, "error")

        assert _read(session, run.id).state_code == SessionState.FAILED
        ended = _turns(session, run.id)[-1].ended_at
        assert ended is not None
        assert _handed_at(session, block) == ended

    def test_a_turn_that_ends_well_leaves_it_pilots_for_the_job_after_it(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        """The run is done with the Block only once the job after its turn
        has ended."""
        run = _running(starts, session, project)
        _named(fake, run)
        block = _claim_of(session, container, project, run)

        _turn_ends(starts, fake, run, "success")

        assert _jobs_after(session, run.id) != []
        assert _handed_at(session, block) is None

    def test_a_start_that_fails_hands_it_at_the_failure(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        fake.capped()
        run = _start(starts, session, project)
        block = _claim_of(session, container, project, run)

        _run(starts, run)

        _assert_failed(session, run.id)
        ended = _turns(session, run.id)[-1].ended_at
        assert ended is not None
        assert _handed_at(session, block) == ended

    def test_the_walls_settle_of_a_wall_a_reading_decided_missed_hands_it(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
    ) -> None:
        run = _running(starts, session, project)
        _named(fake, run)
        block = _claim_of(session, container, project, run)
        _usage(session, week=0.5, five_hour=0.1)
        assert run.environment_id is not None and run.controller_session is not None
        fake.play(run.environment_id, run.controller_session, raw_turn("turn_wall"))
        _turn_ends(starts, fake, run, "error")
        clear_after_commit_callbacks()
        # Owed its nudge at the wall, the work item is still in flight.
        assert _read(session, run.id).nudge_owed_at is not None
        assert _handed_at(session, block) is None
        _usage(session, week=0.51, five_hour=0.1)
        before = datetime.now(UTC)

        _nudge(starts)

        assert _read(session, run.id).nudge_owed_at is None
        handed = _handed_at(session, block)
        assert handed is not None and before <= handed <= datetime.now(UTC)


def _timeline(
    container: ServiceContainer, project: Project
) -> tuple[str, dict[uuid.UUID, dict[str, Any]]]:
    """The project's `timeline.json` as the record has it: its hash, and its
    rows by their ids."""
    rendering = container.view_service().timeline(project)
    rows = json.loads(rendering.text)["items"]
    return rendering.hash, {uuid.UUID(row["id"]): row for row in rows}


def _ran_in(rows: dict[uuid.UUID, dict[str, Any]], run_id: uuid.UUID) -> Any:
    """The environment and the controller session the run's row names."""
    return (rows[run_id]["environment"], rows[run_id]["session"])


def _timeline_moves(events: list[EngineEvent], project: Project) -> list[str]:
    """The hashes of the project's `timeline.json` the bus told of, in order."""
    path = tree_path(project, TIMELINE)
    return [
        event.hash
        for event in events
        if isinstance(event, TreeHashMoved) and event.path == path
    ]


def _owed_timeline_moves(project: Project) -> list[str]:
    """The hashes of the project's `timeline.json` the bus tells of once the
    transaction commits."""
    return _timeline_moves(
        [
            callback.event
            for callback in after_commit_module._callbacks.get()
            if isinstance(callback, _Delivery)
        ],
        project,
    )


def _created(
    starts: SessionStartService,
    container: ServiceContainer,
    db: DbSession,
    run: models.Session,
) -> models.Session:
    """The start loop's run told to stop once the controller has created the
    Session's headless session: the controller session recorded, the Session
    still `starting`, its Turn not sent."""
    client = container.controller_client()
    create = client.create_headless_session
    handle = LoopHandle(f"start:{run.id}")

    def stopped_once_created(*args: Any) -> Any:
        created = create(*args)
        handle._request_stop()
        return created

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(client, "create_headless_session", stopped_once_created)
        starts.run(run.id, handle)
    run = _read(db, run.id)
    assert run.state_code == SessionState.STARTING
    assert run.controller_session is not None
    return run


class TestTheTimelineFollowsTheRun:
    """A work item's or a job's row in `timeline.json` names its environment,
    its controller session and its Session's state (F74.1): each write that
    gives its run one, or clears or replaces one, or moves its state, moves
    the timeline's hash once it commits, the last hash told the file's as
    committed. A transaction that moves the state as well tells a hash for
    each move, in its order."""

    def test_the_environment_its_start_creates_and_its_session_each_move_it(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        engine_events: list[EngineEvent],
    ) -> None:
        run = _brought_up(starts, session, project)

        brought, rows = _timeline(container, project)
        assert _ran_in(rows, run.id) == (run.environment_id, None)
        assert _timeline_moves(engine_events, project) == [brought]
        heard = len(engine_events)

        run = _created(starts, container, session, run)

        created, rows = _timeline(container, project)
        assert _ran_in(rows, run.id) == (run.environment_id, run.controller_session)
        assert _timeline_moves(engine_events[heard:], project) == [created]
        heard = len(engine_events)

        _run(starts, run)

        started, rows = _timeline(container, project)
        assert rows[run.id]["state"] == "running"
        assert _timeline_moves(engine_events[heard:], project) == [started]

    def test_a_free_environment_its_start_takes_moves_it(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        engine_events: list[EngineEvent],
    ) -> None:
        _free(session, fake)

        run = _brought_up(starts, session, project)

        taken, rows = _timeline(container, project)
        assert _ran_in(rows, run.id) == (FREE, None)
        assert _timeline_moves(engine_events, project) == [taken]

    def test_the_store_a_job_takes_and_its_session_each_move_it(
        self,
        container: ServiceContainer,
        boxing: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        engine_events: list[EngineEvent],
    ) -> None:
        _store(fake)
        _store_tree(fake)
        now = datetime.now(UTC)
        job = models.Session(
            project_id=project.id,
            kind_code="job",
            cwd=STORE_REPO,
            model="opus",
            reasoning_effort="xhigh",
            token_hash=uuid.uuid4().hex,
            state_code=SessionState.HELD,
            turns=1,
            turn_started_at=now,
        )
        session.add(job)
        session.flush()
        session.add(
            Turn(
                session_id=job.id,
                seq=1,
                message=BRIEF,
                started_at=now,
                cause_code=TurnCause.BRIEF,
            )
        )
        container.record_service().place_work(
            project, job, "Setting up the project", trigger=WorkTrigger.SETUP
        )
        boxing.start_brain(session, job, "place the job")
        clear_after_commit_callbacks()
        cut = LoopHandle(f"start:{job.id}")
        cut._request_stop()

        boxing.run(job.id, cut)

        stored, rows = _timeline(container, project)
        assert _ran_in(rows, job.id) == (STORE_ENVIRONMENT_ID, None)
        assert _timeline_moves(engine_events, project) == [stored]
        heard = len(engine_events)

        job = _created(boxing, container, session, job)

        created, rows = _timeline(container, project)
        assert _ran_in(rows, job.id) == (STORE_ENVIRONMENT_ID, job.controller_session)
        assert _timeline_moves(engine_events[heard:], project) == [created]
        heard = len(engine_events)

        _run(boxing, job)

        started, rows = _timeline(container, project)
        assert rows[job.id]["state"] == "running"
        assert _timeline_moves(engine_events[heard:], project) == [started]

    @pytest.mark.parametrize("leaving", [False, True])
    def test_a_fresh_resume_moves_it_with_its_write(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        leaving: bool,
    ) -> None:
        failed = _failed_before_its_first_line(starts, fake, session, project)
        env_id = _env(session, failed.id)
        if leaving:
            fake.remove_environment(env_id)
            _row(session, env_id).last_state = "gone"
            session.flush()
        clear_after_commit_callbacks()

        starts.resume(session, failed.id)

        resumed, rows = _timeline(container, project)
        assert _ran_in(rows, failed.id) == (None if leaving else env_id, None)
        assert _owed_timeline_moves(project)[-1:] == [resumed]

    def test_a_gone_session_its_resume_gives_up_and_the_new_one_each_move_it(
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
        env_id = _env(session, stopped.id)
        fake.restart(env_id)
        fake.set_status(env_id, "running")
        run = starts.resume(session, stopped.id)
        clear_after_commit_callbacks()
        heard = len(engine_events)
        cut = LoopHandle(f"start:{run.id}")
        cut._request_stop()

        starts.run(run.id, cut)

        lost, rows = _timeline(container, project)
        assert _ran_in(rows, run.id) == (env_id, None)
        assert _timeline_moves(engine_events[heard:], project) == [lost]
        heard = len(engine_events)

        run = _created(starts, container, session, run)

        created, rows = _timeline(container, project)
        assert _ran_in(rows, run.id) == (env_id, run.controller_session)
        assert _timeline_moves(engine_events[heard:], project) == [created]
        heard = len(engine_events)

        _run(starts, run)

        resumed, rows = _timeline(container, project)
        assert rows[run.id]["state"] == "running"
        assert _timeline_moves(engine_events[heard:], project) == [resumed]

    def test_a_stop_moves_it_with_the_state(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        run = _running(starts, session, project)
        _, rows = _timeline(container, project)
        assert rows[run.id]["state"] == "running"

        starts.stop(session, run.id, person)

        stopped, rows = _timeline(container, project)
        assert rows[run.id]["state"] == "stopped"
        assert _owed_timeline_moves(project)[-1:] == [stopped]

    def test_a_turn_ended_in_error_moves_it_with_the_state_alone(
        self,
        container: ServiceContainer,
        starts: SessionStartService,
        fake: _Recording,
        session: DbSession,
        project: Project,
        engine_events: list[EngineEvent],
    ) -> None:
        """The relay's write: the Session `failed`, its work item still open,
        so nothing else of the row moves."""
        run = _running(starts, session, project)
        _named(fake, run)
        heard = len(engine_events)

        _turn_ends(starts, fake, run, "error")

        failed, rows = _timeline(container, project)
        assert (rows[run.id]["state"], rows[run.id]["done"]) == ("failed", None)
        assert _timeline_moves(engine_events[heard:], project)[-1:] == [failed]
