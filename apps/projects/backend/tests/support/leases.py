"""A record in which everything that can need an environment does, each in an environment
of its own and in each state it can be in, with the lease that it needs; and what a test
reads of the leases on either side."""

import uuid
from collections.abc import Iterable
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.calls import GONE, GivenEnvironment, LeasesAnswer, LeaseStrength
from app.agents.models import Lease, LeaseHolder
from app.database import scoped_session
from app.models import Document, Environment, Item, LeaseRegistration, Project
from app.models import Session as AgentSession
from app.models.reference import HoldKind, SessionState, WorkTrigger
from app.services.container import ServiceContainer
from app.services.lease_registrations import UNTITLEDS_REASON, Need
from app.services.lease_sender import HOLDER, LeaseSender
from app.services.session_start_environment import _try
from app.services.standalone_chat_use import run_chat
from tests.support.environments import (
    ENV,
    LETS_GO,
    REPO,
    WAITS,
    agent_session,
    chat_run,
    environment_copy,
    environment_row,
    held_for,
    pool_environment,
    registered_document,
    store_environment,
)

KEPT_RUNNING, KEPT_IDLE, RESERVED = LeaseStrength

WAITING_REPO = "example/Waiting"
"""The repository of the work items that have no environment yet."""

type On = tuple[str | None, LeaseStrength]
"""The environment that a lease is on, and its strength."""


ANOTHER_APP = "garden"
"""A holder of leases beside this app, which has sent a list."""


def leased(
    db: Session,
    env_id: str | None = ENV,
    strength: LeaseStrength = LeaseStrength.KEPT_RUNNING,
    *,
    repo: str | None = None,
) -> Lease:
    """A lease on the environment, or with None one that waits for an environment of
    `repo`, as Agents has it once it took the list: another app's, so that none of this
    app's lists takes it away."""
    if db.get(LeaseHolder, ANOTHER_APP) is None:
        db.add(LeaseHolder(name=ANOTHER_APP, last_list=1))
        db.flush()
    row = Lease(
        id=uuid.uuid4(),
        holder=ANOTHER_APP,
        held_for="bed/1",
        reason="Renaming the badge",
        strength=strength,
        since=datetime.now(UTC),
        repo=repo,
        environment_id=env_id,
    )
    db.add(row)
    db.flush()
    return row


def waiting_lease(db: Session, repo: str = REPO) -> Lease:
    """A lease that waits for an environment of the pool."""
    return leased(db, None, repo=repo)


def leased_as(db: Session, env_id: str) -> list[LeaseStrength]:
    """The strength of each lease that Agents has on the environment, the one placed first
    first."""
    return [lease.strength for lease in leases(db) if lease.environment_id == env_id]


def send_leases(container: ServiceContainer) -> LeasesAnswer:
    """Agents has this app's leases as the record is now, as it has behind each commit
    while an app runs."""
    sender: LeaseSender = container.lease_sender()
    return sender.send()


def given_to(container: ServiceContainer, run_id: uuid.UUID) -> GivenEnvironment:
    """The environment that Agents gives the lease of the work item, by a call that a
    process makes for its start and does nothing more behind, once Agents has the lease."""
    send_leases(container)
    with scoped_session(container) as db:
        lease_id, afresh_for = lease_of(db, run_id), _try(db, run_id)
    return container.agents().give_environment(lease_id, afresh_for=afresh_for)


def lease_of(db: Session, run_id: uuid.UUID) -> uuid.UUID:
    """The id of the lease that the work item has now."""
    return db.scalars(
        select(LeaseRegistration.id).where(LeaseRegistration.work_id == run_id)
    ).one()


class Record:
    """The record, made row by row. A thing has its environment's name for a title, so that
    `leases` has what each lease is to be by its reason."""

    def __init__(
        self, db: Session, container: ServiceContainer, project: Project
    ) -> None:
        self.db = db
        self.container = container
        self.project = project
        self.leases: dict[str, On] = {}
        """Each lease that there is to be, but the store's, by its reason."""
        self.pooled: list[str] = []
        """The environments of the pool, each running under Pilot's claim but for one that
        is gone."""

    def environment(self, env_id: str) -> str:
        """The environment, one of the pool where it isn't there yet."""
        if environment_copy(self.db, env_id) is None:
            row = pool_environment(self.db, env_id, state="running", claimed=True)
            row.started_pod_at = row.server_started_at
            row.stop_due_at = datetime.now(UTC) + timedelta(minutes=20)
            self.db.flush()
            self.pooled.append(env_id)
        return env_id

    def work(
        self,
        title: str,
        state: SessionState,
        needs: LeaseStrength | None,
        *,
        env_id: str | None = None,
        hold: HoldKind | None = None,
        owed: bool = False,
        done: bool = False,
        project: Project | None = None,
        by_name: bool = False,
    ) -> AgentSession:
        """A work item from the pool, or `by_name`, in the environment `env_id`, one of its
        own by default."""
        project = project or self.project
        env_id = self.environment(env_id or title)
        run = agent_session(self.db, project, state, env_id)
        self.container.record_service().place_work(
            project, run, title, repo=None if by_name else REPO
        )
        self._as_it_stands(run, hold=hold, owed=owed, done=done)
        if needs is not None:
            self.leases[title] = (env_id, needs)
        return run

    def waiting_work(
        self,
        title: str,
        state: SessionState,
        needs: LeaseStrength | None,
        *,
        hold: HoldKind | None = None,
    ) -> AgentSession:
        """A work item from the pool that has no environment yet."""
        run = self._nowhere("work", state)
        self.container.record_service().place_work(
            self.project, run, title, repo=WAITING_REPO
        )
        self._as_it_stands(run, hold=hold)
        if needs is not None:
            self.leases[title] = (None, needs)
        return run

    def job(
        self,
        title: str,
        state: SessionState,
        needs: LeaseStrength | None,
        *,
        store: str | None,
        hold: HoldKind | None = None,
        done: bool = False,
    ) -> AgentSession:
        """A job in the `store`, or on its way there."""
        run = self._nowhere("job", state)
        run.environment_id = store
        self.container.record_service().place_work(
            self.project, run, title, trigger=WorkTrigger.SETUP
        )
        self._as_it_stands(run, hold=hold, done=done)
        if needs is not None:
            self.leases[title] = (store, needs)
        return run

    def chat(
        self,
        title: str,
        state: SessionState,
        needs: LeaseStrength | None,
        *,
        env_id: str | None = None,
        hold: HoldKind | None = None,
    ) -> AgentSession:
        """A chat in the environment `env_id`, one of its own by default."""
        env_id = self.environment(env_id or title)
        run = chat_run(self.db, state, env_id)
        run_chat(self.db, run.id).title = title
        self._as_it_stands(run, hold=hold)
        if needs is not None:
            self.leases[title] = (env_id, needs)
        return run

    def close(self, item: Item) -> None:
        """The work item, or the document, is done, and nothing is placed behind it."""
        item.done_at = datetime.now(UTC)
        item.done_cause_code = "cancelled"
        self.db.flush()

    def _nowhere(self, kind: str, state: SessionState) -> AgentSession:
        run = AgentSession(
            project_id=self.project.id,
            kind_code=kind,
            cwd="/work/Example",
            token_hash=uuid.uuid4().hex,
            state_code=state,
        )
        self.db.add(run)
        self.db.flush()
        return run

    def _as_it_stands(
        self,
        run: AgentSession,
        *,
        hold: HoldKind | None = None,
        owed: bool = False,
        done: bool = False,
    ) -> None:
        if hold is not None:
            held_for(self.db, run, hold)
        if owed:
            run.nudge_owed_at = datetime.now(UTC)
        if done:
            self.close(self.db.get_one(Item, run.id))
        self.db.flush()


def record_of_every_kind(
    db: Session, container: ServiceContainer, project: Project
) -> Record:
    """Everything that can need an environment, beside what looks like it and needs none.
    There is no store."""
    record = Record(db, container, project)
    _work_in_an_environment(record)
    _work_with_documents(record)
    _work_beside_other_work(record)
    _work_that_waits(record)
    _chats(record)
    record.environment("free")
    return record


def _work_in_an_environment(record: Record) -> None:
    record.work("running", SessionState.RUNNING, KEPT_RUNNING)
    record.work("starting", SessionState.STARTING, KEPT_RUNNING)
    # Finish and a close leave the turn that is under way.
    record.work("running, closed", SessionState.RUNNING, KEPT_RUNNING, done=True)
    record.work("held for no reason", SessionState.HELD, KEPT_RUNNING)
    for hold in WAITS:
        record.work(f"held: {hold}", SessionState.HELD, KEPT_RUNNING, hold=hold)
    for hold in LETS_GO:
        record.work(f"held: {hold}", SessionState.HELD, KEPT_IDLE, hold=hold)
    for state in (SessionState.STOPPED, SessionState.FAILED):
        record.work(f"{state}", state, RESERVED)
        record.work(f"{state}, done", state, None, done=True)
    record.work("owed a nudge", SessionState.IDLE, RESERVED, owed=True)
    record.work("owed a nudge, done", SessionState.IDLE, None, owed=True, done=True)
    record.work("at rest, done", SessionState.IDLE, None, done=True)
    record.work("by name", SessionState.STOPPED, RESERVED, by_name=True)

    run = record.work("untitled", SessionState.STOPPED, None)
    record.db.get_one(Item, run.id).title = "  "
    record.leases[UNTITLEDS_REASON] = ("untitled", RESERVED)

    archived = Project(
        created_by_user_id=record.project.created_by_user_id, archived=True
    )
    record.db.add(archived)
    record.db.flush()
    record.work("stopped, archived", SessionState.STOPPED, RESERVED, project=archived)

    record.work("gone under it", SessionState.STOPPED, RESERVED)
    _is_gone(record, "gone under it")


def _work_with_documents(record: Record) -> None:
    db, container, project = record.db, record.container, record.project
    for read in ("awaiting", "published", "failed"):
        title = f"document {read}"
        run = record.work(title, SessionState.IDLE, RESERVED, done=True)
        registered_document(db, container, project, run, read)
    run = record.work("documents closed", SessionState.IDLE, None, done=True)
    record.close(registered_document(db, container, project, run, "published"))
    run = record.work("one of two closed", SessionState.IDLE, RESERVED, done=True)
    record.close(registered_document(db, container, project, run, "published"))
    container.document_service().register(project, run, "/work/Example/more.md")
    run = record.work("running with a document", SessionState.RUNNING, KEPT_RUNNING)
    registered_document(db, container, project, run, "awaiting")

    # Resumed once its environment was gone: its document stays where it was, and nothing
    # holds that.
    run = record.work("started afresh", SessionState.RUNNING, KEPT_RUNNING)
    document = registered_document(db, container, project, run, "published")
    source = db.get_one(Document, document.id)
    source.source_environment_id = record.environment("left behind")
    _is_gone(record, "left behind")


def _work_beside_other_work(record: Record) -> None:
    """Two needs of one environment, each with a lease of its own."""
    db, container, project = record.db, record.container, record.project
    run = record.work("clarified", SessionState.IDLE, RESERVED, done=True)
    registered_document(db, container, project, run, "published")
    record.work(
        "its clarification", SessionState.RUNNING, KEPT_RUNNING, env_id="clarified"
    )
    record.work("two projects'", SessionState.STOPPED, RESERVED)
    record.work(
        "the other project's",
        SessionState.HELD,
        KEPT_IDLE,
        hold=HoldKind.PAUSE,
        env_id="two projects'",
    )
    run = record.work("continued", SessionState.IDLE, None, done=True)
    record.close(registered_document(db, container, project, run, "published"))
    record.work(
        "its continuation", SessionState.STARTING, KEPT_RUNNING, env_id="continued"
    )


def _work_that_waits(record: Record) -> None:
    record.waiting_work("on its way", SessionState.STARTING, KEPT_RUNNING)
    for hold in WAITS:
        record.waiting_work(
            f"waits: {hold}", SessionState.HELD, KEPT_RUNNING, hold=hold
        )
    for hold in LETS_GO:
        record.waiting_work(f"waits: {hold}", SessionState.HELD, None, hold=hold)
    for state in (SessionState.STOPPED, SessionState.FAILED):
        record.waiting_work(f"{state} before it had one", state, None)


def _chats(record: Record) -> None:
    for state in (SessionState.RUNNING, SessionState.STARTING):
        record.chat(f"chat {state}", state, KEPT_RUNNING)
    record.chat("chat held", SessionState.HELD, KEPT_RUNNING, hold=HoldKind.OUTAGE)
    for state in (
        SessionState.IDLE,
        SessionState.STOPPED,
        SessionState.ENDED,
        SessionState.FAILED,
    ):
        record.chat(f"chat {state}", state, None)


def add_the_stores(record: Record) -> str:
    """Pilot's store, the one that it lost before, and what runs in each; the store's id.
    What runs there has the store's lease, and a work item of it its own too."""
    db = record.db
    lost = store_environment(
        db, "example-lost-store", state=GONE, ago=timedelta(days=9)
    ).id
    record.job("job in the lost store", SessionState.FAILED, RESERVED, store=lost)
    store = store_environment(db).id
    record.job("job", SessionState.RUNNING, KEPT_RUNNING, store=store)
    record.job("job failed", SessionState.FAILED, RESERVED, store=store)
    record.job("job done", SessionState.IDLE, None, store=store, done=True)
    record.job(
        "job paused", SessionState.HELD, KEPT_IDLE, store=store, hold=HoldKind.PAUSE
    )
    record.job("job starting", SessionState.STARTING, None, store=None)
    record.job("job queued", SessionState.HELD, None, store=None, hold=HoldKind.QUEUE)
    record.chat("chat in the store", SessionState.RUNNING, None, env_id=store)
    agent_session(db, record.project, SessionState.RUNNING, store).kind_code = "chat"
    db.flush()
    return store


def by_reason(needs: Iterable[Need | Lease | LeaseRegistration]) -> dict[str, On]:
    """What each is on, and its strength; no two have one reason."""
    listed = [(need.reason, (need.environment_id, need.strength)) for need in needs]
    assert len({reason for reason, _ in listed}) == len(listed)
    return dict(listed)


def leases(db: Session) -> list[Lease]:
    """Agents' leases, read afresh."""
    return list(
        db.scalars(
            select(Lease)
            .order_by(Lease.since, Lease.reason)
            .execution_options(populate_existing=True)
        )
    )


def registered(db: Session) -> list[LeaseRegistration]:
    """The registrations, read afresh."""
    return list(
        db.scalars(
            select(LeaseRegistration)
            .order_by(LeaseRegistration.since, LeaseRegistration.reason)
            .execution_options(populate_existing=True)
        )
    )


def held_at_agents(container: ServiceContainer) -> dict[str, On]:
    """What Agents has now, by the reasons, for a test on real commits."""
    with container.session_maker()() as db:
        return by_reason(leases(db))


def held_here(container: ServiceContainer) -> dict[str, On]:
    """What this app has now, by the reasons, for a test on real commits."""
    with container.session_maker()() as db:
        return by_reason(registered(db))


def last_list(container: ServiceContainer) -> int:
    """The number of the last list that Agents took of this app's."""
    with container.session_maker()() as db:
        return db.get_one(LeaseHolder, HOLDER).last_list


def _is_gone(record: Record, env_id: str) -> None:
    for row in (
        environment_row(record.db, env_id),
        record.db.get_one(Environment, env_id),
    ):
        assert row is not None
        row.last_state = GONE
    record.db.flush()
