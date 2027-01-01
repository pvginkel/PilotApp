"""This app's registrations of the leases that it holds at Agents, which are the truth of
them: which there are to be, worked out in one place from the record as it stands.

**What needs a lease**, as long as Agents knows neither the sessions nor what runs in
them:

- a work item, or a job once it is in the store, while its Session is `starting` or
  `running`, whatever its Item is, or `held`; but none for one that a pause or a usage
  halt holds before it has an environment, since either can last for days;
- one that may still go on there: its Session `stopped`, `failed` or owed a nudge while
  its Item isn't done, or a document open that it registered there;
- a chat's run in an environment that isn't the store, while Claude is answering, and
  before that while a message to it is on its way (`leases_ahead`);
- the store, and the environment that the deployment names as the store even once
  another one is, always; and a store that an update is to create, from the update on, on no
  environment until the record names that.

Whatever else runs in the store is kept by the store's own.

**Everything is read in one statement** (`NEEDS`), so in one snapshot. Whatever swaps one
need for another in the record does it in one transaction, as the close of a run's last
document and its continuation's placing are, and so no read ever finds a gap between the
two. No place that changes the record writes a registration, but for the mark of one that
is ahead of its message.

**One step at a time** brings the table in line, across processes too (`step`), and gives
the list of what is there its number, above every earlier one's.
"""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    CTE,
    ColumnElement,
    CompoundSelect,
    Integer,
    Select,
    Text,
    Uuid,
    and_,
    bindparam,
    case,
    cast,
    exists,
    func,
    literal,
    null,
    or_,
    select,
    union_all,
)
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session

from app.agents.calls import LeaseStrength, ListedLease
from app.database import scoped_session
from app.models import (
    LEASE_LIST_NUMBERS,
    Document,
    Hold,
    Item,
    LeaseRegistration,
    Project,
    StandaloneChat,
    StandaloneChatRun,
    StoreUpdate,
    Work,
)
from app.models import Session as AgentSession
from app.models.reference import LEASE_STRENGTH, SessionState, StoreUpdateAct
from app.services.environment_store import EnvironmentStore, the_recorded_store
from app.services.holds import KEEPS_NOTHING_UP
from app.services.leases_ahead import mark, take_left_off

if TYPE_CHECKING:
    from app.services.container import ServiceContainer
    from app.services.environment_copies import EnvironmentCopies

STEP_LOCK = 646
"""The advisory lock's class of the step, its second key 0."""

STORE = "store"
"""What the store's lease is held for, and so is that of the store that the deployment
names. A work item's is held for `work/<id>`, a chat's for `chat/<id>`."""

_WORK = "work/"

STORES_REASON = "Pilot runs in it"
"""Why the store is kept, in a line for a person."""

UNTITLEDS_REASON = "A work item with no title"
"""The reason of a work item whose title is of spaces alone, which is saved as none. Any
other has its title for its reason."""

_GOES_ON = (SessionState.RUNNING, SessionState.STARTING)
_MAY_GO_ON = (SessionState.STOPPED, SessionState.FAILED)


def _of_the_runs() -> Select[*tuple[Any, ...]]:
    """The needs of the work items and the jobs."""
    for_days = exists().where(
        Hold.session_id == AgentSession.id,
        Hold.ended_at.is_(None),
        Hold.kind_code.in_(KEEPS_NOTHING_UP),
    )
    is_held = AgentSession.state_code == SessionState.HELD
    is_in_one = AgentSession.environment_id.is_not(None)
    by_its_session = case(
        # A job has none until it is in the store.
        (and_(~is_in_one, Work.repo.is_(None)), None),
        (
            or_(AgentSession.state_code.in_(_GOES_ON), and_(is_held, ~for_days)),
            _strength(LeaseStrength.KEPT_RUNNING),
        ),
        (~is_in_one, None),
        (is_held, _strength(LeaseStrength.KEPT_IDLE)),
        (
            and_(
                Item.done_at.is_(None),
                or_(
                    AgentSession.state_code.in_(_MAY_GO_ON),
                    AgentSession.nudge_owed_at.is_not(None),
                ),
            ),
            _strength(LeaseStrength.RESERVED),
        ),
    )
    runs = (
        select(
            Work.id,
            Work.repo,
            case((Work.repo.is_not(None), Project.slug)).label("slug"),
            Item.title,
            Item.created_at,
            AgentSession.environment_id,
            by_its_session.label("strength"),
        )
        .join(AgentSession, AgentSession.id == Work.id)
        .join(Item, Item.id == Work.id)
        .join(Project, Project.id == Work.project_id)
        .subquery("runs")
    )
    documents = _open_documents().subquery("documents")
    return (
        select(
            runs.c.id.label("work_id"),
            null().cast(Uuid).label("standalone_chat_id"),
            case(
                (runs.c.strength.is_not(None), runs.c.environment_id),
                else_=documents.c.environment_id,
            ).label("environment_id"),
            func.coalesce(runs.c.title, literal(UNTITLEDS_REASON, Text)).label(
                "reason"
            ),
            func.coalesce(runs.c.strength, _strength(LeaseStrength.RESERVED)).label(
                "strength"
            ),
            runs.c.created_at.label("since"),
            runs.c.repo,
            runs.c.slug.label("environment_name"),
        )
        .outerjoin(documents, documents.c.session_id == runs.c.id)
        .where(or_(runs.c.strength.is_not(None), documents.c.session_id.is_not(None)))
    )


def _open_documents() -> Select[uuid.UUID | None, str | None]:
    """Each Session with open documents that it registered, and the environment that they
    are in. One whose are in two started afresh in the later, since the other was gone."""
    return (
        select(
            Item.created_by_session_id.label("session_id"),
            Document.source_environment_id.label("environment_id"),
        )
        .join(Document, Document.id == Item.id)
        .join(AgentSession, AgentSession.id == Item.created_by_session_id)
        .where(Item.done_at.is_(None), Document.source_environment_id.is_not(None))
        .ext(distinct_on(Item.created_by_session_id))
        .order_by(
            Item.created_by_session_id,
            Document.source_environment_id.is_distinct_from(
                AgentSession.environment_id
            ),
            Document.source_environment_id,
        )
    )


def _chats_answering(store: CTE) -> Select[*tuple[Any, ...]]:
    """The chats in which Claude is answering, but for those in the store."""
    in_the_store = AgentSession.environment_id == func.coalesce(
        select(store.c.id).scalar_subquery(), bindparam(_NAMED, type_=Text)
    )
    return (
        select(
            StandaloneChat.id,
            AgentSession.environment_id,
            StandaloneChat.title,
            StandaloneChat.last_message_at,
        )
        .join(
            StandaloneChatRun, StandaloneChatRun.standalone_chat_id == StandaloneChat.id
        )
        .join(AgentSession, AgentSession.id == StandaloneChatRun.id)
        .where(
            AgentSession.state_code.in_((*_GOES_ON, SessionState.HELD)),
            AgentSession.environment_id.is_not(None),
            in_the_store.is_not(True),
        )
        .ext(distinct_on(StandaloneChat.id))
        .order_by(StandaloneChat.id, AgentSession.created_at.desc())
    )


def _of_the_chats(chats: CTE) -> Select[*tuple[Any, ...]]:
    """The needs of the chats in which Claude is answering."""
    return select(
        null(),
        chats.c.id,
        chats.c.environment_id,
        chats.c.title,
        _strength(LeaseStrength.KEPT_RUNNING),
        chats.c.last_message_at,
        null(),
        null(),
    )


def _of_the_messages(chats: CTE) -> Select[*tuple[Any, ...]]:
    """The needs of the messages that are on their way to a chat at rest: each has the
    registration that was made for it, as it is. One of `chats` needs its own, which a
    second message to it may stand ahead at too."""
    return select(
        null(),
        LeaseRegistration.standalone_chat_id,
        LeaseRegistration.environment_id,
        LeaseRegistration.reason,
        _strength(LeaseStrength.KEPT_RUNNING),
        LeaseRegistration.since,
        null(),
        null(),
    ).where(
        LeaseRegistration.ahead_since.is_not(None),
        ~exists().where(chats.c.id == LeaseRegistration.standalone_chat_id),
    )


def _of_the_store(store: CTE) -> Select[*tuple[Any, ...]]:
    """The need of the store that the record names."""
    return select(
        null(),
        null(),
        store.c.id,
        literal(STORES_REASON, Text),
        _strength(LeaseStrength.KEPT_RUNNING),
        store.c.made,
        null(),
        null(),
    )


def _of_a_store_to_be(store: CTE) -> Select[*tuple[Any, ...]]:
    """The need of the store that an update is to create while the record names none. It is
    created under that lease, and once the record names it, it has the same one."""
    return select(
        null(),
        null(),
        null(),
        literal(STORES_REASON, Text),
        _strength(LeaseStrength.KEPT_RUNNING),
        StoreUpdate.made_at,
        null(),
        null(),
    ).where(
        StoreUpdate.lifted_at.is_(None),
        StoreUpdate.act_code == StoreUpdateAct.CREATE,
        ~exists().where(store.c.id.is_not(None)),
    )


def _all_of_them() -> CompoundSelect[*tuple[Any, ...]]:
    store = the_recorded_store().cte("store")
    chats = _chats_answering(store).cte("chats")
    return union_all(
        _of_the_runs(),
        _of_the_chats(chats),
        _of_the_messages(chats),
        _of_the_store(store),
        _of_a_store_to_be(store),
    )


def _strength(strength: LeaseStrength) -> ColumnElement[LeaseStrength]:
    return literal(strength, LEASE_STRENGTH)


_NAMED = "store_by_the_setting"
"""The parameter of `NEEDS` with the store that the deployment names."""

NEEDS = _all_of_them().execution_options(max_statement_length=4_500)
"""What needs a lease: the columns are `Need`'s. It is one statement, and so a long one,
since two would read the record at two moments."""


@dataclass(frozen=True)
class Need:
    """What needs a lease now, and the lease that it needs."""

    work_id: uuid.UUID | None
    standalone_chat_id: uuid.UUID | None
    environment_id: str | None
    """None for what still waits for one of the pool, and for a store that is to be
    created."""
    reason: str
    strength: LeaseStrength
    since: datetime | None
    """When it was placed; None for the store that the deployment names, which nothing
    placed."""
    repo: str | None
    environment_name: str | None


@dataclass(frozen=True)
class LeaseList:
    """All the leases that this app holds, as the table had them behind a step."""

    number: int
    leases: tuple[ListedLease, ...]


class LeaseRegistrations:
    """Says which leases are needed, and keeps the table of them."""

    def __init__(
        self,
        container: "ServiceContainer",
        environment_copies: "EnvironmentCopies",
    ) -> None:
        """
        Args:
            container: Gives each step a database session, and the store that the
                deployment names
            environment_copies: Has a copy of that one, which nothing else may have
                touched yet
        """
        self._container = container
        self._copies = environment_copies

    def needs(self, db: Session) -> list[Need]:
        """What needs a lease, as the record has it in one snapshot."""
        store: EnvironmentStore = self._container.environment_store()
        named = store.named_by_the_setting
        needs = [
            Need(**row._mapping) for row in db.execute(NEEDS, {_NAMED: named}).all()
        ]
        stores = {need.environment_id for need in needs if _is_a_stores(need)}
        if named is not None and named not in stores:
            needs.append(
                Need(
                    work_id=None,
                    standalone_chat_id=None,
                    environment_id=named,
                    reason=STORES_REASON,
                    strength=LeaseStrength.KEPT_RUNNING,
                    since=None,
                    repo=None,
                    environment_name=None,
                )
            )
        return needs

    def bring_in_line(self, *, looks_for_left_marks: bool = False) -> LeaseList:
        """A `step` in a transaction of its own. Whoever calls it has none open."""
        with scoped_session(self._container) as db:
            return self.step(db, looks_for_left_marks=looks_for_left_marks)

    def step(
        self,
        db: Session,
        *,
        ahead_for: uuid.UUID | None = None,
        looks_for_left_marks: bool = False,
    ) -> LeaseList:
        """Have a registration for each need and no other, and give the whole list, with
        its number, in `db`'s transaction, which begins with this and is committed right
        behind it. It waits until no other step is under way, in this process or another,
        and then reads the record.

        Args:
            ahead_for: A chat that a message is on its way to, whose registration is to
                stand ahead of that (`leases_ahead`)
            looks_for_left_marks: Whether a registration that no message is on its way
                for any more has its mark taken off first
        """
        _wait_for_the_turn(db)
        now = datetime.now(UTC)
        if looks_for_left_marks:
            take_left_off(db)
        if ahead_for is not None:
            mark(db, ahead_for, now)
        needs = self.needs(db)
        rows = {
            _held_for(row): row
            for row in db.scalars(
                select(LeaseRegistration)
                .order_by(LeaseRegistration.id)
                .execution_options(populate_existing=True)
            )
        }
        kept = [self._registered(db, rows, need, now) for need in needs]
        for row in rows.values():
            db.delete(row)
        db.flush()
        number = db.scalar(select(LEASE_LIST_NUMBERS.next_value()))
        assert number is not None
        return LeaseList(number, tuple(_as_listed(row) for row in kept))

    def _registered(
        self,
        db: Session,
        rows: dict[Any, LeaseRegistration],
        need: Need,
        now: datetime,
    ) -> LeaseRegistration:
        """The registration for the need, taken out of `rows` where it is there. A store
        that was created has the one that was there for it before."""
        row = rows.pop(_held_for(need), None)
        if row is None and _is_a_stores(need):
            row = rows.pop(None, None)
        if row is None:
            row = LeaseRegistration(
                id=uuid.uuid4(),
                work_id=need.work_id,
                standalone_chat_id=need.standalone_chat_id,
                since=now,
            )
            if _is_a_stores(need) and need.environment_id is not None:
                self._copies.mention(db, need.environment_id)
            db.add(row)
        row.environment_id = need.environment_id
        row.reason = need.reason
        row.strength = need.strength
        row.repo = need.repo
        row.environment_name = need.environment_name
        if need.since is not None:
            row.since = need.since
        return row


def for_a_chat(chat_id: uuid.UUID) -> str:
    """What the lease of a chat is held for."""
    return f"chat/{chat_id}"


def work_held_for(held_for: str) -> uuid.UUID | None:
    """The Work, a work item's or a job's, that a lease of this app's is held for; None
    for a chat's lease and for the store's."""
    if not held_for.startswith(_WORK):
        return None
    return uuid.UUID(held_for.removeprefix(_WORK))


def _held_for(of: Need | LeaseRegistration) -> uuid.UUID | str | None:
    """What tells a registration from every other: its Work, its chat, or for a store its
    environment, None for the one that is to be created."""
    return of.work_id or of.standalone_chat_id or of.environment_id


def _is_a_stores(need: Need) -> bool:
    return need.work_id is None and need.standalone_chat_id is None


def _as_listed(row: LeaseRegistration) -> ListedLease:
    if row.work_id is not None:
        held_for = f"{_WORK}{row.work_id}"
    elif row.standalone_chat_id is not None:
        held_for = for_a_chat(row.standalone_chat_id)
    else:
        held_for = STORE
    return ListedLease(
        id=row.id,
        held_for=held_for,
        reason=row.reason,
        strength=row.strength,
        since=row.since,
        environment_id=row.environment_id,
        repo=row.repo,
        environment_name=row.environment_name,
    )


def _wait_for_the_turn(db: Session) -> None:
    """Take the step's turn, held until `db`'s transaction ends."""
    db.execute(
        select(
            func.pg_advisory_xact_lock(
                cast(literal(STEP_LOCK), Integer), cast(literal(0), Integer)
            )
        )
    )
