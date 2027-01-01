"""Environment rows and the records around them, for the tests of the core
of Pilot's environments, of its pool and of its store.

An environment has a row on each side: Agents' is the truth, and today's table has
the copy. A builder writes both, as they stand once Pilot has touched it."""

import uuid
from collections.abc import Collection
from datetime import UTC, datetime, timedelta
from typing import Any

from dependency_injector import providers
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.agents.calls import GONE
from app.agents.controller_shapes import ControllerEnvironment, ReportedEnvironment
from app.agents.environment_claim_stop import ClaimStop
from app.agents.environment_rows import as_it_is
from app.agents.environment_service import EnvironmentService, StartUse
from app.agents.environment_upkeep import EnvironmentUpkeep
from app.agents.fleet_consumer import FleetConsumer
from app.agents.models import Environment as AgentsEnvironment
from app.database import scoped_session
from app.models import (
    Document,
    Environment,
    Hold,
    Item,
    Project,
    StandaloneChat,
    StandaloneChatRun,
    StoreUpdate,
    User,
)
from app.models import Session as AgentSession
from app.models.reference import (
    HoldKind,
    ModelFamily,
    ReasoningEffort,
    SessionState,
    StandaloneChatKind,
    StoreUpdateAct,
    UserKind,
)
from app.services.container import ServiceContainer
from app.services.controller_problems import ControllerProblem
from app.services.environment_store import STORE_REPOSITORY, EnvironmentStore
from app.services.fake_controller import FakeController
from app.services.fake_controller_records import CLIENT_NAME
from app.services.supervisor import Supervisor
from tests.support.fake_sidecar import STORE_ENVIRONMENT_ID
from tests.support.supervisor import Supervise

STOP_AFTER = timedelta(minutes=30)
DELETE_AFTER = timedelta(days=7)
ENV = "env-a"
REPO = "example/Example"


def environment_rows(
    env_id: str,
    name: str,
    *,
    repo: str | None = None,
    last_state: str | None = None,
    halt_requested_at: datetime | None = None,
    **of_agents: Any,
) -> tuple[Environment, AgentsEnvironment]:
    """An environment's two rows, for the test to add: the copy, and Agents' with
    `of_agents` too."""
    columns = {
        "last_seen_at": datetime.now(UTC),
        "exempt": False,
        "pooled": False,
    } | of_agents
    return (
        Environment(
            id=env_id,
            name=name,
            repo=repo,
            last_state=last_state,
            halt_requested_at=halt_requested_at,
            as_of=0,
        ),
        AgentsEnvironment(
            id=env_id, name=name, repo=repo, last_state=last_state, **columns
        ),
    )


def named_alone(env_id: str, name: str, **columns: Any) -> Environment:
    """The copy of an environment that Agents never told of, for the test to add: a
    transcript or a conversation names it, and Agents has none of it, so that Pilot's
    first touch asks the controller."""
    return Environment(id=env_id, name=name, **columns)


def told(db: Session, copy: Environment, **of_agents: Any) -> AgentsEnvironment:
    """Agents has the environment of a `named_alone` copy from here on, as a report of
    the controller's left it, and has told of it; Agents' row."""
    row = AgentsEnvironment(
        id=copy.id,
        name=copy.name,
        repo=copy.repo,
        last_state=copy.last_state,
        **{
            "last_seen_at": datetime.now(UTC),
            "exempt": False,
            "pooled": False,
        }
        | of_agents,
    )
    db.add(row)
    copy.as_of = 0
    db.flush()
    return row


def brought(db: Session, container: ServiceContainer, env_id: str = ENV) -> None:
    """The copy as following Agents leaves it: what Agents' row has now."""
    answer = as_it_is(db, env_id)
    assert answer is not None
    container.environment_copies().take(db, answer)


def add_environment(db: Session, env_id: str, name: str, **columns: Any) -> Environment:
    """`environment_rows` added to the record; the copy."""
    copy, row = environment_rows(env_id, name, **columns)
    db.add_all((copy, row))
    db.flush()
    return copy


def environment_row(db: Session, env_id: str = ENV) -> AgentsEnvironment | None:
    """Agents' row of the environment, read afresh; None with no row."""
    return db.scalars(
        select(AgentsEnvironment)
        .where(AgentsEnvironment.id == env_id)
        .execution_options(populate_existing=True)
    ).one_or_none()


def environment_copy(db: Session, env_id: str = ENV) -> Environment | None:
    """The copy of the environment, read afresh; None with none."""
    return db.scalars(
        select(Environment)
        .where(Environment.id == env_id)
        .execution_options(populate_existing=True)
    ).one_or_none()


def is_leaving(db: Session, env_id: str, state: str) -> None:
    """The environment is being deleted, or gone, and both sides have heard of it."""
    for row in (environment_row(db, env_id), environment_copy(db, env_id)):
        assert row is not None
        row.last_state = state
    db.flush()


def add_agents_environment(
    db: Session, env_id: str, name: str, **columns: Any
) -> AgentsEnvironment:
    """`environment_rows` added to the record; Agents' row."""
    copy, row = environment_rows(env_id, name, **columns)
    db.add_all((copy, row))
    db.flush()
    return row


def reported_environment(
    db: Session,
    env_id: str = ENV,
    *,
    started: bool = True,
    pod: datetime | None = None,
    due: datetime | None = None,
    exempt: bool = False,
    for_person: datetime | None = None,
) -> AgentsEnvironment:
    """An environment as a report of the controller's left it, Agents' row;
    `started` as Pilot's own start leaves it, its claim on the pod that
    started at `pod`; started for a person last at `for_person`."""
    return add_agents_environment(
        db,
        env_id,
        env_id.title(),
        exempt=exempt,
        last_state="running",
        last_seen_at=datetime.now(UTC) - timedelta(hours=1),
        server_started_at=datetime.now(UTC) - timedelta(hours=1) if started else None,
        started_pod_at=pod,
        stop_due_at=due,
        started_for_person_at=for_person,
    )


def agent_session(
    db: Session, project: Project, state: SessionState, env_id: str = ENV
) -> AgentSession:
    """A work Session of `project` in the environment, in `state`."""
    run = AgentSession(
        project_id=project.id,
        environment_id=env_id,
        kind_code="work",
        cwd="/work/Example",
        token_hash=uuid.uuid4().hex,
        state_code=state,
    )
    db.add(run)
    db.flush()
    return run


def chat_run(db: Session, state: SessionState, env_id: str = ENV) -> AgentSession:
    """A chat in the environment, its row made where it has none, with its
    open run, the run's Session in `state`: a chat's turn in flight while it
    is `held`, `starting` or `running`, none at rest."""
    if db.get(Environment, env_id) is None:
        add_environment(db, env_id, env_id.title())
    now = datetime.now(UTC)
    chat = StandaloneChat(
        kind_code=StandaloneChatKind.ENVIRONMENT,
        environment_id=env_id,
        cwd="/work/Example",
        model_code=ModelFamily.OPUS,
        reasoning_effort_code=ReasoningEffort.XHIGH,
        title="Why the badge renders twice",
        last_message_at=now,
    )
    db.add(chat)
    run = AgentSession(
        environment_id=env_id,
        kind_code="standalone",
        cwd="/work/Example",
        token_hash=uuid.uuid4().hex,
        state_code=state,
    )
    db.add(run)
    db.flush()
    db.add(
        StandaloneChatRun(
            id=run.id, session_kind_code="standalone", standalone_chat_id=chat.id
        )
    )
    db.flush()
    return run


WAITS = (HoldKind.SLOT, HoldKind.OUTAGE, HoldKind.CONVERSATION)
"""The Hold Kinds of a held work item whose environment waits for it."""

LETS_GO = (HoldKind.PAUSE, HoldKind.WEEK_HALT, HoldKind.FIVE_HOUR_HALT)
"""The Hold Kinds of a held work item that keeps no environment up."""


def held_for(db: Session, run: AgentSession, kind: HoldKind | None) -> None:
    """The Session `held` for the reason of `kind`, its Hold of it open and
    one of another kind ended; with None, stopped, its Hold ended."""
    now = datetime.now(UTC)
    for standing in db.scalars(
        select(Hold).where(Hold.session_id == run.id, Hold.ended_at.is_(None))
    ):
        standing.ended_at = now
    db.flush()
    if kind is None:
        run.state_code = SessionState.STOPPED
    else:
        run.state_code = SessionState.HELD
        db.add(Hold(session_id=run.id, kind_code=kind, started_at=now))
    db.flush()


def held_start(
    db: Session, project: Project, kind: HoldKind, env_id: str = ENV
) -> AgentSession:
    """A work Session of `project` held in the environment for the reason of
    `kind`."""
    run = agent_session(db, project, SessionState.HELD, env_id)
    held_for(db, run, kind)
    return run


def new_work(
    db: Session,
    container: ServiceContainer,
    project: Project,
    kind: HoldKind | None,
    *,
    repo: str = REPO,
) -> AgentSession:
    """A work item of `project` placed by the repository `repo`, with no
    environment yet: held for the reason of `kind`, or with None `starting`,
    as the gate's release leaves it until its take."""
    run = AgentSession(
        project_id=project.id,
        kind_code="work",
        cwd="/work/Example",
        token_hash=uuid.uuid4().hex,
        state_code=SessionState.STARTING,
    )
    db.add(run)
    db.flush()
    container.record_service().place_work(
        project, run, "Renaming the badge", None, repo=repo, brief="Rename it."
    )
    if kind is not None:
        held_for(db, run, kind)
    return run


def past_due() -> datetime:
    """A deadline a minute gone."""
    return datetime.now(UTC) - timedelta(minutes=1)


def claim_of(row: Environment | None) -> tuple[Any, Any, Any]:
    """The row's claim: its start, its pod and its shutdown deadline."""
    assert row is not None
    return (row.server_started_at, row.started_pod_at, row.stop_due_at)


NO_CLAIM = (None, None, None)


class UseFailed(Exception):
    """A failure in `UnclaimedUse`'s words."""


class UnclaimedUse(StartUse):
    """A use of the start core that takes no claim, records what the core
    tells it, keeps `kept` from the room's stop and words each failure its
    own way."""

    def __init__(self, kept: Collection[str] = ()) -> None:
        self.kept = set(kept)
        self.scheduled_ids: list[str] = []
        self.settled_as: list[tuple[str, str]] = []
        self.asked: list[tuple[str, str]] = []

    def scheduled(self, env_id: str) -> None:
        self.scheduled_ids.append(env_id)

    def settled(self, env_id: str, environment: ControllerEnvironment) -> None:
        self.settled_as.append((env_id, environment.status))

    def keeps(
        self, db: Session, environment: ReportedEnvironment, read_at: datetime
    ) -> bool:
        self.asked.append((environment.env_id, environment.status))
        return environment.env_id in self.kept

    def refused(self, env_id: str, problem: ControllerProblem) -> Exception:
        return UseFailed(f"{env_id}'s start refused: {problem.title}")

    def reset_refused(self, env_id: str, problem: ControllerProblem) -> Exception:
        return UseFailed(f"{env_id}'s reset refused: {problem.title}")

    def stop_failed(self, env_id: str, stopped: ControllerEnvironment) -> Exception:
        return UseFailed(f"{env_id}'s stop came to {stopped.status}")

    def failed(self, env_id: str, settled: ControllerEnvironment) -> Exception:
        return UseFailed(f"{env_id} came to {settled.status}")


def pool_environment(
    db: Session,
    env_id: str = ENV,
    *,
    state: str = "stopped",
    repo: str = REPO,
    claimed: bool = False,
    delete_due: datetime | None = None,
) -> AgentsEnvironment:
    """Agents' row of an environment of Pilot's pool made from `repo`, as the fleet
    reports it `state`; `claimed` as Pilot's own bring-up left it."""
    now = datetime.now(UTC)
    return add_agents_environment(
        db,
        env_id,
        env_id,
        last_state=state,
        last_seen_at=now - timedelta(hours=1),
        pooled=True,
        server_created_at=now - timedelta(days=1),
        repo=repo,
        server_started_at=now - timedelta(hours=1) if claimed else None,
        delete_due_at=delete_due,
    )


def idle_pool_environment(
    db: Session,
    fake: FakeController,
    env_id: str = ENV,
    *,
    repo: str = REPO,
    due_in: timedelta = timedelta(minutes=20),
) -> AgentsEnvironment:
    """An environment of Pilot's pool made from `repo`, running at the fake,
    managed by Pilot's client, and idle under Pilot's claim on its pod: its
    shutdown due `due_in` from now."""
    fake.add_environment(env_id, repo=repo, status="running", managed_by=CLIENT_NAME)
    row = pool_environment(db, env_id, state="running", repo=repo, claimed=True)
    row.started_pod_at = fake.environment(env_id).pod_started_at
    row.stop_due_at = datetime.now(UTC) + due_in
    db.flush()
    return row


def store_environment(
    db: Session,
    env_id: str = STORE_ENVIRONMENT_ID,
    *,
    name: str = "PilotProjects",
    exempt: bool = True,
    state: str | None = "running",
    seen: bool = True,
    ago: timedelta = timedelta(days=1),
    by: StoreUpdate | None = None,
) -> Environment:
    """The copy of the store the record names: Pilot's own, created from the
    store's repository `ago`, as the fleet reports it `state`; not `seen`, no
    report has reached it, and Agents has none of it. The Store Update that made it is `by`, or one of its
    own, lifted at the instant it was made, so that it holds nothing up and
    stopped nothing. Of two stores the record names the one made last."""
    made_at = datetime.now(UTC) - ago
    if seen:
        row = add_environment(
            db,
            env_id,
            name,
            exempt=exempt,
            last_state=state,
            server_created_at=made_at,
            repo=STORE_REPOSITORY,
        )
    else:
        row = named_alone(env_id, name, last_state=state, repo=STORE_REPOSITORY)
        db.add(row)
        db.flush()
    if by is None:
        by = StoreUpdate(
            act_code=StoreUpdateAct.CREATE,
            made_at=made_at,
            stopped_at=made_at,
            acted_at=made_at,
            reconciled_at=made_at,
            lifted_at=made_at,
        )
        db.add(by)
    by.environment_id = env_id
    db.flush()
    return row


def not_pilots_own(db: Session, store: Environment) -> None:
    """The row `store_environment` made is a hand-made store's: Pilot created
    it at no Store Update."""
    db.execute(delete(StoreUpdate).where(StoreUpdate.environment_id == store.id))
    store.repo = None
    row = db.get(AgentsEnvironment, store.id)
    if row is not None:
        row.server_created_at = row.repo = None
    db.flush()


HAND_MADE_STORE = "example-hand-made-store"
"""The hand-made store `store_elsewhere` makes."""

LOST_STORE = "example-lost-store"
"""The store the record named and lost that `store_elsewhere` makes."""

ELSEWHERE = ("hand-made", "lost")
"""The stores `store_elsewhere` makes."""


def store_elsewhere(container: ServiceContainer, db: Session, where: str) -> str:
    """A store that holds a store's Sessions outside the one the record names
    (DB decision 96), its id: `hand-made`, the hand-made store before the
    first switch, the one `STORE_ENVIRONMENT_ID` names, which no Store
    Update made (F170.2), for every service the test builds after this; or
    `lost`, a store the record named and lost, gone, whose Sessions the
    `create` that recorded another left in it (P-558). The record's own store
    is the test's to make."""
    if where == "hand-made":
        add_environment(
            db,
            HAND_MADE_STORE,
            "PilotProjects-hand-made",
            exempt=True,
            last_state="running",
            last_seen_at=datetime.now(UTC),
        )
        names_the_store(container, HAND_MADE_STORE)
        return HAND_MADE_STORE
    store_environment(
        db,
        LOST_STORE,
        name="pilot-store-lost",
        state=GONE,
        ago=timedelta(days=2),
    )
    return LOST_STORE


def names_the_store(container: ServiceContainer, env_id: str) -> None:
    """`STORE_ENVIRONMENT_ID` names `env_id`, the store while the record names
    none: the container's store, for every service the test builds after this
    (the test's isolation takes the override off)."""
    container.environment_store.override(providers.Object(EnvironmentStore(env_id)))


def registered_document(
    db: Session,
    container: ServiceContainer,
    project: Project,
    run: AgentSession,
    read: str,
) -> Item:
    """A document `run` registered in its environment: `awaiting` its read,
    its read `published`, or its read `failed` (ruling D1)."""
    documents = container.document_service()
    item = documents.register(project, run, "/work/Example/notes.md").item
    document = db.get_one(Document, item.id)
    if read == "published":
        documents.publish_read(document, "# Notes\n\nThe lake.\n", run.id)
    elif read == "failed":
        documents.fail_read(document)
    return item


def invented_project(db: Session) -> Project:
    """A project of an invented person's, for a test on committed rows."""
    person = User(
        kind_code=UserKind.PERSON,
        subject="subject-ada",
        handle="ada",
        name="Ada Example",
        avatar_slot=1,
    )
    db.add(person)
    db.flush()
    project = Project(created_by_user_id=person.id)
    db.add(project)
    db.flush()
    return project


def committed_column(container: ServiceContainer, column: str) -> Any:
    """The committed value of the column of Agents' row; None with no row."""
    with scoped_session(container) as db:
        row = environment_row(db)
        return None if row is None else getattr(row, column)


def fleet_consumer(
    container: ServiceContainer, supervisor: Supervisor
) -> FleetConsumer:
    """A fleet consumer on `supervisor`, what it hands on taken by the container's own
    services."""
    return FleetConsumer(
        container=container,
        supervisor=supervisor,
        controller_outage=container.controller_outage(),
        take_usage=container.usage_service().receive,
        take_list=container.environment_copies().listed,
    )


def claim_stop(
    container: ServiceContainer,
    environments: EnvironmentService,
    supervise: Supervise,
) -> ClaimStop:
    """The claim's stop over `environments`, on an upkeep sweep of its own."""
    return ClaimStop(
        container=container,
        upkeep=EnvironmentUpkeep(supervise(container)[0]),
        environment_service=environments,
    )
