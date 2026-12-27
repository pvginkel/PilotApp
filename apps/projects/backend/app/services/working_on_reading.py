"""A `Reading` of what Pilot is working on, made once from the rows as they
stand (DB 294 to 296), and the statements it sends, each built once, when
first sent: every hold at once (`_holding`), and the Items that are Pilot's,
each of `Reading.pilots`'s states by one of its own (`working_on`)."""

import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from functools import cache, cached_property
from typing import Any

from sqlalchemy import (
    ColumnElement,
    Select,
    Subquery,
    and_,
    bindparam,
    false,
    func,
    literal,
    or_,
    select,
    union_all,
)
from sqlalchemy.orm import QueryableAttribute, Session, aliased

from app.engine import claims, researches
from app.engine.claims import claimed
from app.engine.documents import awaiting_read
from app.engine.record_close import CANCELLED, TURN_ENDED
from app.models import (
    Block,
    ClarificationRun,
    Document,
    Item,
    Turn,
    Work,
    WriterQuestion,
)
from app.models import Session as AgentSession
from app.models.reference import SessionState, WorkTrigger
from app.schemas.timeline_parts import Doing
from app.services.start_gate import WORK_KIND
from app.services.store_update_service import stopped_for_unlifted

_GOING = (
    SessionState.HELD,
    SessionState.STARTING,
    SessionState.RUNNING,
    SessionState.IDLE,
)
"""The states of a Session the server goes on with by itself while its Item
is open (DB 294)."""

_PULSING = (SessionState.HELD, SessionState.STARTING, SessionState.RUNNING)
"""The states in which the line of what Pilot does pulses: queued or held,
starting, or running (F13.7)."""

_DOWN = (SessionState.FAILED, SessionState.STOPPED)
"""The states of a Work that hand its run's Blocks back unless it is in
flight all the same: owed its nudge, or the store update's retry."""


@dataclass(frozen=True)
class PilotsWork:
    """What Pilot does on an item that is Pilot's, the work item its line
    links, and whether that line pulses (F13.7)."""

    doing: Doing
    work_id: uuid.UUID | None
    """The registering work item, the pass's job, or the work item the
    standing naming of its first held Block names; none while its writer is
    asked, whose words stand still."""
    pulse: bool
    asked_in: uuid.UUID | None
    """While the run holding its Blocks waits on the person: the run's open
    document; else none."""


def in_flight(
    item: type[Item], session: type[AgentSession], work: type[Work]
) -> ColumnElement[bool]:
    """DB 294 on one Work's rows, aliases of one id, true or false on a row
    that has them: its Item open, and its Session `held`, `starting`,
    `running` or `idle`, or owed its nudge (DB 232, 269; the quota wall's
    `failed` among them), or a job the Store Update not lifted yet stopped,
    which its lift retries (DB 281)."""
    return and_(
        item.done_at.is_(None),
        or_(
            session.state_code.in_(_GOING),
            session.nudge_owed_at.is_not(None),
            and_(
                session.state_code == SessionState.STOPPED,
                work.retried_by_id.is_(None),
                stopped_for_unlifted(session),
            ),
        ),
    )


@dataclass(frozen=True)
class _Rows:
    """One Work's rows, aliased: its Item, its Session and its Work."""

    item: type[Item]
    session: type[AgentSession]
    work: type[Work]

    @staticmethod
    def new() -> "_Rows":
        return _Rows(aliased(Item), aliased(AgentSession), aliased(Work))

    def select(self, *where: ColumnElement[bool]) -> Select[uuid.UUID]:
        """The Works' ids `where` selects, joined to their Items and
        Sessions, every other FROM correlated to an enclosing select at any
        depth."""
        return (
            select(self.work.id)
            .join(self.item, self.item.id == self.work.id)
            .join(self.session, self.session.id == self.work.id)
            .where(*where)
            .correlate_except(self.work, self.item, self.session)
        )

    def in_flight(self) -> ColumnElement[bool]:
        return in_flight(self.item, self.session, self.work)

    def down(self) -> ColumnElement[bool]:
        """These rows `failed` or `stopped` and not in flight: a person's
        Stop, the take-over's, an interrupted turn, a failure (DB 294)."""
        return and_(self.session.state_code.in_(_DOWN), ~self.in_flight())


def _researchable() -> ColumnElement[bool]:
    """A Block with neither an answer, a claim included, nor a `done`: one a
    standing research holds (DB 293)."""
    return and_(Block.answer.is_(None), Block.done_at.is_(None))


def _standing() -> Subquery:
    """The standing namings that still apply, one per Block: a claimed
    action's standing Claim Assignment (DB 260), and the standing Research
    Assignment of a Block with neither an answer nor a `done` (DB 292); the
    Block's id, the Work's and whether it is a research."""
    claim = claims.standing().subquery()
    research = researches.standing().subquery()
    return union_all(
        select(claim.c.block_id, claim.c.work_id, literal(False).label("research"))
        .join(Block, Block.id == claim.c.block_id)
        .where(claimed()),
        select(
            research.c.block_id,
            research.c.work_id,
            literal(True).label("research"),
        )
        .join(Block, Block.id == research.c.block_id)
        .where(_researchable()),
    ).subquery()


def _any(condition: ColumnElement[bool]) -> ColumnElement[bool]:
    """Whether `condition` holds on a row of the group, false where no row
    has the columns it reads."""
    return func.coalesce(func.bool_or(condition), false())


_HOLDING_LENGTH = 5_600
"""The longest `_holding()` compiles to for PostgreSQL: the one statement of
the reading over 2,000 characters, kept whole so that every hold is read at
once."""


@cache
def _holding() -> Select[int, uuid.UUID, bool, bool, bool, bool, bool]:
    """Each standing naming that still applies, with what its run makes of
    its Block, one row per Block: `holding`, the run neither handing it back,
    nor done with it, nor ended by a Cancel (DB 299); `going_on`, something
    of the run in flight, a document of it awaiting its read among them, the
    job after its turn placed once it is read; `pulse`, a Session of the run,
    a Work's or the latest job's after one of their turns, queued or held,
    starting or running; `closed`, a Work of the run closed for good. Its
    length's bound rides on it as the execution option
    `max_statement_length`."""
    standing = _standing()
    named = aliased(AgentSession)
    member = _Rows.new()
    job = _Rows.new()
    clarification = aliased(ClarificationRun)
    asked = aliased(Block)
    registered = aliased(Item)
    document = aliased(Document)
    unread = aliased(Item)
    closed = aliased(Item)
    asked_nothing = ~(
        select(asked.id)
        .join(registered, registered.id == asked.document_id)
        .where(registered.created_by_session_id == member.work.id)
        .correlate_except(asked, registered)
        .exists()
    )
    awaiting = (
        select(document.id)
        .join(unread, unread.id == document.id)
        .where(
            unread.created_by_session_id == member.work.id,
            awaiting_read(unread, document),
        )
        .correlate_except(document, unread)
        .exists()
    )
    done_with = and_(
        member.item.done_cause_code == TURN_ENDED,
        clarification.id.is_(None),
        job.item.done_at.is_not(None),
        asked_nothing,
    )
    cancelled = (
        select(closed.id)
        .where(
            closed.created_by_session_id == member.work.id,
            # A work item's Item is created by its own Session; its close
            # for good is `closed`'s.
            closed.id != member.work.id,
            closed.done_cause_code == CANCELLED,
        )
        .correlate_except(closed)
        .exists()
    )
    return (
        select(
            standing.c.block_id,
            standing.c.work_id,
            standing.c.research,
            and_(
                ~_any(member.down()),
                ~_any(job.down()),
                ~_any(done_with),
                ~_any(cancelled),
            ).label("holding"),
            or_(_any(member.in_flight()), _any(job.in_flight()), _any(awaiting)).label(
                "going_on"
            ),
            or_(
                _any(member.session.state_code.in_(_PULSING)),
                _any(job.session.state_code.in_(_PULSING)),
            ).label("pulse"),
            _any(member.item.done_cause_code == CANCELLED).label("closed"),
        )
        .select_from(standing)
        .join(named, named.id == standing.c.work_id)
        .join(
            member.session,
            and_(
                member.session.kind_code == WORK_KIND,
                or_(
                    member.session.id == standing.c.work_id,
                    member.session.conversation_id == named.conversation_id,
                ),
            ),
        )
        .join(member.work, member.work.id == member.session.id)
        .join(member.item, member.item.id == member.session.id)
        .outerjoin(
            job.work,
            and_(
                job.work.trigger_code == WorkTrigger.WORKER_TURN_ENDED,
                job.work.trigger_item_id == member.work.id,
                job.work.retried_by_id.is_(None),
            ),
        )
        .outerjoin(job.item, job.item.id == job.work.id)
        .outerjoin(job.session, job.session.id == job.work.id)
        .outerjoin(clarification, clarification.id == member.work.id)
        .group_by(standing.c.block_id, standing.c.work_id, standing.c.research)
        .execution_options(max_statement_length=_HOLDING_LENGTH)
    )


def unanswered() -> ColumnElement[bool]:
    """A Block unanswered (DB 154), as a query's condition on it: with no
    `done`, and no answer or a claim."""
    return and_(Block.done_at.is_(None), or_(Block.answer.is_(None), claimed()))


def _all_held(document: type[Item], held: ColumnElement[bool]) -> ColumnElement[bool]:
    """The document `document` has a Block unanswered, and every one is
    `held`, a condition on a Block."""
    open_ = (
        select(Block.id)
        .where(Block.document_id == document.id, unanswered())
        .correlate_except(Block)
    )
    return and_(open_.exists(), ~open_.where(~held).exists())


def _registered(document: type[Item]) -> ColumnElement[bool]:
    """The Item `document` is a registered document (`source_path` set),
    never a work item, which its own Session creates too."""
    own = aliased(Document)
    return (
        select(own.id)
        .where(own.id == document.id, own.source_path.is_not(None))
        .correlate_except(own)
        .exists()
    )


def _awaiting(document: type[Item]) -> ColumnElement[bool]:
    """The registered document `document`, or another its run registered,
    awaits its read (DB 246): the pass over them is placed only once none
    does (`TurnEndReadService`)."""
    row = aliased(Document)
    unread = aliased(Item)
    return and_(
        _registered(document),
        document.created_by_session_id.in_(
            select(unread.created_by_session_id)
            .join(row, row.id == unread.id)
            .where(awaiting_read(unread, row))
            .correlate_except(unread, row)
        ),
    )


def _pass_over(document: type[Item], job: _Rows) -> Select[uuid.UUID]:
    """The jobs `job` of the pass over the registered document `document`:
    the job after the turn of the run that registered it, a Retry of it
    included (DB 296). Never a work item: its own Session creates its Item
    too, which the job after its turn would otherwise find."""
    return job.select(
        job.work.trigger_code == WorkTrigger.WORKER_TURN_ENDED,
        job.work.trigger_item_id == document.created_by_session_id,
        _registered(document),
    )


def _passing(document: type[Item], job: _Rows) -> Select[uuid.UUID]:
    """The jobs `job` of the pass over the registered document `document`
    in flight."""
    return _pass_over(document, job).where(job.in_flight())


def _asked_about(
    query: Select[uuid.UUID],
    clarification_id: QueryableAttribute[Any],
    document: type[Item],
) -> Select[uuid.UUID]:
    """`query` narrowed to where `clarification_id` is the clarification run
    of a pass that asked the writer about a Block of `document` (DB 254,
    296)."""
    clarification = aliased(ClarificationRun)
    turn = aliased(Turn)
    question = aliased(WriterQuestion)
    asked = aliased(Block)
    return (
        query.join(clarification, clarification.id == clarification_id)
        .join(turn, turn.session_id == clarification.pass_id)
        .join(question, question.turn_id == turn.id)
        .join(asked, asked.id == question.block_id)
        .where(asked.document_id == document.id)
    )


def _asking(document: type[Item], run: _Rows) -> Select[uuid.UUID]:
    """The clarification runs `run` in flight that ask the writer about
    `document`."""
    return _asked_about(run.select(run.in_flight()), run.work.id, document)


def _replied(document: type[Item], job: _Rows) -> Select[uuid.UUID]:
    """The jobs `job` after the turn of a clarification run that asked the
    writer about `document`, a Retry of one included (DB 256, 296): the pass
    after the writer's reply."""
    return _asked_about(
        job.select(job.work.trigger_code == WorkTrigger.WORKER_TURN_ENDED),
        job.work.trigger_item_id,
        document,
    )


def _after_reply(document: type[Item], job: _Rows) -> Select[uuid.UUID]:
    """The jobs `job` after the writer's reply about `document` in flight."""
    return _replied(document, job).where(job.in_flight())


@cache
def _awaiting_items() -> Select[uuid.UUID, uuid.UUID | None]:
    """The open Items that await their run's read (`_awaiting`), each with
    the Work that registered it."""
    return select(Item.id, Item.created_by_session_id).where(
        Item.done_at.is_(None), _awaiting(Item)
    )


_State = tuple[Doing, Select[uuid.UUID, uuid.UUID, SessionState], bool]


@cache
def _in_flight_states() -> tuple[_State, ...]:
    """`Reading.pilots`'s states of a Work in flight on an open Item, in its
    order: what Pilot does in each; its statement, of the Item's id, the
    Work's and its Session's state, in the Work's timeline order; and
    whether the Item's line links the Work."""
    states: list[_State] = []
    for doing, state, linked in (
        (Doing.PRE_RULING, _passing, True),
        (Doing.ASKING_WRITER, _asking, False),
        (Doing.PRE_RULING, _after_reply, True),
    ):
        rows = _Rows.new()
        states.append(
            (
                doing,
                state(Item, rows)
                .with_only_columns(Item.id, rows.work.id, rows.session.state_code)
                .where(Item.done_at.is_(None))
                .order_by(rows.item.seq),
                linked,
            )
        )
    return tuple(states)


@cache
def _all_held_items() -> Select[uuid.UUID]:
    """The open Items with a Block unanswered and every one held, the held
    Blocks' ids bound as `held`."""
    return select(Item.id).where(
        Item.done_at.is_(None),
        _all_held(Item, Block.id.in_(bindparam("held", expanding=True))),
    )


@dataclass(frozen=True)
class Naming:
    """A standing naming that still applies, with what its run makes of its
    Block (`_holding`)."""

    block_id: int
    work_id: uuid.UUID
    research: bool
    holding: bool
    going_on: bool
    pulse: bool


class Reading:
    """What Pilot is working on as the rows stand, read from them once, when
    first asked, and kept by the read that made it alone (DB decision 71):
    a read makes its own after its last write, so that it sees that write."""

    def __init__(self, db: Session) -> None:
        self.db = db

    @cached_property
    def namings(self) -> tuple[Naming, ...]:
        """Every standing naming that still applies, as its run makes of its
        Block. A run one of whose Works was closed for good holds it no more
        once nothing of it is going on: a Work whose turn had ended holds it
        through the read of its documents and the job after its turn (DB
        348, 651); one closed while open hands it back already."""
        return tuple(
            Naming(
                block_id=row.block_id,
                work_id=row.work_id,
                research=row.research,
                holding=row.holding and (row.going_on or not row.closed),
                going_on=row.going_on,
                pulse=row.pulse,
            )
            for row in self.db.execute(_holding())
        )

    @cached_property
    def held_ids(self) -> frozenset[int]:
        """The ids of the held Blocks."""
        return frozenset(naming.block_id for naming in self.namings if naming.holding)

    def held(self) -> ColumnElement[bool]:
        """Whether a Block is held, as a query's condition on it, true or
        false and never null: its standing Claim Assignment's run holds the
        claimed action, or its standing Research Assignment's run holds the
        Block with neither an answer nor a `done` (DB 295, held through the
        run)."""
        return Block.id.in_(list(self.held_ids))

    @cached_property
    def found(self) -> Mapping[uuid.UUID, PilotsWork | None]:
        """Each Item that is Pilot's (DB 296), by its id, with what Pilot
        does on it as the first of `Reading.pilots`'s states that holds
        reads it; none for one Pilot's for its every open Block held alone,
        whose holds tell (`pilots_work`)."""
        found: dict[uuid.UUID, PilotsWork | None] = {}
        for item_id, run_id in self.db.execute(_awaiting_items()):
            found.setdefault(
                item_id, PilotsWork(Doing.AWAITING_RUN, run_id, False, None)
            )
        for doing, statement, linked in _in_flight_states():
            for item_id, work_id, state in self.db.execute(statement):
                found.setdefault(
                    item_id,
                    PilotsWork(
                        doing, work_id if linked else None, state in _PULSING, None
                    ),
                )
        if self.held_ids:
            for item_id in self.db.scalars(
                _all_held_items(), {"held": list(self.held_ids)}
            ):
                found.setdefault(item_id, None)
        return found

    def pilots(self, document: type[Item] = Item) -> ColumnElement[bool]:
        """Whether the Item `document` is Pilot's (DB 296), as a query's
        condition on it: open, and it or another document of its run
        awaiting its read; or a pass over it in flight, its Retry included;
        or the clarification run that asks its writer, or the job after that
        run's turn; or with a Block unanswered and every one held. Every
        other open Item is the person's."""
        return document.id.in_(list(self.found))
