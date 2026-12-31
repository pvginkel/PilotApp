"""The helpers the store updater's tests share."""

import uuid
from datetime import UTC, datetime
from typing import Any

import pytest
from dependency_injector import providers
from sqlalchemy import func, select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.agents.environment_pool import EnvironmentPool
from app.agents.environment_service import EnvironmentService
from app.agents.models import Environment as AgentsEnvironment
from app.database import scoped_session
from app.models import (
    Chat,
    Conversation,
    Environment,
    Item,
    Project,
    StoreUpdate,
    Turn,
    User,
    Work,
)
from app.models.reference import (
    ChatKind,
    ProjectState,
    SessionState,
    TurnCause,
    UserKind,
    WorkTrigger,
)
from app.services.chat_close_service import ChatCloseService
from app.services.container import ServiceContainer
from app.services.environment_store import recorded_store
from app.services.pilot_server import PilotServer
from app.services.relay_service import RelayService
from app.services.session_start_service import SessionStartService
from app.services.start_gate import WorkSlots
from app.services.store_updater import STORE_UPDATE_JOB, StoreUpdater
from app.services.supervisor import LoopHandle
from app.services.turn_end_read_service import TurnEndReadService
from app.utils.after_commit import clear_after_commit_callbacks
from app.utils.lifecycle_coordinator import LifecycleCoordinator
from tests.support.environments import (
    environment_rows,
    names_the_store,
    not_pilots_own,
    store_environment,
    told,
)
from tests.support.fake_controller import ServedFakeController
from tests.support.fake_sidecar import STORE_ENVIRONMENT_ID
from tests.support.supervisor import Supervise

STORE_REPO = "/work/PilotProjects"


OTHER_ENV = "example-env-2"


TALKED = "conversation-1"


"""An environment of the fleet that is not the store."""


UPDATER_LOGGER = "app.services.store_updater"


START_LOGGER = "app.services.session_start_stops"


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
        controller_configured=True,
        environment_store=container.environment_store(),
        folder_wait_seconds=1.0,
        folder_retry_seconds=0.05,
    )
    updater = StoreUpdater(
        container=container,
        environment_copies=container.environment_copies(),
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
    return store_environment(db, name="PilotProjects", exempt=True, state=None)


def _hand_made(container: ServiceContainer, db: DbSession, store: Environment) -> None:
    """The record names no store: the store's row is the hand-made store's,
    which no update made, the one the setting names (F170.2), for every
    service the test builds after this."""
    not_pilots_own(db, store)
    if db.get(AgentsEnvironment, store.id) is None:
        told(db, store)
    names_the_store(container, STORE_ENVIRONMENT_ID)


def _created(db: DbSession) -> AgentsEnvironment:
    """The store the create recorded, Agents' row of it."""
    created = recorded_store(db)
    assert created is not None and created != STORE_ENVIRONMENT_ID
    return db.get_one(AgentsEnvironment, created, populate_existing=True)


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
    db.add_all(environment_rows(OTHER_ENV, "Example-2"))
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


def _retry_of(db: DbSession, job: models.Session) -> uuid.UUID | None:
    return db.get_one(Work, job.id, populate_existing=True).retried_by_id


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


def _folders(fake: ServedFakeController) -> None:
    """The tree the store's sidecar writes down after its reconcile."""
    fake.put_file(STORE_ENVIRONMENT_ID, f"{STORE_REPO}/CLAUDE.md", b"# Pilot\n")
    fake.put_file(STORE_ENVIRONMENT_ID, "/work/Projects/camp/plan.json", b"{}")
    fake.put_file(STORE_ENVIRONMENT_ID, "/work/Projects/soup/plan.json", b"{}")
