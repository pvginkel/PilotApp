"""The store's update, run by the server from its row (F144.3, F170.3 to
F170.5, F172.2; design 5 D2, D4, D6, D7, D9; DB Store Update, assertions 279
to 281, 647 and 648): the stops by Pilot, the act — the store's reset, the
create of `pilot-store` where the record names no store, with the switch of
the store's work to it, or the server's restart of the store, which stops
nothing — the wait for its sidecar's reconcile, the retries of the jobs it
stopped and the lift, each phase written once and in order, through a roll, a
cut and an outage.

`TestRun`, `TestLift`, `TestTimer` and `TestReconciled` call the loop's run,
the tick and the sync's note on the test's session, as their callers do.
`TestSequence` runs the job from the row's commit on a database of its own, as
the supervisor does, on the fake controller and the fake sidecar."""

import json
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from queue import Empty
from typing import Any
from unittest.mock import ANY

import pytest
from dependency_injector import providers
from flask import Flask
from sqlalchemy import func, select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.core_exceptions import ExternalServiceException
from app.database import scoped_session
from app.engine.bus import EngineEvent, ManifestChanged, ProjectChanged, TreeHashMoved
from app.models import (
    Chat,
    Conversation,
    Environment,
    Item,
    Project,
    SaveError,
    StandaloneChat,
    StandaloneChatRun,
    StoreUpdate,
    Turn,
    User,
    Work,
)
from app.models.reference import (
    ChatKind,
    CloseCause,
    EnvironmentUse,
    ErrorKind,
    ModelFamily,
    ProjectState,
    ReasoningEffort,
    RecordKind,
    SessionState,
    StandaloneChatKind,
    StoreUpdateAct,
    TurnCause,
    UserKind,
    WorkTrigger,
)
from app.services.chat_close_service import CLOSED, ChatCloseService
from app.services.container import ServiceContainer
from app.services.controller_shapes import (
    ControllerProblem,
    ControllerProblemType,
    ControllerUnreachable,
    HeadlessCreateRequest,
)
from app.services.environment_pool import EnvironmentPool
from app.services.environment_service import (
    GONE,
    EnvironmentService,
    EnvironmentStartFailed,
)
from app.services.environment_store import (
    NO_STORE,
    STORE_NAME,
    STORE_REPOSITORY,
    recorded_store,
)
from app.services.fake_controller_records import CLIENT_NAME
from app.services.handing import sides
from app.services.job_service import retry_refusal
from app.services.pilot_server import PilotServer
from app.services.relay_service import RelayService
from app.services.session_record_service import read_records
from app.services.session_start_held import RELEASE_KEY, START_JOB
from app.services.session_start_resume import NUDGE_KEY
from app.services.session_start_service import SessionStartService
from app.services.sse_connection_manager import SSEConnection
from app.services.standalone_chat_service import StandaloneChatService
from app.services.standalone_chat_use import EVENT_NAME as CHAT_EVENT
from app.services.start_gate import WorkSlots, queued
from app.services.store_updater import STORE_UPDATE_JOB, StoreUpdater
from app.services.supervisor import JOB_RESTARTS_TOTAL, TIMER_RUNS_TOTAL, LoopHandle
from app.services.turn_end_read_service import TurnEndReadService
from app.utils.after_commit import clear_after_commit_callbacks
from app.utils.lifecycle_coordinator import LifecycleCoordinator
from tests.support.debriefs import give_debrief
from tests.support.environments import (
    ELSEWHERE,
    HAND_MADE_STORE,
    names_the_store,
    store_elsewhere,
    store_environment,
)
from tests.support.fake_controller import ServedFakeController, client_of
from tests.support.fake_sidecar import STORE_ENVIRONMENT_ID, SYNC_TOKEN, FakeSidecar
from tests.support.locks import in_thread, lock_waits
from tests.support.store_updates import hold, lift, stopped_job
from tests.support.supervisor import (
    LogWaiter,
    RoundsHandle,
    Supervise,
    listening,
    metric_value,
    wait_until,
)
from tests.support.working_on import Camp

pytestmark = pytest.mark.usefixtures("store")

STORE_REPO = "/work/PilotProjects"
OTHER_ENV = "example-env-2"
CAMP_FOLDER = "/work/Projects/camp"
TALKED = "conversation-1"
"""An environment of the fleet that is not the store."""
UPDATER_LOGGER = "app.services.store_updater"
START_LOGGER = "app.services.session_start_stops"
MISSPELT_PLAN = b'{"tickets": "MD-9"}\n'
"""A plan the store's sidecar puts, its Save Error held."""


def _built(
    container: ServiceContainer,
    supervise: Supervise,
    *,
    tick: float = 0.05,
    turn_wait: float = 5.0,
) -> tuple[StoreUpdater, SessionStartService, LifecycleCoordinator]:
    """The update and the services it drives on a supervisor of their own,
    as a process of its own has them, the container's from now on."""
    supervisor, coordinator = supervise(container, tick=tick)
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
    pilot_server = PilotServer(None)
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
        controller_outage=container.controller_outage(),
        work_slots=slots,
        usage_halts=container.usage_halts(),
        pilot_server=pilot_server,
        controller_configured=True,
        environment_store=container.environment_store(),
        folder_wait_seconds=1.0,
        folder_retry_seconds=0.05,
    )
    updater = StoreUpdater(
        container=container,
        supervisor=supervisor,
        environment_service=environments,
        session_start_service=starts,
        environment_store=container.environment_store(),
        turn_wait_seconds=turn_wait,
        turn_poll_seconds=0.02,
    )
    container.relay_service.override(providers.Object(relays))
    container.session_start_service.override(providers.Object(starts))
    container.store_updater.override(providers.Object(updater))
    return updater, starts, coordinator


def _fleet(fake: ServedFakeController) -> None:
    """The store in the fleet, running and exempt, with its repo's root on
    its tree; and an environment that is not the store, running too."""
    fake.add_environment(
        STORE_ENVIRONMENT_ID, name="PilotProjects", status="running", exempt=True
    )
    fake.put_file(STORE_ENVIRONMENT_ID, f"{STORE_REPO}/CLAUDE.md", b"# Pilot\n")
    fake.add_environment(OTHER_ENV, name="Example-2", status="running")


def _store_row(db: DbSession) -> Environment:
    """The store the record names, its row with no report of the
    controller's on it yet."""
    return store_environment(
        db, name="PilotProjects", exempt=True, state=None, seen=False
    )


def _hand_made(container: ServiceContainer, db: DbSession, store: Environment) -> None:
    """The record names no store: the store's row is the hand-made store's,
    no use of Pilot's, the one the setting names (F170.2), for every
    service the test builds after this."""
    store.use_code = store.server_created_at = store.repo = None
    db.flush()
    names_the_store(container, STORE_ENVIRONMENT_ID)


def _save_error(db: DbSession, env_id: str) -> SaveError:
    error = SaveError(
        environment_id=env_id,
        path="camp/plan.json",
        kind_code=ErrorKind.PARSE,
        line=3,
        message="the task's id is not unique",
    )
    db.add(error)
    db.flush()
    return error


def _created(db: DbSession) -> Environment:
    """The store the create recorded."""
    created = recorded_store(db)
    assert created is not None and created != STORE_ENVIRONMENT_ID
    return db.get_one(Environment, created, populate_existing=True)


def _person(db: DbSession) -> User:
    person = User(
        kind_code=UserKind.PERSON,
        subject="subject-ada",
        handle="ada",
        name="Ada Example",
        avatar_slot=1,
    )
    db.add(person)
    db.flush()
    return person


def _project(db: DbSession, person: User, slug: str) -> Project:
    opened = Project(
        created_by_user_id=person.id, state_code=ProjectState.OPEN, slug=slug
    )
    db.add(opened)
    db.flush()
    return opened


def _brain(
    container: ServiceContainer,
    db: DbSession,
    project: Project,
    kind: str,
    state: SessionState,
    *,
    controller_session: str | None = None,
    briefed: bool = True,
) -> models.Session:
    """A Chat's Session, a Conversation's or a job's, in the store, in
    `state`: a Chat open, a Conversation open, opened from the store, whose
    row the caller has made, a job placed as the project's setup, its brief
    written as its first Turn when `briefed`."""
    run = models.Session(
        project_id=project.id,
        environment_id=None if controller_session is None else STORE_ENVIRONMENT_ID,
        kind_code=kind,
        cwd=STORE_REPO,
        controller_session=controller_session,
        token_hash=uuid.uuid4().hex,
        state_code=state,
    )
    db.add(run)
    db.flush()
    if kind == "chat":
        db.add(
            Chat(
                id=run.id,
                project_id=project.id,
                session_kind_code="chat",
                kind_code=ChatKind.PROJECT,
            )
        )
    elif kind == "conversation":
        db.add(
            Conversation(
                id=run.id,
                project_id=project.id,
                session_kind_code="conversation",
                caller_environment_id=STORE_ENVIRONMENT_ID,
            )
        )
    else:
        container.record_service().place_work(
            project, run, "Setting up the project", trigger=WorkTrigger.SETUP
        )
    if briefed:
        now = datetime.now(UTC)
        db.add(
            Turn(
                session_id=run.id,
                seq=1,
                message="Hi",
                started_at=now,
                cause_code=TurnCause.BRIEF,
            )
        )
        run.turns, run.turn_started_at = 1, now
    db.flush()
    return run


def _work_item(db: DbSession, project: Project) -> models.Session:
    """A work item running in an environment that is not the store."""
    db.add(Environment(id=OTHER_ENV, name="Example-2", exempt=False))
    db.flush()
    run = models.Session(
        project_id=project.id,
        environment_id=OTHER_ENV,
        kind_code="work",
        cwd="/work/Example",
        token_hash=uuid.uuid4().hex,
        state_code=SessionState.RUNNING,
    )
    db.add(run)
    db.flush()
    return run


def _pilot_id(db: DbSession) -> uuid.UUID:
    return db.scalars(select(User.id).where(User.kind_code == UserKind.AGENT)).one()


def _update(db: DbSession, update_id: int) -> StoreUpdate:
    return db.get_one(StoreUpdate, update_id, populate_existing=True)


def _session(db: DbSession, run_id: uuid.UUID) -> models.Session:
    return db.get_one(models.Session, run_id, populate_existing=True)


def _run(updater: StoreUpdater, handle: LoopHandle | None = None) -> None:
    """The loop's run, as its loop calls it."""
    updater.run(handle or LoopHandle(STORE_UPDATE_JOB))
    clear_after_commit_callbacks()


def _tick(updater: StoreUpdater, container: ServiceContainer) -> None:
    """The timer's tick, as the supervisor runs it: in a transaction, whose
    after-commit callbacks run at its end."""
    with scoped_session(container) as db:
        updater.run_timer(db)


def _asked(updater: StoreUpdater, monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Each loop its supervisor is asked for from now on."""
    asked: list[str] = []
    supervisor = updater._supervisor
    start_loop = supervisor.start_loop

    def recording(
        job: str, run: Any, key: str | int | None = None, *, again: bool = False
    ) -> bool:
        asked.append(job if key is None else f"{job}:{key}")
        return start_loop(job, run, key, again=again)

    monkeypatch.setattr(supervisor, "start_loop", recording)
    return asked


def _tells(container: ServiceContainer) -> list[None]:
    """One entry for each time the conditions are told from now on."""
    told: list[None] = []
    container.condition_service().subscribe(lambda: told.append(None))
    return told


@pytest.fixture
def fake(container: ServiceContainer) -> Iterator[ServedFakeController]:
    served = ServedFakeController(keepalive_seconds=0.2)
    client_of(container, served)
    _fleet(served)
    try:
        yield served
    finally:
        served.close()


@pytest.fixture
def updater(
    container: ServiceContainer, fake: ServedFakeController, supervise: Supervise
) -> StoreUpdater:
    """The update on the test's session, its turn wait 0.1 s; no loop of its
    ever runs."""
    return _built(container, supervise, turn_wait=0.1)[0]


@pytest.fixture
def camp(session: DbSession) -> Project:
    return _project(session, _person(session), "camp")


class TestRun:
    def test_it_stops_the_stores_jobs_and_chats_by_pilot_resets_the_store_alone_and_waits_for_the_sync(
        self,
        container: ServiceContainer,
        updater: StoreUpdater,
        fake: ServedFakeController,
        session: DbSession,
        camp: Project,
    ) -> None:
        chat = _brain(container, session, camp, "chat", SessionState.RUNNING)
        starting = _brain(container, session, camp, "job", SessionState.STARTING)
        held = _brain(container, session, camp, "job", SessionState.HELD, briefed=False)
        work = _work_item(session, camp)
        update = hold(session)

        _run(updater)

        update = _update(session, update.id)
        pilot = _pilot_id(session)
        for stopped in (_session(session, chat.id), _session(session, starting.id)):
            assert (stopped.state_code, stopped.stopped_by_user_id) == (
                SessionState.STOPPED,
                pilot,
            )
            assert stopped.stopped_at is not None
            assert update.made_at <= stopped.stopped_at
            assert update.stopped_at is not None
            assert stopped.stopped_at <= update.stopped_at
        # The chat's turn is its relay's to end; none runs here, so the wait
        # ran to its bound.
        assert _session(session, chat.id).turn_ended_at is None
        assert session.get_one(Chat, chat.id).closed_at is None
        assert _session(session, held.id).state_code == SessionState.HELD
        assert _session(session, work.id).state_code == SessionState.RUNNING
        assert update.acted_at is not None and update.stopped_at < update.acted_at
        assert (update.reconciled_at, update.lifted_at, update.error) == (
            None,
            None,
            None,
        )
        assert fake.environment(STORE_ENVIRONMENT_ID).resets == 1
        assert fake.environment(STORE_ENVIRONMENT_ID).status == "running"
        assert fake.environment(OTHER_ENV).resets == 0

    def test_it_stops_a_running_conversation_by_pilot_and_waits_for_its_turn(
        self,
        container: ServiceContainer,
        updater: StoreUpdater,
        fake: ServedFakeController,
        session: DbSession,
        camp: Project,
    ) -> None:
        """DB 279, 335: stopped as a Chat is, and left open."""
        talk = _brain(container, session, camp, "conversation", SessionState.RUNNING)
        update = hold(session)
        handle = RoundsHandle(STORE_UPDATE_JOB, lambda waits: None)

        _run(updater, handle)

        update = _update(session, update.id)
        stopped = _session(session, talk.id)
        assert (stopped.state_code, stopped.stopped_by_user_id) == (
            SessionState.STOPPED,
            _pilot_id(session),
        )
        assert update.stopped_at is not None and update.acted_at is not None
        # Its turn is its relay's to end; none runs here, so the wait ran.
        assert stopped.turn_ended_at is None
        assert handle.waits > 0
        assert session.get_one(Conversation, talk.id).closed_at is None

    @pytest.mark.parametrize("where", ELSEWHERE)
    @pytest.mark.parametrize("kind", ["job", "chat", "conversation"])
    def test_it_stops_and_waits_for_the_sessions_of_a_store_the_record_does_not_name(
        self,
        container: ServiceContainer,
        supervise: Supervise,
        fake: ServedFakeController,
        session: DbSession,
        camp: Project,
        where: str,
        kind: str,
    ) -> None:
        """The store is every Environment that is or was it (DB decision
        96): the hand-made one, and one the record named and lost, whose
        Sessions a create leaves where they are (P-558); a work item, in an
        environment of its own, is not."""
        env_id = store_elsewhere(container, session, where)
        fake.add_environment(
            HAND_MADE_STORE, name="PilotProjects-hand-made", status="running"
        )
        updater = _built(container, supervise, turn_wait=0.1)[0]
        run = _brain(container, session, camp, kind, SessionState.RUNNING)
        run.environment_id, run.controller_session = env_id, "claude-chat"
        work = _work_item(session, camp)
        update = hold(session)
        handle = RoundsHandle(STORE_UPDATE_JOB, lambda waits: None)

        _run(updater, handle)

        stopped = _session(session, run.id)
        assert (stopped.state_code, stopped.stopped_by_user_id) == (
            SessionState.STOPPED,
            _pilot_id(session),
        )
        # Its turn is its relay's to end; none runs here, so the wait ran.
        assert stopped.turn_ended_at is None
        assert handle.waits > 0
        assert _update(session, update.id).stopped_at is not None
        assert _session(session, work.id).state_code == SessionState.RUNNING

    def test_it_waits_for_no_turn_of_a_work_item_stopped_in_an_environment_of_its_own(
        self,
        updater: StoreUpdater,
        session: DbSession,
        camp: Project,
    ) -> None:
        """A work item stopped by a person during the update, its turn still
        in flight, is no Session of the store's (DB decision 96)."""
        work = _work_item(session, camp)
        update = hold(session)
        now = datetime.now(UTC)
        work.state_code, work.stopped_at = SessionState.STOPPED, now
        work.stopped_by_user_id = camp.created_by_user_id
        work.turns, work.turn_started_at = 1, now
        session.flush()
        handle = RoundsHandle(STORE_UPDATE_JOB, lambda waits: None)

        _run(updater, handle)

        assert handle.waits == 0
        assert _session(session, work.id).turn_ended_at is None
        assert _update(session, update.id).stopped_at is not None

    def test_a_store_no_report_has_reached_takes_the_controllers_first(
        self,
        updater: StoreUpdater,
        fake: ServedFakeController,
        session: DbSession,
        store: Environment,
    ) -> None:
        """No brain session has started there and its sidecar never synced:
        the reset locks the row the report has reached (DB 279)."""
        update = hold(session)

        _run(updater)

        assert _update(session, update.id).acted_at is not None
        session.refresh(store)
        assert (store.name, store.exempt) == ("PilotProjects", True)
        assert fake.environment(STORE_ENVIRONMENT_ID).resets == 1

    def test_while_the_record_names_none_it_resets_the_settings_store(
        self,
        container: ServiceContainer,
        supervise: Supervise,
        fake: ServedFakeController,
        session: DbSession,
        store: Environment,
    ) -> None:
        """F170.2: the hand-made store, before the switch, its row made from
        the controller's report on Pilot's first touch."""
        store.last_state = GONE
        session.flush()
        names_the_store(container, OTHER_ENV)
        updater = _built(container, supervise)[0]
        update = hold(session)

        _run(updater)

        assert _update(session, update.id).acted_at is not None
        row = session.get_one(Environment, OTHER_ENV)
        assert (row.use_code, row.name) == (None, "Example-2")
        assert fake.environment(OTHER_ENV).resets == 1
        assert fake.environment(STORE_ENVIRONMENT_ID).resets == 0

    def test_with_no_store_the_reset_is_the_updates_error(
        self,
        updater: StoreUpdater,
        fake: ServedFakeController,
        session: DbSession,
        store: Environment,
    ) -> None:
        store.last_state = GONE
        session.flush()
        update = hold(session)

        with pytest.raises(ExternalServiceException):
            _run(updater)

        update = _update(session, update.id)
        assert update.acted_at is None
        assert update.error == (
            f"Cannot reset the store because external service failed: {NO_STORE}"
        )
        assert fake.environment(STORE_ENVIRONMENT_ID).resets == 0

    def test_a_session_gone_running_since_the_stops_is_stopped_before_stopped_at(
        self,
        container: ServiceContainer,
        updater: StoreUpdater,
        fake: ServedFakeController,
        session: DbSession,
        camp: Project,
    ) -> None:
        """A start whose gate read came before the update's commit commits
        `starting` after it."""
        _brain(container, session, camp, "chat", SessionState.RUNNING)
        update = hold(session)
        late: list[models.Session] = []

        def started_late(waits: int) -> None:
            if waits == 1:
                late.append(
                    _brain(
                        container,
                        session,
                        _project(
                            session,
                            session.get_one(User, camp.created_by_user_id),
                            "soup",
                        ),
                        "chat",
                        SessionState.STARTING,
                    )
                )

        _run(updater, RoundsHandle(STORE_UPDATE_JOB, started_late))

        (started,) = late
        stopped = _session(session, started.id)
        update = _update(session, update.id)
        assert stopped.state_code == SessionState.STOPPED
        assert stopped.stopped_at is not None and update.stopped_at is not None
        assert stopped.stopped_at <= update.stopped_at

    def test_a_lift_asked_during_the_wait_writes_no_later_phase(
        self,
        container: ServiceContainer,
        updater: StoreUpdater,
        fake: ServedFakeController,
        session: DbSession,
        camp: Project,
    ) -> None:
        _brain(container, session, camp, "chat", SessionState.RUNNING)
        update = hold(session)

        def lift_asked(waits: int) -> None:
            container.store_update_service().request_lift()

        _run(updater, RoundsHandle(STORE_UPDATE_JOB, lift_asked))

        update = _update(session, update.id)
        assert (update.stopped_at, update.acted_at, update.reconciled_at) == (
            None,
            None,
            None,
        )
        assert update.lifted_at is not None
        assert fake.environment(STORE_ENVIRONMENT_ID).resets == 0

    def test_a_lift_asked_before_the_stop_stops_nothing(
        self,
        container: ServiceContainer,
        updater: StoreUpdater,
        fake: ServedFakeController,
        session: DbSession,
        camp: Project,
    ) -> None:
        chat = _brain(container, session, camp, "chat", SessionState.RUNNING)
        update = hold(session)
        container.store_update_service().request_lift()

        _run(updater)

        assert _session(session, chat.id).state_code == SessionState.RUNNING
        update = _update(session, update.id)
        assert (update.stopped_at, update.acted_at) == (None, None)
        assert update.lifted_at is not None

    def test_a_reset_refused_is_the_rows_error_raised_for_the_backoff_and_cleared_at_the_next(
        self,
        updater: StoreUpdater,
        fake: ServedFakeController,
        session: DbSession,
    ) -> None:
        """A store that lost its exemption meets the node's cap (design 5's
        Risks): the controller's reason whole on the row, tried again."""
        fake.set_exempt(STORE_ENVIRONMENT_ID, False)
        fake.capped(STORE_ENVIRONMENT_ID)
        update = hold(session)

        with pytest.raises(EnvironmentStartFailed) as raised:
            _run(updater)

        failed = _update(session, update.id)
        assert failed.error == str(raised.value)
        assert "the controller refused its reset" in failed.error
        assert failed.stopped_at is not None and failed.acted_at is None
        fake.capped(STORE_ENVIRONMENT_ID, on=False)

        _run(updater)

        reset = _update(session, update.id)
        assert reset.acted_at is not None and reset.error is None

    def test_a_reset_settled_other_than_running_is_the_rows_error(
        self,
        updater: StoreUpdater,
        fake: ServedFakeController,
        session: DbSession,
    ) -> None:
        fake.settle_starts(STORE_ENVIRONMENT_ID, "error")
        update = hold(session)

        with pytest.raises(EnvironmentStartFailed):
            _run(updater)

        failed = _update(session, update.id)
        assert failed.error is not None and failed.error.endswith("it settled error")
        assert failed.acted_at is None

    def test_a_controller_that_does_not_answer_writes_no_error(
        self,
        updater: StoreUpdater,
        fake: ServedFakeController,
        session: DbSession,
    ) -> None:
        update = hold(session)
        update.error = "the store's reset settled error"
        session.flush()
        fake.outage()

        with pytest.raises(ControllerUnreachable):
            _run(updater)

        waiting = _update(session, update.id)
        # The last failure was cleared at this attempt, and the outage
        # writes none.
        assert (waiting.acted_at, waiting.error) == (None, None)
        assert waiting.stopped_at is not None

    def test_it_waits_for_the_sync_writing_nothing(
        self,
        updater: StoreUpdater,
        fake: ServedFakeController,
        session: DbSession,
    ) -> None:
        update = hold(session)
        update.stopped_at = update.acted_at = datetime.now(UTC)
        session.flush()

        _run(updater)

        waiting = _update(session, update.id)
        assert (waiting.reconciled_at, waiting.lifted_at) == (None, None)
        assert fake.environment(STORE_ENVIRONMENT_ID).resets == 0

    @pytest.mark.parametrize("asked", [False, True], ids=["reconciled", "lift asked"])
    def test_the_lift_releases_the_held_starts_sends_the_nudges_and_tells_the_conditions(
        self,
        container: ServiceContainer,
        updater: StoreUpdater,
        session: DbSession,
        monkeypatch: pytest.MonkeyPatch,
        asked: bool,
    ) -> None:
        update = hold(session)
        update.stopped_at = update.acted_at = datetime.now(UTC)
        if asked:
            update.lift_requested_at = datetime.now(UTC)
        else:
            update.reconciled_at = datetime.now(UTC)
        session.flush()
        loops = _asked(updater, monkeypatch)
        told = _tells(container)

        updater.run(LoopHandle(STORE_UPDATE_JOB))

        lifted = _update(session, update.id)
        assert lifted.lifted_at is not None
        assert lifted.lifted_at >= (lifted.reconciled_at or lifted.lift_requested_at)
        assert f"{START_JOB}:{RELEASE_KEY}" in loops
        assert f"{START_JOB}:{NUDGE_KEY}" in loops
        assert told == [None]


class TestCreate:
    """The act `create`, where the record names no store (F170.3 to F170.5;
    DB 647)."""

    def test_it_creates_pilot_store_moves_the_stores_work_to_it_and_stops_the_one_it_replaces(
        self,
        container: ServiceContainer,
        supervise: Supervise,
        fake: ServedFakeController,
        session: DbSession,
        camp: Project,
        store: Environment,
    ) -> None:
        _hand_made(container, session, store)
        store.server_started_at = datetime.now(UTC)
        updater = _built(container, supervise, turn_wait=0.1)[0]
        job = _brain(
            container, session, camp, "job", SessionState.RUNNING, briefed=False
        )
        job.environment_id, job.controller_session = STORE_ENVIRONMENT_ID, "claude-job"
        ended = _brain(
            container,
            session,
            camp,
            "chat",
            SessionState.ENDED,
            controller_session="claude-ended",
        )
        # Its chat closed: one chat of a project is open at a time.
        closed = session.get_one(Chat, ended.id)
        closed.closed_at, closed.close_cause_code = (
            datetime.now(UTC),
            CloseCause.FINISHED,
        )
        session.flush()
        chat = _brain(
            container,
            session,
            camp,
            "chat",
            SessionState.IDLE,
            controller_session="claude-chat",
        )
        talk = _brain(
            container,
            session,
            camp,
            "conversation",
            SessionState.STOPPED,
            controller_session="claude-talk",
        )
        work = _work_item(session, camp)
        _save_error(session, STORE_ENVIRONMENT_ID)
        kept = _save_error(session, OTHER_ENV)
        update = hold(session, StoreUpdateAct.CREATE)

        _run(updater)

        created = _created(session)
        assert (created.use_code, created.repo, created.name) == (
            EnvironmentUse.STORE,
            STORE_REPOSITORY,
            STORE_NAME,
        )
        assert created.server_created_at is not None
        made = fake.environment(created.id)
        assert (made.repo, made.name, made.managed_by, made.status) == (
            STORE_REPOSITORY,
            STORE_NAME,
            CLIENT_NAME,
            "running",
        )
        for run_id in (job.id, chat.id, talk.id):
            moved = _session(session, run_id)
            assert (moved.environment_id, moved.controller_session) == (
                created.id,
                None,
            )
        assert (
            _session(session, ended.id).environment_id,
            ended.controller_session,
        ) == (
            created.id,
            "claude-ended",
        )
        assert _session(session, job.id).state_code == SessionState.STOPPED
        assert _session(session, work.id).environment_id == OTHER_ENV
        assert session.scalars(select(SaveError)).all() == [kept]
        replaced = fake.environment(STORE_ENVIRONMENT_ID)
        assert (replaced.status, replaced.resets) == ("stopped", 0)
        session.refresh(store)
        assert (store.use_code, store.server_started_at) == (None, None)
        update = _update(session, update.id)
        assert update.stopped_at is not None and update.acted_at is not None
        assert update.stopped_at < update.acted_at
        assert (update.reconciled_at, update.error) == (None, None)
        assert fake.calls.count("POST /environments") == 1
        assert fake.calls.index(
            f"POST /environments/{STORE_ENVIRONMENT_ID}/stop"
        ) < fake.calls.index("POST /environments")

    def test_a_stages_first_create_replaces_none(
        self,
        updater: StoreUpdater,
        fake: ServedFakeController,
        session: DbSession,
        store: Environment,
    ) -> None:
        """The record's store gone and no setting: a new stage's first store
        (DB 645)."""
        store.last_state = GONE
        session.flush()
        update = hold(session, StoreUpdateAct.CREATE)

        _run(updater)

        assert _update(session, update.id).acted_at is not None
        assert _created(session).use_code == EnvironmentUse.STORE
        assert fake.environment(STORE_ENVIRONMENT_ID).status == "running"
        assert [call for call in fake.calls if call.endswith("/stop")] == []

    def test_it_waits_for_the_turns_the_stop_of_the_one_it_replaces_ends(
        self,
        container: ServiceContainer,
        supervise: Supervise,
        fake: ServedFakeController,
        session: DbSession,
        camp: Project,
        store: Environment,
    ) -> None:
        """A turn its stop by Pilot interrupted, still in flight past the
        wait: its relay ends it at the store's stop, before the switch moves
        its Session, whose relay could end it no more."""
        _hand_made(container, session, store)
        updater = _built(container, supervise, turn_wait=0.1)[0]
        chat = _brain(
            container,
            session,
            camp,
            "chat",
            SessionState.RUNNING,
            controller_session="claude-chat",
        )
        hold(session, StoreUpdateAct.CREATE)
        created_while_in_flight: list[bool] = []

        def relayed(waits: int) -> None:
            if fake.environment(STORE_ENVIRONMENT_ID).status != "stopped":
                return
            run = _session(session, chat.id)
            created_while_in_flight.append(recorded_store(session) is not None)
            if run.turn_ended_at is None:
                run.turn_ended_at = datetime.now(UTC)
                session.flush()

        handle = RoundsHandle(STORE_UPDATE_JOB, relayed)

        _run(updater, handle)

        assert created_while_in_flight[:1] == [False]
        assert _session(session, chat.id).environment_id == _created(session).id

    def test_resumed_after_its_202_it_creates_and_stops_nothing_more(
        self,
        container: ServiceContainer,
        supervise: Supervise,
        fake: ServedFakeController,
        session: DbSession,
        store: Environment,
    ) -> None:
        """Cut after the transaction that took its `202`: it waits on the
        store that `202` recorded (DB 647)."""
        _hand_made(container, session, store)
        updater = _built(container, supervise)[0]
        fake.add_environment(
            "pvginkel-pilotprojects-7d40c1",
            name=STORE_NAME,
            repo=STORE_REPOSITORY,
            status="running",
        )
        store_environment(
            session,
            "pvginkel-pilotprojects-7d40c1",
            name=STORE_NAME,
            state="provisioning",
        )
        update = hold(session, StoreUpdateAct.CREATE)
        update.stopped_at = datetime.now(UTC)
        session.flush()

        _run(updater)

        assert _update(session, update.id).acted_at is not None
        assert "POST /environments" not in fake.calls
        assert [call for call in fake.calls if call.endswith("/stop")] == []
        assert fake.environment(STORE_ENVIRONMENT_ID).status == "running"

    def test_a_name_the_fleet_holds_is_the_rows_error_and_never_a_second_name(
        self,
        container: ServiceContainer,
        supervise: Supervise,
        fake: ServedFakeController,
        session: DbSession,
        store: Environment,
    ) -> None:
        _hand_made(container, session, store)
        updater = _built(container, supervise)[0]
        fake.add_environment("pvginkel-other-1", name=STORE_NAME)
        update = hold(session, StoreUpdateAct.CREATE)

        with pytest.raises(ControllerProblem) as raised:
            _run(updater)

        assert raised.value.problem_type is ControllerProblemType.NAME_CONFLICT
        failed = _update(session, update.id)
        assert failed.error == str(raised.value)
        assert failed.acted_at is None
        assert recorded_store(session) is None
        assert fake.calls.count("POST /environments") == 1

    def test_a_create_refused_at_the_nodes_cap_is_made_once_room_is_made(
        self,
        container: ServiceContainer,
        supervise: Supervise,
        fake: ServedFakeController,
        session: DbSession,
        store: Environment,
    ) -> None:
        """KubeCoder counts a create before it reads the new store's
        exemption (F170.3): the room made stops the operator's idle one."""
        _hand_made(container, session, store)
        updater = _built(container, supervise)[0]
        fake.capped()
        update = hold(session, StoreUpdateAct.CREATE)

        _run(updater)

        assert _update(session, update.id).acted_at is not None
        assert _created(session).name == STORE_NAME
        assert fake.environment(OTHER_ENV).status == "stopped"
        assert fake.calls.count("POST /environments") == 2

    @pytest.mark.parametrize("room", ["nothing to stop", "refused again"])
    def test_a_create_refused_at_the_nodes_cap_room_does_not_lift_is_the_rows_error(
        self,
        container: ServiceContainer,
        supervise: Supervise,
        fake: ServedFakeController,
        session: DbSession,
        store: Environment,
        room: str,
    ) -> None:
        _hand_made(container, session, store)
        updater = _built(container, supervise)[0]
        if room == "nothing to stop":
            fake.set_status(OTHER_ENV, "stopped")
            fake.capped()
        else:
            fake.capped(max_environments=0)
        update = hold(session, StoreUpdateAct.CREATE)

        with pytest.raises(ControllerProblem) as raised:
            _run(updater)

        assert raised.value.problem_type is ControllerProblemType.ADMISSION_BLOCKED
        assert _update(session, update.id).error == str(raised.value)
        assert recorded_store(session) is None

    def test_a_create_settled_other_than_running_is_the_rows_error_and_is_made_once(
        self,
        updater: StoreUpdater,
        fake: ServedFakeController,
        session: DbSession,
        store: Environment,
    ) -> None:
        store.last_state = GONE
        session.flush()
        fake.settle_creates("error")
        update = hold(session, StoreUpdateAct.CREATE)

        with pytest.raises(EnvironmentStartFailed):
            _run(updater)

        failed = _update(session, update.id)
        assert failed.error is not None and failed.error.endswith("it settled error")
        assert failed.acted_at is None
        created = _created(session).id

        with pytest.raises(EnvironmentStartFailed):
            _run(updater)

        assert _created(session).id == created
        assert fake.calls.count("POST /environments") == 1

    def test_a_later_reset_resets_the_new_store_never_the_one_it_replaced(
        self,
        container: ServiceContainer,
        supervise: Supervise,
        fake: ServedFakeController,
        session: DbSession,
        store: Environment,
    ) -> None:
        """The store it replaced is never started, reset or stopped again
        (F170.5; DB 647)."""
        _hand_made(container, session, store)
        updater = _built(container, supervise)[0]
        created = hold(session, StoreUpdateAct.CREATE)
        _run(updater)
        lift(session, _update(session, created.id))
        calls = len(fake.calls)
        reset = hold(session)

        _run(updater)

        assert _update(session, reset.id).acted_at is not None
        new = _created(session).id
        assert fake.environment(new).resets == 1
        assert all(STORE_ENVIRONMENT_ID not in call for call in fake.calls[calls:])

    def test_a_chat_opened_before_the_switch_goes_on_with_its_conversation_in_the_new_store(
        self,
        container: ServiceContainer,
        supervise: Supervise,
        fake: ServedFakeController,
        session: DbSession,
        camp: Project,
        store: Environment,
    ) -> None:
        """Its next message re-creates its session in the new store, resuming
        the conversation it held in the one replaced (F170.4)."""
        _hand_made(container, session, store)
        updater, starts, _ = _built(container, supervise, turn_wait=0.1)
        person = session.get_one(User, camp.created_by_user_id)
        fake.put_file(STORE_ENVIRONMENT_ID, f"{CAMP_FOLDER}/plan.json", b"{}")
        chats = container.chat_service()
        first = chats.send(camp.id, person, "One")
        clear_after_commit_callbacks()
        starts.run(first.session_id, LoopHandle(f"start:{first.session_id}"))
        clear_after_commit_callbacks()
        run = _session(session, first.session_id)
        assert run.controller_session is not None
        fake.play(
            STORE_ENVIRONMENT_ID,
            run.controller_session,
            [json.dumps({"type": "system", "subtype": "init", "session_id": TALKED})],
        )
        fake.finish(STORE_ENVIRONMENT_ID, run.controller_session, "success", "Done.")
        container.relay_service().relay(run.id, LoopHandle(f"relay:{run.id}"))
        clear_after_commit_callbacks()
        assert _session(session, run.id).conversation_id == TALKED
        update = hold(session, StoreUpdateAct.CREATE)
        _run(updater)
        lift(session, _update(session, update.id))
        new = _created(session).id
        fake.put_file(new, f"{STORE_REPO}/CLAUDE.md", b"# Pilot\n")
        fake.put_file(new, f"{CAMP_FOLDER}/plan.json", b"{}")

        second = chats.send(camp.id, person, "Two")

        assert (second.session_id, second.seq, second.error) == (run.id, 2, None)
        [resumed] = fake.sessions(new)
        assert resumed.session_id == TALKED
        run = _session(session, run.id)
        assert (run.environment_id, run.controller_session) == (new, resumed.name)

    def test_its_switch_waits_for_a_sync_call_of_the_one_it_replaces_and_deletes_its_save_errors(
        self,
        committed_app: Flask,
        committed_fake: ServedFakeController,
        supervise: Supervise,
    ) -> None:
        """A put of the store it replaces, let through before the switch, keys
        its Save Error under that store, which the switch deletes, never under
        the new one (DB 647)."""
        container = committed_app.container
        with scoped_session(container) as db:
            _project(db, _person(db), "camp")
            _hand_made(container, db, store_environment(db))
            hold(db, StoreUpdateAct.CREATE)
        updater = _built(container, supervise)[0]

        with scoped_session(container):
            sync = container.sync_service()
            sync.admit(f"Bearer {SYNC_TOKEN}", STORE_ENVIRONMENT_ID, "2")
            creating = in_thread(lambda: _run(updater))
            wait_until(
                lambda: lock_waits(container) == 1, "the switch waiting for the call"
            )
            assert "POST /environments" in committed_fake.calls
            assert sync.put("camp/plan.json", MISSPELT_PLAN, None, None).held

        creating.result()
        with scoped_session(container) as db:
            assert recorded_store(db) not in (None, STORE_ENVIRONMENT_ID)
            assert db.scalars(select(SaveError)).all() == []


def _pod(fake: ServedFakeController) -> datetime:
    """The `startedAt` of the store's pod at the fake."""
    started_at = fake.environment(STORE_ENVIRONMENT_ID).pod_started_at
    assert started_at is not None
    return started_at


def _restarts(fake: ServedFakeController) -> list[str]:
    return [
        call
        for call in fake.calls
        if call.startswith(f"POST /environments/{STORE_ENVIRONMENT_ID}/restart")
    ]


class TestRestart:
    """The act `restart`, the server's when the store's images drift (F172.2;
    DB 279, 281, 648): no stop, the store's work read again under the row's
    lock, the store restarted onto a new pod, and its sidecar's next manifest
    awaited."""

    def test_it_restarts_the_store_onto_a_new_pod_stopping_nothing_and_asks_for_a_manifest(
        self,
        container: ServiceContainer,
        updater: StoreUpdater,
        fake: ServedFakeController,
        session: DbSession,
        camp: Project,
        engine_events: list[EngineEvent],
    ) -> None:
        idle = _brain(container, session, camp, "chat", SessionState.IDLE)
        held = _brain(container, session, camp, "job", SessionState.HELD, briefed=False)
        work = _work_item(session, camp)
        old = _pod(fake)
        update = hold(session, StoreUpdateAct.RESTART)

        _run(updater)

        restarted = _update(session, update.id)
        assert restarted.acted_at is not None
        assert restarted.acted_at >= restarted.made_at
        assert (
            restarted.stopped_at,
            restarted.reconciled_at,
            restarted.lifted_at,
            restarted.error,
        ) == (None, None, None, None)
        assert _restarts(fake) == [
            f"POST /environments/{STORE_ENVIRONMENT_ID}/restart"
            "?wait=settled&waitMs=3600000"
        ]
        assert _pod(fake) > old
        assert fake.environment(STORE_ENVIRONMENT_ID).status == "running"
        assert fake.environment(STORE_ENVIRONMENT_ID).resets == 0
        assert _session(session, idle.id).state_code == SessionState.IDLE
        assert _session(session, held.id).state_code == SessionState.HELD
        assert _session(session, work.id).state_code == SessionState.RUNNING
        # Nothing in a manifest marks a restart: the sidecar is asked for one
        # after `acted_at`.
        assert ManifestChanged() in engine_events

    def test_while_the_record_names_none_it_restarts_the_settings_store(
        self,
        container: ServiceContainer,
        supervise: Supervise,
        fake: ServedFakeController,
        session: DbSession,
        store: Environment,
    ) -> None:
        """F170.2: the hand-made store, before the switch, with no row: its
        row made from the controller's report before the restart, whose
        claim check locks it."""
        store.last_state = GONE
        session.flush()
        names_the_store(container, OTHER_ENV)
        updater = _built(container, supervise)[0]
        update = hold(session, StoreUpdateAct.RESTART)

        _run(updater)

        restarted = _update(session, update.id)
        assert (restarted.acted_at is not None, restarted.error) == (True, None)
        row = session.get_one(Environment, OTHER_ENV)
        assert (row.use_code, row.name) == (None, "Example-2")
        assert [call for call in fake.calls if "/restart" in call] == [
            f"POST /environments/{OTHER_ENV}/restart?wait=settled&waitMs=3600000"
        ]

    @pytest.mark.parametrize("kind", ["job", "chat", "conversation"])
    @pytest.mark.parametrize("state", [SessionState.RUNNING, SessionState.STARTING])
    def test_the_stores_work_under_way_at_its_read_lifts_it_with_no_restart(
        self,
        container: ServiceContainer,
        updater: StoreUpdater,
        fake: ServedFakeController,
        session: DbSession,
        camp: Project,
        monkeypatch: pytest.MonkeyPatch,
        kind: str,
        state: SessionState,
    ) -> None:
        """A start begun just before the update is `starting`, not `held`."""
        update = hold(session, StoreUpdateAct.RESTART)
        run = _brain(container, session, camp, kind, state)
        old = _pod(fake)
        loops = _asked(updater, monkeypatch)
        told = _tells(container)

        _run(updater)

        lifted = _update(session, update.id)
        assert lifted.lifted_at is not None
        assert (
            lifted.stopped_at,
            lifted.acted_at,
            lifted.reconciled_at,
            lifted.error,
        ) == (None, None, None, None)
        assert _restarts(fake) == []
        assert _pod(fake) == old
        assert _session(session, run.id).state_code == state
        assert f"{START_JOB}:{RELEASE_KEY}" in loops
        assert told == [None]

    def test_a_restart_refused_is_the_rows_error_raised_for_the_backoff_and_cleared_at_the_next(
        self,
        updater: StoreUpdater,
        fake: ServedFakeController,
        session: DbSession,
    ) -> None:
        fake.set_status(STORE_ENVIRONMENT_ID, "stopped")
        update = hold(session, StoreUpdateAct.RESTART)

        with pytest.raises(ControllerProblem) as raised:
            _run(updater)

        failed = _update(session, update.id)
        assert failed.error == str(raised.value)
        assert raised.value.problem_type is ControllerProblemType.CONFLICT
        assert failed.acted_at is None and failed.lifted_at is None
        fake.set_status(STORE_ENVIRONMENT_ID, "running")

        _run(updater)

        restarted = _update(session, update.id)
        assert restarted.acted_at is not None and restarted.error is None

    def test_a_new_pod_settled_other_than_running_is_the_rows_error(
        self,
        updater: StoreUpdater,
        fake: ServedFakeController,
        session: DbSession,
    ) -> None:
        fake.settle_starts(STORE_ENVIRONMENT_ID, "error")
        update = hold(session, StoreUpdateAct.RESTART)

        with pytest.raises(ExternalServiceException, match="its new pod settled error"):
            _run(updater)

        failed = _update(session, update.id)
        assert failed.error is not None and "its new pod settled error" in failed.error
        assert failed.acted_at is None

    def test_a_lift_asked_before_its_act_restarts_nothing(
        self,
        updater: StoreUpdater,
        fake: ServedFakeController,
        session: DbSession,
    ) -> None:
        update = hold(session, StoreUpdateAct.RESTART)
        update.lift_requested_at = datetime.now(UTC)
        session.flush()

        _run(updater)

        lifted = _update(session, update.id)
        assert lifted.lifted_at is not None and lifted.acted_at is None
        assert _restarts(fake) == []

    def test_its_lift_retries_no_job(
        self,
        container: ServiceContainer,
        updater: StoreUpdater,
        session: DbSession,
        camp: Project,
    ) -> None:
        """A job stopped by Pilot at an earlier update, left to a person's
        Retry, is not the restart's (DB 280, 281)."""
        earlier = datetime.now(UTC) - timedelta(minutes=5)
        job = stopped_job(container, session, camp, earlier)
        update = hold(session, StoreUpdateAct.RESTART)
        update.acted_at = update.reconciled_at = datetime.now(UTC)
        session.flush()
        jobs = _jobs(session)

        _run(updater)

        assert _update(session, update.id).lifted_at is not None
        assert _jobs(session) == jobs
        assert _retry_of(session, job) is None

    def test_the_timer_runs_it_until_it_waits_for_the_sync(
        self,
        updater: StoreUpdater,
        session: DbSession,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        loops = _asked(updater, monkeypatch)
        update = hold(session, StoreUpdateAct.RESTART)

        updater.run_timer(session)
        assert loops == [STORE_UPDATE_JOB]
        update.acted_at = datetime.now(UTC)
        session.flush()
        updater.run_timer(session)
        assert loops == [STORE_UPDATE_JOB]

    def test_one_the_server_made_tells_the_conditions_and_runs_once_it_commits(
        self,
        container: ServiceContainer,
        updater: StoreUpdater,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        loops = _asked(updater, monkeypatch)
        told = _tells(container)

        with scoped_session(container):
            made = container.store_update_service().make_restart()
            assert made is not None
            updater.made(made)
            assert (loops, told) == ([], [])

        assert STORE_UPDATE_JOB in loops
        assert f"{START_JOB}:{RELEASE_KEY}" in loops
        assert told == [None]


def _at_lift(db: DbSession, *, asked: bool = False) -> StoreUpdate:
    """An update at its lift: the store reset and its tree reconciled, or its
    lift asked."""
    update = hold(db)
    update.stopped_at = update.acted_at = datetime.now(UTC)
    if asked:
        update.lift_requested_at = datetime.now(UTC)
    else:
        update.reconciled_at = datetime.now(UTC)
    db.flush()
    return update


def _retry_of(db: DbSession, job: models.Session) -> uuid.UUID | None:
    return db.get_one(Work, job.id, populate_existing=True).retried_by_id


def _closed(
    db: DbSession, item_id: uuid.UUID
) -> tuple[datetime | None, str | None, uuid.UUID | None]:
    """When the Item was done, how and by whom."""
    item = db.get_one(Item, item_id, populate_existing=True)
    return (item.done_at, item.done_cause_code, item.done_by_user_id)


def _retry(db: DbSession, job: models.Session) -> models.Session:
    """The job a Retry placed for `job`."""
    retry_id = _retry_of(db, job)
    assert retry_id is not None
    return _session(db, retry_id)


def _jobs(db: DbSession) -> int:
    """How many jobs' Sessions there are."""
    return (
        db.scalar(
            select(func.count())
            .select_from(models.Session)
            .where(models.Session.kind_code == "job")
        )
        or 0
    )


def _retried(db: DbSession) -> set[uuid.UUID]:
    """The jobs a Retry placed a job for."""
    return set(db.scalars(select(Work.id).where(Work.retried_by_id.is_not(None))))


_PITCH = """# Where do we pitch?

```question id=Q1
```
"""


def _chat_run(
    db: DbSession,
    state: SessionState,
    *,
    pilot: bool = False,
    env_id: str | None = STORE_ENVIRONMENT_ID,
    controller_session: str | None = None,
    closed: bool = False,
) -> models.Session:
    """A run of one of Chat's chats, its Session `state` in `env_id`, with one
    Turn, in flight while it is `running` or `starting`: a Pilot chat's, bound
    to nothing, or a chat's bound to `env_id`, in its folder there; open
    unless `closed`. The chat's conversation is `TALKED`."""
    now = datetime.now(UTC)
    chat = StandaloneChat(
        kind_code=StandaloneChatKind.PILOT if pilot else StandaloneChatKind.ENVIRONMENT,
        environment_id=None if pilot else env_id,
        cwd=None if pilot else STORE_REPO,
        model_code=ModelFamily.OPUS,
        reasoning_effort_code=ReasoningEffort.XHIGH,
        conversation_id=TALKED,
        title="Which projects waited on me longest?",
        last_message_at=now,
    )
    db.add(chat)
    run = models.Session(
        kind_code="standalone",
        environment_id=env_id,
        cwd=STORE_REPO,
        conversation_id=TALKED,
        controller_session=controller_session,
        token_hash=uuid.uuid4().hex,
        state_code=state,
    )
    db.add(run)
    db.flush()
    db.add(
        StandaloneChatRun(
            id=run.id,
            session_kind_code="standalone",
            standalone_chat_id=chat.id,
            closed_at=now if closed else None,
        )
    )
    in_flight = state in (SessionState.RUNNING, SessionState.STARTING)
    db.add(
        Turn(
            session_id=run.id,
            seq=1,
            message="Which projects waited on me longest?",
            started_at=now,
            ended_at=None if in_flight else now,
            cause_code=TurnCause.BRIEF,
        )
    )
    run.turns, run.turn_started_at = 1, now
    run.turn_ended_at = None if in_flight else now
    db.flush()
    return run


def _run_closed_at(db: DbSession, run: models.Session) -> datetime | None:
    return db.get_one(StandaloneChatRun, run.id, populate_existing=True).closed_at


def _bound(db: DbSession, run: models.Session) -> str | None:
    """The environment the run's chat is bound to."""
    chat_id = db.get_one(StandaloneChatRun, run.id).standalone_chat_id
    return db.get_one(StandaloneChat, chat_id, populate_existing=True).environment_id


def _server_records(db: DbSession, run: models.Session) -> list[Any]:
    return [
        stored.record.payload
        for stored in read_records(db, run.id, kind=RecordKind.SERVER, limit=50)
    ]


def _chat_changes(connection: SSEConnection) -> list[str]:
    """The changes of Chat's events the connection holds."""
    changes = []
    while True:
        try:
            frame = connection.next_frame(timeout=0)
        except Empty:
            return changes
        assert frame is not None
        event = json.loads(frame.removeprefix("data: "))
        if event["type"] == CHAT_EVENT:
            changes.append(event["payload"]["change"])


class TestChatsInTheStore:
    """The store's update and its restart take every run of Chat's in the
    store, a Pilot chat's and that of a chat bound to the store's
    environment; chats in every other environment go on (F181.6, F183.10,
    F183.11; DB 280, 647, 648, 675)."""

    def test_its_stop_stops_them_by_pilot_and_closes_each_not_held_at_stopped_at(
        self,
        container: ServiceContainer,
        updater: StoreUpdater,
        session: DbSession,
    ) -> None:
        """A turn still ending then has its close's record at its end."""
        running = _chat_run(
            session,
            SessionState.RUNNING,
            pilot=True,
            controller_session="claude-pilot",
        )
        idle = _chat_run(session, SessionState.IDLE, controller_session="claude-idle")
        held = _chat_run(session, SessionState.HELD, pilot=True, env_id=None)
        session.add(Environment(id=OTHER_ENV, name="Example-2", exempt=False))
        session.flush()
        elsewhere = _chat_run(
            session,
            SessionState.RUNNING,
            env_id=OTHER_ENV,
            controller_session="claude-elsewhere",
        )
        update = hold(session)

        _run(updater)

        update = _update(session, update.id)
        assert update.stopped_at is not None
        stopped = _session(session, running.id)
        assert (stopped.state_code, stopped.stopped_by_user_id) == (
            SessionState.STOPPED,
            _pilot_id(session),
        )
        assert _run_closed_at(session, running) == update.stopped_at
        assert _run_closed_at(session, idle) == update.stopped_at
        assert _server_records(session, idle)[-1] == {
            "type": CLOSED,
            "cause": "store_update",
        }
        assert CLOSED not in [
            record.get("type") for record in _server_records(session, running)
        ]
        assert _session(session, held.id).state_code == SessionState.HELD
        assert _run_closed_at(session, held) is None
        assert _session(session, elsewhere.id).state_code == SessionState.RUNNING
        assert _run_closed_at(session, elsewhere) is None

        turn = session.scalars(select(Turn).where(Turn.session_id == running.id)).one()
        turn.ended_at = stopped.turn_ended_at = datetime.now(UTC)
        session.flush()
        container.chat_close_service().turn_ended(session, stopped)

        assert _server_records(session, running)[-1] == {
            "type": CLOSED,
            "cause": "store_update",
        }

    @pytest.mark.parametrize("pilot", [False, True])
    @pytest.mark.parametrize("state", [SessionState.RUNNING, SessionState.STARTING])
    def test_a_restart_finding_one_under_way_lifts_with_no_restart(
        self,
        updater: StoreUpdater,
        fake: ServedFakeController,
        session: DbSession,
        pilot: bool,
        state: SessionState,
    ) -> None:
        """F172.2; DB 648: a Pilot chat's run still starting holds no
        Environment yet."""
        update = hold(session, StoreUpdateAct.RESTART)
        run = _chat_run(
            session,
            state,
            pilot=pilot,
            env_id=None
            if pilot and state is SessionState.STARTING
            else (STORE_ENVIRONMENT_ID),
        )
        old = _pod(fake)

        _run(updater)

        lifted = _update(session, update.id)
        assert (lifted.lifted_at is not None, lifted.acted_at) == (True, None)
        assert _restarts(fake) == []
        assert _pod(fake) == old
        assert _session(session, run.id).state_code == state

    def test_a_restart_goes_on_over_a_chat_running_elsewhere(
        self,
        updater: StoreUpdater,
        fake: ServedFakeController,
        session: DbSession,
    ) -> None:
        session.add(Environment(id=OTHER_ENV, name="Example-2", exempt=False))
        session.flush()
        run = _chat_run(session, SessionState.RUNNING, env_id=OTHER_ENV)
        update = hold(session, StoreUpdateAct.RESTART)

        _run(updater)

        assert _update(session, update.id).acted_at is not None
        assert len(_restarts(fake)) == 1
        assert _session(session, run.id).state_code == SessionState.RUNNING
        assert _run_closed_at(session, run) is None

    def test_its_switch_binds_the_stores_chats_and_tells_each_use_of_its_own(
        self,
        container: ServiceContainer,
        supervise: Supervise,
        fake: ServedFakeController,
        session: DbSession,
        camp: Project,
        store: Environment,
        engine_events: list[EngineEvent],
    ) -> None:
        """A run on no project moved beside a project's Sessions: each
        project told once, its timeline rendered once for its two jobs, and
        Chat's chats told as Chat's events."""
        _hand_made(container, session, store)
        updater = _built(container, supervise, turn_wait=0.1)[0]
        jobs = [
            _brain(
                container,
                session,
                camp,
                "job",
                SessionState.ENDED,
                controller_session=f"claude-job-{seq}",
            )
            for seq in (1, 2)
        ]
        talk = _brain(
            container,
            session,
            camp,
            "chat",
            SessionState.IDLE,
            controller_session="claude-chat",
        )
        held = _chat_run(session, SessionState.HELD)
        pilot = _chat_run(
            session,
            SessionState.ENDED,
            pilot=True,
            controller_session="claude-pilot",
            closed=True,
        )
        manager = container.sse_connection_manager()
        person = session.get_one(User, camp.created_by_user_id)
        assert person.subject is not None
        connection = manager.on_connect("ada-1", person.subject)
        update = hold(session, StoreUpdateAct.CREATE)
        update.stopped_at = datetime.now(UTC)
        session.flush()
        clear_after_commit_callbacks()

        try:
            _run(updater)
            changes = _chat_changes(connection)
        finally:
            manager.on_disconnect(connection)

        new = _created(session).id
        assert _update(session, update.id).acted_at is not None
        for moved in (*jobs, talk, held, pilot):
            assert _session(session, moved.id).environment_id == new
        assert _session(session, talk.id).controller_session is None
        assert _bound(session, held) == new
        assert _bound(session, pilot) is None
        assert changes == ["bound"]
        assert engine_events.count(ProjectChanged(camp.id)) == 1
        assert [
            event for event in engine_events if isinstance(event, TreeHashMoved)
        ] == [TreeHashMoved("camp/timeline.json", ANY)]

    def test_after_the_switch_a_chats_next_message_resumes_in_the_new_store(
        self,
        container: ServiceContainer,
        supervise: Supervise,
        fake: ServedFakeController,
        session: DbSession,
        camp: Project,
        store: Environment,
    ) -> None:
        """F183.11; DB 647: one bound to the store it replaced resumes its
        conversation in its own folder there, and a Pilot chat takes the new
        store at its next start (F181.4)."""
        _hand_made(container, session, store)
        updater, starts, _ = _built(container, supervise, turn_wait=0.1)
        bound = _chat_run(session, SessionState.ENDED, closed=True)
        pilot = _chat_run(session, SessionState.ENDED, pilot=True, closed=True)
        update = hold(session, StoreUpdateAct.CREATE)
        _run(updater)
        lift(session, _update(session, update.id))
        new = _created(session).id
        fake.put_file(new, f"{STORE_REPO}/CLAUDE.md", b"# Pilot\n")
        person = session.get_one(User, camp.created_by_user_id)
        chats = StandaloneChatService(
            db=container.db_session(),
            container=container,
            relay_service=container.relay_service(),
            session_start_service=starts,
            session_record_service=container.session_record_service(),
            environment_service=EnvironmentService(
                container=container, stop_after_seconds=1800
            ),
            controller_configured=True,
            brain_model="opus",
            brain_reasoning_effort="xhigh",
        )
        bound_chat = session.get_one(StandaloneChatRun, bound.id).standalone_chat_id
        pilot_chat = session.get_one(StandaloneChatRun, pilot.id).standalone_chat_id

        resumed = [
            _session(session, chats.send(chat_id, person, "Again?").session_id)
            for chat_id in (bound_chat, pilot_chat)
        ]
        clear_after_commit_callbacks()
        for run in resumed:
            starts.run(run.id, LoopHandle(f"start:{run.id}"))
            clear_after_commit_callbacks()

        assert [
            (run.environment_id, run.cwd, run.conversation_id)
            for run in (_session(session, run.id) for run in resumed)
        ] == [(new, STORE_REPO, TALKED), (new, STORE_REPO, TALKED)]
        assert sorted(created.session_id for created in fake.sessions(new)) == [
            TALKED,
            TALKED,
        ]


class TestLift:
    """Before `lifted_at`, each job the update stopped is retried once
    through a person's Retry (design 5 D7; DB 281)."""

    @pytest.mark.parametrize("asked", [False, True], ids=["reconciled", "lift asked"])
    def test_it_retries_each_job_it_stopped_in_the_order_made_held_behind_the_held_jobs(
        self,
        container: ServiceContainer,
        updater: StoreUpdater,
        session: DbSession,
        camp: Project,
        monkeypatch: pytest.MonkeyPatch,
        asked: bool,
    ) -> None:
        update = _at_lift(session, asked=asked)
        soup = _project(session, session.get_one(User, camp.created_by_user_id), "soup")
        first = stopped_job(container, session, camp, datetime.now(UTC))
        second = stopped_job(container, session, soup, datetime.now(UTC))
        third = stopped_job(container, session, camp, datetime.now(UTC))
        # A job of camp's placed under the hold, held at the gate.
        waiting = _brain(
            container, session, camp, "job", SessionState.HELD, briefed=False
        )
        loops = _asked(updater, monkeypatch)

        _run(updater)

        retries = [_retry(session, job) for job in (first, second, third)]
        assert [retry.state_code for retry in retries] == [SessionState.HELD] * 3
        # Each job retried closed at its retry, by Pilot (DB 278).
        assert [_closed(session, job.id) for job in (first, second, third)] == [
            (retry.created_at, "cancelled", _pilot_id(session)) for retry in retries
        ]
        assert retries[0].created_at < retries[1].created_at < retries[2].created_at
        seqs = [session.get_one(Item, retry.id).seq for retry in retries[::2]]
        assert session.get_one(Item, waiting.id).seq < seqs[0] < seqs[1]
        assert queued(session, [retries[0].id, retries[2].id]) == {
            retries[0].id,
            retries[2].id,
        }
        lifted = _update(session, update.id)
        assert lifted.lifted_at is not None
        assert lifted.lifted_at > retries[2].created_at
        assert f"{START_JOB}:{RELEASE_KEY}" in loops

    def test_a_job_its_retry_refuses_is_logged_and_left_to_a_persons_retry(
        self,
        container: ServiceContainer,
        updater: StoreUpdater,
        session: DbSession,
        camp: Project,
        updater_log: LogWaiter,
    ) -> None:
        update = _at_lift(session)
        camp.archived = True
        left = stopped_job(container, session, camp, datetime.now(UTC))

        _run(updater)

        assert _retry_of(session, left) is None
        assert _update(session, update.id).lifted_at is not None
        assert updater_log.matching(
            rf"The store's update {update.id}: left {left.id} to a person's "
            "Retry: Cannot retry Setting up the project because its project is "
            "archived"
        )

    def test_a_retry_refused_after_its_writes_leaves_none_and_the_job_keeps_its_retry(
        self,
        container: ServiceContainer,
        updater: StoreUpdater,
        session: DbSession,
        camp: Project,
        engine_events: list[EngineEvent],
        updater_log: LogWaiter,
        store: Environment,
    ) -> None:
        update = _at_lift(session)
        left = stopped_job(container, session, camp, datetime.now(UTC))
        jobs = _jobs(session)
        # The start refuses once the Retry has placed its job and marked the
        # job it retries.
        store.last_state = GONE
        session.flush()
        clear_after_commit_callbacks()

        _run(updater)

        assert _retry_of(session, left) is None
        assert _closed(session, left.id) == (None, None, None)
        assert _jobs(session) == jobs
        assert not [
            event for event in engine_events if isinstance(event, TreeHashMoved)
        ]
        assert _update(session, update.id).lifted_at is not None
        assert updater_log.matching(
            rf"The store's update {update.id}: left {left.id} to a person's "
            f"Retry: Cannot retry Setting up the project because {NO_STORE}"
        )
        # The job keeps its Retry.
        assert (
            retry_refusal(
                session,
                session.get_one(Project, camp.id, populate_existing=True),
                _session(session, left.id),
                session.get_one(Work, left.id, populate_existing=True),
                session.get_one(Item, left.id, populate_existing=True),
            )
            is None
        )

    def test_a_job_its_retry_refuses_has_its_project_changed_at_the_lift(
        self,
        container: ServiceContainer,
        updater: StoreUpdater,
        session: DbSession,
        camp: Project,
        engine_events: list[EngineEvent],
    ) -> None:
        # Its pass's documents are the person's from the lift on: the badge,
        # the status and the phone hear of it then (DB 296).
        _at_lift(session)
        camp.archived = True
        stopped_job(container, session, camp, datetime.now(UTC))
        clear_after_commit_callbacks()

        _run(updater)

        assert ProjectChanged(camp.id) in engine_events

    def test_a_pass_its_retry_refuses_hands_its_documents_blocks_at_the_lift(
        self,
        container: ServiceContainer,
        updater: StoreUpdater,
        session: DbSession,
        person: User,
    ) -> None:
        update = _at_lift(session)
        record = Camp(container, session)
        writer = record.worker()
        pitch = record.registered(writer, _PITCH)
        record.ended(writer)
        left = record.job_after(writer, SessionState.STOPPED)
        left.stopped_at = left.turn_started_at = left.turn_ended_at = datetime.now(UTC)
        left.stopped_by_user_id = record.pilot().id
        left.turns = 1
        record.project.archived = True
        session.flush()
        asked = record.block(pitch, "Q1")
        assert asked.id in sides(session, record.project.id).pilots

        _run(updater)

        assert _retry_of(session, left) is None
        lifted_at = _update(session, update.id).lifted_at
        assert lifted_at is not None
        session.refresh(asked)
        assert asked.id not in sides(session, record.project.id).pilots
        assert asked.handed_at == lifted_at

    @pytest.mark.parametrize("refused", [True, False], ids=["refused", "retried"])
    def test_a_pass_its_retry_refuses_has_its_runs_debriefs_notice_placed_at_the_lift(
        self,
        container: ServiceContainer,
        updater: StoreUpdater,
        session: DbSession,
        person: User,
        store: Environment,
        refused: bool,
    ) -> None:
        """Left to a person's Retry, the pass is at its end, which places the
        notice without Pilot's lines; one the lift retried has it placed at
        the retry's end (F26.12; DB 609, 281)."""
        update = _at_lift(session)
        record = Camp(container, session)
        writer = record.worker()
        give_debrief(session, writer)
        record.ended(writer)
        left = record.job_after(writer, SessionState.STOPPED)
        left.stopped_at = left.turn_started_at = left.turn_ended_at = datetime.now(UTC)
        left.stopped_by_user_id = record.pilot().id
        left.turns = 1
        session.flush()
        if refused:
            # The start refuses the Retry's job: no store environment.
            store.last_state = GONE
            session.flush()
        clear_after_commit_callbacks()

        _run(updater)

        assert (_retry_of(session, left) is None) is refused
        assert _update(session, update.id).lifted_at is not None
        notices = session.scalars(
            select(Item).where(
                Item.project_id == record.project.id,
                Item.kind_code == "debrief_notice",
            )
        ).all()
        carrying = session.get_one(
            Work, writer.id, populate_existing=True
        ).debrief_notice_id
        if refused:
            [notice] = notices
            assert carrying == notice.id
            assert notice.seq == session.get_one(Item, left.id).seq + 1
        else:
            assert (notices, carrying) == ([], None)

    def test_a_stopped_turn_still_ending_holds_the_lift_to_a_later_run(
        self,
        container: ServiceContainer,
        updater: StoreUpdater,
        session: DbSession,
        camp: Project,
    ) -> None:
        update = _at_lift(session)
        first = stopped_job(container, session, camp, datetime.now(UTC))
        ending = stopped_job(container, session, camp, datetime.now(UTC))
        ending.turn_ended_at = None
        session.flush()

        _run(updater)

        assert _retry_of(session, first) is not None
        assert _retry_of(session, ending) is None
        assert _update(session, update.id).lifted_at is None

        _session(session, ending.id).turn_ended_at = datetime.now(UTC)
        session.flush()
        _run(updater)

        assert _retried(session) == {first.id, ending.id}
        assert _update(session, update.id).lifted_at is not None

    def test_it_retries_no_other_job(
        self,
        container: ServiceContainer,
        updater: StoreUpdater,
        session: DbSession,
        camp: Project,
    ) -> None:
        update = _at_lift(session)
        person = session.get_one(User, camp.created_by_user_id)
        before = stopped_job(
            container, session, camp, update.made_at - timedelta(minutes=1)
        )
        stopped_job(container, session, camp, datetime.now(UTC), by=person)
        done = stopped_job(container, session, camp, datetime.now(UTC))
        line = session.get_one(Item, done.id)
        line.done_at, line.done_cause_code = datetime.now(UTC), "turn_ended"
        retried = stopped_job(container, session, camp, datetime.now(UTC))
        session.get_one(Work, retried.id).retried_by_id = before.id
        _brain(container, session, camp, "job", SessionState.FAILED)
        chat = _brain(container, session, camp, "chat", SessionState.STOPPED)
        chat.stopped_at, chat.stopped_by_user_id = datetime.now(UTC), _pilot_id(session)
        session.flush()
        jobs = session.scalar(
            select(func.count())
            .select_from(models.Session)
            .where(models.Session.kind_code == "job")
        )

        _run(updater)

        assert _retried(session) == {retried.id}
        assert (
            session.scalar(
                select(func.count())
                .select_from(models.Session)
                .where(models.Session.kind_code == "job")
            )
            == jobs
        )
        assert _update(session, update.id).lifted_at is not None


class TestTimer:
    def test_it_tells_the_conditions_once_each_time_the_update_turns(
        self,
        container: ServiceContainer,
        updater: StoreUpdater,
        session: DbSession,
    ) -> None:
        told = _tells(container)

        _tick(updater, container)
        assert told == []
        update = hold(session)
        # A tick rolled back tells nothing, and leaves it to the next.
        updater.run_timer(session)
        clear_after_commit_callbacks()
        assert told == []
        with scoped_session(container) as db:
            updater.run_timer(db)
            assert told == []
        assert told == [None]
        _tick(updater, container)
        assert told == [None]
        lift(session, update)
        _tick(updater, container)
        _tick(updater, container)
        assert told == [None, None]

    def test_it_asks_the_gate_again_once_each_time_the_update_turns(
        self,
        container: ServiceContainer,
        updater: StoreUpdater,
        session: DbSession,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """The command that makes an update tells no one: the tick has the
        release read the gate for the held jobs and Chats, whose reason, and
        Hold, the update moved (DB 362)."""
        release = f"{START_JOB}:{RELEASE_KEY}"
        loops = _asked(updater, monkeypatch)

        _tick(updater, container)
        assert release not in loops
        update = hold(session)
        _tick(updater, container)
        assert loops.count(release) == 1
        _tick(updater, container)
        assert loops.count(release) == 1
        # Lifted elsewhere, by another process: the tick finds it gone.
        lift(session, update)
        _tick(updater, container)
        _tick(updater, container)
        assert loops.count(release) == 2

    def test_it_runs_the_sequence_while_an_update_stands_not_waiting_for_the_sync(
        self,
        updater: StoreUpdater,
        session: DbSession,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        loops = _asked(updater, monkeypatch)

        updater.run_timer(session)
        assert loops == []
        update = hold(session)
        updater.run_timer(session)
        assert loops == [STORE_UPDATE_JOB]
        update.stopped_at = update.acted_at = datetime.now(UTC)
        session.flush()
        updater.run_timer(session)
        assert loops == [STORE_UPDATE_JOB]
        update.reconciled_at = datetime.now(UTC)
        session.flush()
        updater.run_timer(session)
        assert loops == [STORE_UPDATE_JOB, STORE_UPDATE_JOB]


class TestReconciled:
    """The sync's note of a manifest with an empty shadow (design 5 D6)."""

    def test_it_writes_reconciled_at_after_stopped_at_and_runs_the_sequence(
        self,
        updater: StoreUpdater,
        session: DbSession,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        update = hold(session)
        update.stopped_at = datetime.now(UTC)
        session.flush()
        loops = _asked(updater, monkeypatch)

        with scoped_session(updater._container) as db:
            updater.reconciled(db, fresh=True)

        reconciled = _update(session, update.id)
        assert reconciled.reconciled_at is not None
        assert reconciled.reconciled_at >= update.stopped_at
        assert loops == [STORE_UPDATE_JOB]

    def test_it_is_written_once(
        self, updater: StoreUpdater, session: DbSession
    ) -> None:
        update = hold(session)
        update.stopped_at = update.reconciled_at = datetime.now(UTC)
        session.flush()
        first = update.reconciled_at

        updater.reconciled(session, fresh=True)

        assert _update(session, update.id).reconciled_at == first

    @pytest.mark.parametrize(
        "standing",
        ["none", "not stopped", "lift asked", "lifted"],
    )
    def test_it_writes_nothing_without_a_stopped_update_and_no_lift_asked(
        self,
        updater: StoreUpdater,
        session: DbSession,
        standing: str,
    ) -> None:
        """Before `stopped_at` the manifest is the store's before its stop;
        after a lift asked no phase is written but `lifted_at` (DB 279)."""
        update = None if standing == "none" else hold(session)
        if update is not None:
            if standing != "not stopped":
                update.stopped_at = datetime.now(UTC)
            if standing == "lift asked":
                update.lift_requested_at = datetime.now(UTC)
            if standing == "lifted":
                lift(session, update)
            session.flush()

        updater.reconciled(session, fresh=True)
        clear_after_commit_callbacks()

        assert (
            session.scalar(
                select(StoreUpdate.id).where(StoreUpdate.reconciled_at.is_not(None))
            )
            is None
        )

    def test_a_manifest_that_kept_its_shadow_is_no_resets(
        self, updater: StoreUpdater, session: DbSession
    ) -> None:
        """A sidecar that kept its shadow is the store's before its stop."""
        update = hold(session)
        update.stopped_at = datetime.now(UTC)
        session.flush()

        updater.reconciled(session, fresh=False)
        clear_after_commit_callbacks()

        assert _update(session, update.id).reconciled_at is None

    @pytest.mark.parametrize("fresh", [True, False])
    def test_any_manifest_after_a_restarts_act_writes_it_and_runs_the_sequence(
        self,
        updater: StoreUpdater,
        session: DbSession,
        monkeypatch: pytest.MonkeyPatch,
        fresh: bool,
    ) -> None:
        """The sidecar keeps its shadow across a restart (DB 279)."""
        update = hold(session, StoreUpdateAct.RESTART)
        update.acted_at = datetime.now(UTC)
        session.flush()
        loops = _asked(updater, monkeypatch)

        with scoped_session(updater._container) as db:
            updater.reconciled(db, fresh=fresh)

        reconciled = _update(session, update.id)
        assert reconciled.reconciled_at is not None
        assert reconciled.reconciled_at >= update.acted_at
        assert reconciled.stopped_at is None
        assert loops == [STORE_UPDATE_JOB]

    @pytest.mark.parametrize("fresh", [True, False])
    def test_a_manifest_before_a_restarts_act_writes_nothing(
        self, updater: StoreUpdater, session: DbSession, fresh: bool
    ) -> None:
        """The old pod's sidecar, or the new one's before `acted_at`."""
        update = hold(session, StoreUpdateAct.RESTART)

        updater.reconciled(session, fresh=fresh)
        clear_after_commit_callbacks()

        assert _update(session, update.id).reconciled_at is None


def _committed_people(container: ServiceContainer) -> tuple[uuid.UUID, uuid.UUID]:
    """Two open projects, `camp` and `soup`, the store's row made; camp has its
    opening, which the brief of a setup's retry names."""
    with scoped_session(container) as db:
        person = _person(db)
        _store_row(db)
        camp = _project(db, person, "camp")
        db.add(
            Item(
                project_id=camp.id,
                seq=1,
                kind_code="opening",
                title="Camp",
                created_by_user_id=person.id,
            )
        )
        return camp.id, _project(db, person, "soup").id


def _in_flight(
    container: ServiceContainer,
    starts: SessionStartService,
    project_id: uuid.UUID,
    kind: str,
) -> uuid.UUID:
    """A Chat's or a job's Session in the store with a turn in flight, its
    relay running."""
    name = (
        container.controller_client()
        .create_headless_session(STORE_ENVIRONMENT_ID, HeadlessCreateRequest())
        .name
    )
    with scoped_session(container) as db:
        project = db.get_one(Project, project_id)
        run = _brain(
            container,
            db,
            project,
            kind,
            SessionState.IDLE,
            controller_session=name,
            briefed=False,
        )
        run_id = run.id
        starts._relays.send(db, run_id, "Hi", TurnCause.BRIEF)
    return run_id


def _committed_update(container: ServiceContainer) -> int:
    """The update the command makes."""
    with scoped_session(container):
        return container.store_update_service().make().id


def _committed(container: ServiceContainer, update_id: int) -> StoreUpdate:
    with scoped_session(container) as db:
        update = db.get_one(StoreUpdate, update_id)
        db.expunge(update)
        return update


def _state(container: ServiceContainer, run_id: uuid.UUID) -> models.Session:
    with scoped_session(container) as db:
        run = db.get_one(models.Session, run_id)
        db.expunge(run)
        return run


def _reconciled(app: Flask, *, shadow: dict[str, str] | None = None) -> None:
    """The store's sidecar posts its manifest: a fresh one's, with an empty
    tree and shadow, unless `shadow` gives the one it kept."""
    sidecar = FakeSidecar(app.test_client())
    answer = sidecar.post_manifest(dict(shadow or {}), dict(shadow or {}))
    assert answer.status_code == 200


def _folders(fake: ServedFakeController) -> None:
    """The tree the store's sidecar writes down after its reconcile."""
    fake.put_file(STORE_ENVIRONMENT_ID, f"{STORE_REPO}/CLAUDE.md", b"# Pilot\n")
    fake.put_file(STORE_ENVIRONMENT_ID, "/work/Projects/camp/plan.json", b"{}")
    fake.put_file(STORE_ENVIRONMENT_ID, "/work/Projects/soup/plan.json", b"{}")


def _phases(update: StoreUpdate) -> list[datetime | None]:
    return [
        update.made_at,
        update.stopped_at,
        update.acted_at,
        update.reconciled_at,
        update.lifted_at,
    ]


@pytest.fixture
def committed_fake(committed_app: Flask) -> Iterator[ServedFakeController]:
    served = ServedFakeController(keepalive_seconds=0.2)
    client_of(committed_app.container, served)
    _fleet(served)
    try:
        yield served
    finally:
        served.close()


@pytest.fixture
def updater_log() -> Iterator[LogWaiter]:
    with listening(UPDATER_LOGGER, START_LOGGER) as waiter:
        yield waiter


class TestSequence:
    def test_an_update_runs_from_its_row_to_its_lift(
        self,
        committed_app: Flask,
        committed_fake: ServedFakeController,
        supervise: Supervise,
    ) -> None:
        container = committed_app.container
        _, starts, coordinator = _built(container, supervise)
        camp_id, soup_id = _committed_people(container)
        with scoped_session(container) as db:
            work_id = _work_item(db, db.get_one(Project, camp_id)).id
        told = _tells(container)
        coordinator.fire_startup()
        chat_id = _in_flight(container, starts, camp_id, "chat")
        job_id = _in_flight(container, starts, camp_id, "job")

        update_id = _committed_update(container)
        with scoped_session(container) as db:
            # A chat started under the hold, held at the gate (DB 282).
            soup = db.get_one(Project, soup_id)
            held = _brain(container, db, soup, "chat", SessionState.STARTING)
            starts.start_brain(db, held, "start the chat")
            held_id = held.id
        assert _state(container, held_id).state_code == SessionState.HELD
        wait_until(lambda: told == [None], "the conditions told of the hold")

        wait_until(
            lambda: _committed(container, update_id).stopped_at is not None,
            "the store's sessions stopped",
        )
        made = _committed(container, update_id)
        for run_id in (chat_id, job_id):
            stopped = _state(container, run_id)
            assert stopped.state_code == SessionState.STOPPED
            assert stopped.stopped_by_user_id == _pilot_of(container)
            assert stopped.stopped_at is not None
            assert made.made_at <= stopped.stopped_at
            # Its relay recorded the interrupt's result before the stop of
            # the store.
            assert stopped.turn_ended_at is not None
            assert made.stopped_at is not None
            assert stopped.turn_ended_at <= made.stopped_at
        assert _state(container, held_id).state_code == SessionState.HELD
        assert _state(container, work_id).state_code == SessionState.RUNNING

        wait_until(
            lambda: _committed(container, update_id).acted_at is not None,
            "the store reset",
        )
        assert committed_fake.environment(STORE_ENVIRONMENT_ID).resets == 1
        assert committed_fake.environment(OTHER_ENV).resets == 0
        _folders(committed_fake)
        # A sidecar that kept its shadow is the store's before its reset.
        _reconciled(committed_app, shadow={"camp/plan.json": "a" * 64})
        assert _committed(container, update_id).reconciled_at is None
        assert told == [None]

        _reconciled(committed_app)

        wait_until(
            lambda: _committed(container, update_id).lifted_at is not None,
            "the hold lifted",
        )
        phases = _phases(_committed(container, update_id))
        assert None not in phases
        assert phases == sorted(phases)
        wait_until(
            lambda: _state(container, held_id).state_code == SessionState.RUNNING,
            "the held chat started",
        )
        # The lift tells at its commit, and so does a tick that read the
        # update on either side of that commit: once more where it read none
        # before the lift's own tell, twice where it read the update and told
        # after it.
        wait_until(lambda: len(told) > 1, "the conditions told of the lift")
        with scoped_session(container) as db:
            assert db.get_one(Chat, chat_id).closed_at is None
            retry_id = db.get_one(Work, job_id).retried_by_id
            assert retry_id is not None
            lifted_at = db.get_one(StoreUpdate, update_id).lifted_at
            assert lifted_at is not None
            assert db.get_one(models.Session, retry_id).created_at < lifted_at
        wait_until(
            lambda: _state(container, retry_id).state_code == SessionState.RUNNING,
            "the stopped job's retry started",
        )
        coordinator.shutdown()

    def test_two_processes_at_once_write_each_phase_once_and_in_order(
        self,
        committed_app: Flask,
        committed_fake: ServedFakeController,
        supervise: Supervise,
        updater_log: LogWaiter,
    ) -> None:
        """A roll: the old and the new backend each run the job."""
        container = committed_app.container
        _, starts, first = _built(container, supervise)
        _, _, second = _built(container, supervise)
        camp_id, _ = _committed_people(container)
        first.fire_startup()
        second.fire_startup()
        chat_id = _in_flight(container, starts, camp_id, "chat")
        job_id = _in_flight(container, starts, camp_id, "job")

        update_id = _committed_update(container)
        wait_until(
            lambda: _committed(container, update_id).acted_at is not None,
            "the store reset",
        )
        _folders(committed_fake)
        _reconciled(committed_app)
        wait_until(
            lambda: _committed(container, update_id).lifted_at is not None,
            "the hold lifted",
        )

        phases = _phases(_committed(container, update_id))
        assert phases == sorted(phases)
        assert committed_fake.environment(STORE_ENVIRONMENT_ID).resets == 1
        for written in (
            rf"The store's update {update_id}: stopped \d+ sessions",
            rf"The store's update {update_id}: reset the store {STORE_ENVIRONMENT_ID}",
            rf"The store's update {update_id}: its tree reconciled",
            rf"The store's update {update_id}: lifted",
            rf"The store's update {update_id}: retried {job_id}",
            rf"Session {chat_id} stopped by .*",
        ):
            assert len(updater_log.matching(written)) == 1, written
        assert not updater_log.matching(rf"The store's update {update_id}: left .*")
        first.shutdown()
        second.shutdown()

    def test_a_second_process_waits_for_the_firsts_reset_and_resets_nothing(
        self,
        committed_app: Flask,
        committed_fake: ServedFakeController,
        supervise: Supervise,
    ) -> None:
        """The reset's turn: a second reset would stop the store the first
        one is bringing up."""
        container = committed_app.container
        _, _, first = _built(container, supervise)
        _, _, second = _built(container, supervise)
        _committed_people(container)
        committed_fake.settle_starts(STORE_ENVIRONMENT_ID, None)
        first.fire_startup()
        second.fire_startup()

        update_id = _committed_update(container)
        wait_until(
            lambda: (
                committed_fake.environment(STORE_ENVIRONMENT_ID).status == "starting"
            ),
            "one process's reset bringing the store up",
        )
        wait_until(lambda: lock_waits(container) == 1, "the other waiting its turn")
        committed_fake.set_status(STORE_ENVIRONMENT_ID, "running")

        wait_until(
            lambda: _committed(container, update_id).acted_at is not None,
            "the store reset",
        )
        wait_until(lambda: lock_waits(container) == 0, "the turn taken and left")
        assert committed_fake.environment(STORE_ENVIRONMENT_ID).resets == 1
        assert committed_fake.environment(STORE_ENVIRONMENT_ID).status == "running"
        assert _committed(container, update_id).error is None
        first.shutdown()
        second.shutdown()

    def test_a_sequence_cut_after_its_stop_resumes_at_startup_and_goes_on_at_the_syncs_commit(
        self,
        committed_app: Flask,
        committed_fake: ServedFakeController,
        supervise: Supervise,
    ) -> None:
        """A crash: the next process takes the row up at STARTUP; its tick is
        30 s, so only the manifest's commit runs the lift within the wait."""
        container = committed_app.container
        _, _, coordinator = _built(container, supervise, tick=30.0)
        _committed_people(container)
        update_id = _committed_update(container)
        stopped_at = datetime.now(UTC)
        with scoped_session(container) as db:
            db.get_one(StoreUpdate, update_id).stopped_at = stopped_at

        coordinator.fire_startup()

        wait_until(
            lambda: _committed(container, update_id).acted_at is not None,
            "the store reset",
        )
        _reconciled(committed_app)
        wait_until(
            lambda: _committed(container, update_id).lifted_at is not None,
            "the hold lifted",
        )
        assert _committed(container, update_id).stopped_at == stopped_at
        coordinator.shutdown()

    def test_an_outage_mid_way_writes_no_error_and_the_sequence_goes_on_once_it_answers(
        self,
        committed_app: Flask,
        committed_fake: ServedFakeController,
        supervise: Supervise,
    ) -> None:
        container = committed_app.container
        _, _, coordinator = _built(container, supervise)
        _committed_people(container)
        restarts = metric_value(JOB_RESTARTS_TOTAL, job=STORE_UPDATE_JOB)
        coordinator.fire_startup()
        committed_fake.outage()

        update_id = _committed_update(container)
        wait_until(
            lambda: (
                metric_value(JOB_RESTARTS_TOTAL, job=STORE_UPDATE_JOB) >= restarts + 2
            ),
            "the reset tried twice",
        )
        waiting = _committed(container, update_id)
        assert waiting.stopped_at is not None
        assert (waiting.acted_at, waiting.error) == (None, None)
        committed_fake.outage(on=False)

        wait_until(
            lambda: _committed(container, update_id).acted_at is not None,
            "the store reset",
        )
        _reconciled(committed_app)
        wait_until(
            lambda: _committed(container, update_id).lifted_at is not None,
            "the hold lifted",
        )
        coordinator.shutdown()

    def test_a_reset_settled_error_stands_as_the_rows_error_until_one_settles_running(
        self,
        committed_app: Flask,
        committed_fake: ServedFakeController,
        supervise: Supervise,
    ) -> None:
        container = committed_app.container
        _, _, coordinator = _built(container, supervise)
        _committed_people(container)
        committed_fake.settle_starts(STORE_ENVIRONMENT_ID, "error")
        coordinator.fire_startup()

        update_id = _committed_update(container)
        wait_until(
            lambda: _committed(container, update_id).error is not None,
            "the reset's failure on the row",
        )
        failed = _committed(container, update_id)
        assert failed.error is not None and failed.error.endswith("it settled error")
        assert failed.acted_at is None
        committed_fake.settle_starts(STORE_ENVIRONMENT_ID, "running")

        wait_until(
            lambda: _committed(container, update_id).acted_at is not None,
            "the store reset",
        )
        assert _committed(container, update_id).error is None
        assert committed_fake.environment(STORE_ENVIRONMENT_ID).resets >= 2
        coordinator.shutdown()

    def test_a_lift_asked_at_the_reconcile_lifts_with_no_reconcile(
        self,
        committed_app: Flask,
        committed_fake: ServedFakeController,
        supervise: Supervise,
    ) -> None:
        """No sidecar posts its manifest: the command's `--lift`."""
        container = committed_app.container
        _, _, coordinator = _built(container, supervise)
        _committed_people(container)
        ticks = metric_value(TIMER_RUNS_TOTAL, timer=STORE_UPDATE_JOB, outcome="ok")
        coordinator.fire_startup()
        update_id = _committed_update(container)
        wait_until(
            lambda: _committed(container, update_id).acted_at is not None,
            "the store reset",
        )
        wait_until(
            lambda: (
                metric_value(TIMER_RUNS_TOTAL, timer=STORE_UPDATE_JOB, outcome="ok")
                >= ticks + 5
            ),
            "five ticks",
        )
        assert _committed(container, update_id).lifted_at is None

        with scoped_session(container):
            container.store_update_service().request_lift()

        wait_until(
            lambda: _committed(container, update_id).lifted_at is not None,
            "the hold lifted",
        )
        assert _committed(container, update_id).reconciled_at is None
        coordinator.shutdown()


class TestRestartSequence:
    def test_a_restart_holds_from_its_row_to_the_sidecars_first_manifest_after_its_act(
        self,
        committed_app: Flask,
        committed_fake: ServedFakeController,
        supervise: Supervise,
    ) -> None:
        """F172.2 and F172.3: the hold "Pilot is updating" while the store
        restarts, its sidecar's manifest before the new pod is up no
        reconcile of the restart's, and the one the restart asks for after
        it, with the shadow the sidecar kept, the lift."""
        container = committed_app.container
        updater, starts, coordinator = _built(container, supervise)
        _, soup_id = _committed_people(container)
        sidecar = FakeSidecar(committed_app.test_client())
        sidecar.connect()
        assert sidecar.shadow
        old = _pod(committed_fake)
        # The new pod stays `starting`, the restart's wait with it.
        committed_fake.settle_starts(STORE_ENVIRONMENT_ID, None)
        coordinator.fire_startup()

        with scoped_session(container):
            made = container.store_update_service().make_restart()
            assert made is not None
            update_id = made.id
            updater.made(made)
        wait_until(
            lambda: (
                committed_fake.environment(STORE_ENVIRONMENT_ID).status == "starting"
            ),
            "the store restarting",
        )
        with scoped_session(container) as db:
            codes = [
                c.code for c in container.condition_service().conditions().conditions
            ]
            assert codes == ["store_update"]
            soup = db.get_one(Project, soup_id)
            held = _brain(container, db, soup, "chat", SessionState.STARTING)
            starts.start_brain(db, held, "start the chat")
            held_id = held.id
        assert _state(container, held_id).state_code == SessionState.HELD
        sidecar.reconcile()
        assert _committed(container, update_id).reconciled_at is None

        committed_fake.set_status(STORE_ENVIRONMENT_ID, "running")
        wait_until(
            lambda: _committed(container, update_id).acted_at is not None,
            "the store restarted",
        )
        assert _pod(committed_fake) > old
        _folders(committed_fake)

        def lifted() -> bool:
            sidecar.drain()
            return _committed(container, update_id).lifted_at is not None

        wait_until(lifted, "the sidecar's manifest asked for, and the hold lifted")
        sidecar.close()

        lifted = _committed(container, update_id)
        assert lifted.stopped_at is None
        assert lifted.acted_at is not None and lifted.reconciled_at is not None
        phases = [
            lifted.made_at,
            lifted.acted_at,
            lifted.reconciled_at,
            lifted.lifted_at,
        ]
        assert phases == sorted(phases)
        assert _restarts(committed_fake) != []
        assert committed_fake.environment(STORE_ENVIRONMENT_ID).resets == 0
        wait_until(
            lambda: _state(container, held_id).state_code == SessionState.RUNNING,
            "the held chat started",
        )
        coordinator.shutdown()


def _pilot_of(container: ServiceContainer) -> uuid.UUID:
    with scoped_session(container) as db:
        return _pilot_id(db)
