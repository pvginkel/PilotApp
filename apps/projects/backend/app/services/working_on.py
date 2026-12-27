"""What Pilot is working on (F13.7, F21.6, F28.9, F52.3, F59.1, F94.5; DB 294
to 296), read from the rows at every read and never stored: whether a Work is
in flight, whether a Block is held and by which run, whether a registered
document is Pilot's, with what Pilot does on it, the work item to link and
whether its line pulses, and which of Pilot's jobs shows on an item.
`waiting()`, and through it the badge, the project's status and the standing
notification, reads it from here, and so does every other reader of what
Pilot does on an item.

A hold lasts through the run (the rulings of slice 036's planning, over DB 262
and 295): the Work a Block's standing Claim Assignment or Research Assignment
names and the Works on its conversation (DB 183), the clarification runs
among them, each with the job after its turn, a Retry of it included. The run
is done with the Block once the job after the turn of one of its Works, a
clarification run's never, has ended and that turn registered no document
with a Block in it: it asked the person nothing. It hands the Block back at
once while one of its Works, or the latest job after one of their turns,
stands failed or stopped otherwise than by the server's own resumable stops;
a Resume or a Retry holds it again. A person's Cancel on a document of the
run ends it (DB 297 to 299): once one of its documents is closed `cancelled`
it holds nothing. Until then the Block is held, whether something of the run
is in flight or the run waits on the person's answer to a document it
registered.

A read takes what Pilot is working on from a `Reading` of its own, made
after its last write: every hold read at once, by one grouped query over the
standing namings and the Works of their runs (`_holding`), which no Block or
Item correlates, and then the Items that are Pilot's, each of
`Reading.pilots`'s states by a query of its own. A statement that reads a
Block held, or an Item Pilot's, takes the ids the reading found, never the
reading's own SQL.

A statement that a read of the timeline sends from here through aliases is
built once, when first sent, and each read binds its ids into it as
parameters, so that it holds no row it read: building one, its aliases'
columns among it, costs more than PostgreSQL's run of it.
"""

import uuid
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from functools import cache
from typing import Any

from sqlalchemy import (
    BindParameter,
    ColumnElement,
    Select,
    and_,
    bindparam,
    func,
    literal,
    or_,
    select,
)
from sqlalchemy.orm import QueryableAttribute, Session, aliased

from app.engine.record_close import WITHDRAWN
from app.models import Block, Document, Item, PilotNote, Work
from app.models import Session as AgentSession
from app.models.reference import WorkTrigger
from app.schemas.timeline_parts import Doing
from app.services.start_gate import WORK_KIND
from app.services.working_on_reading import (
    PilotsWork,
    Reading,
    _after_reply,
    _all_held,
    _asking,
    _pass_over,
    _passing,
    _replied,
    _Rows,
)


@dataclass(frozen=True)
class Hold:
    """A held Block (DB 295, held through the run)."""

    document_id: uuid.UUID
    work_id: uuid.UUID
    """The work item its standing naming names (DB 260, 292)."""
    research: bool
    """A research's naming, else a claim's."""
    going_on: bool
    """Something of its run in flight; else the run waits on the person."""
    pulse: bool
    """A Session of its run, a Work's or a job's after a turn, queued or
    held, starting or running."""
    asked_in: uuid.UUID | None
    """While the run waits on the person: the open document it registered
    that they answer, the first on the timeline that is theirs with no Block
    held, else its first (`_asked_in`); else none."""

    @property
    def doing(self) -> Doing:
        """What Pilot does on the Block."""
        if not self.going_on:
            return Doing.WAITING_ON_ANSWER
        return Doing.RESEARCHING if self.research else Doing.DOING


@dataclass(frozen=True)
class Holds:
    """The named Blocks of some documents as the reading reads them."""

    held: Mapping[int, Hold]
    """The held Blocks by their ids, each document's in its order."""
    undone: frozenset[int]
    """The claimed actions whose standing Claim Assignment's run handed
    them back to the person, their `done` unwritten (DB 262; F21.6)."""


def run_of(
    work_id: ColumnElement[uuid.UUID] | QueryableAttribute[uuid.UUID | None],
) -> Select[uuid.UUID]:
    """The Works of the run the Work `work_id` begins: it and every worker's
    Work on its conversation (DB 183), its continuations and its
    clarification runs."""
    named = aliased(AgentSession)
    each = _Rows.new()
    conversation = (
        select(named.conversation_id)
        .where(named.id == work_id)
        .correlate_except(named)
        .scalar_subquery()
    )
    return each.select(
        each.session.kind_code == WORK_KIND,
        or_(each.work.id == work_id, each.session.conversation_id == conversation),
    )


def _documents_of(
    work_id: ColumnElement[uuid.UUID] | QueryableAttribute[uuid.UUID | None],
    registered: type[Item],
) -> Select[uuid.UUID]:
    """The open registered documents `registered` of the run the Work
    `work_id` begins, in timeline order."""
    document = aliased(Document)
    return (
        select(registered.id)
        .join(document, document.id == registered.id)
        .where(
            registered.created_by_session_id.in_(run_of(work_id)),
            registered.done_at.is_(None),
            document.source_path.is_not(None),
        )
        .order_by(registered.seq)
        .correlate_except(registered, document)
    )


def _answerable(document: type[Item]) -> ColumnElement[bool]:
    """The Item `document` is the person's with no Block held: not among the
    Items bound as `pilots`, and with no Block among those bound as
    `held`."""
    held_blocks = (
        select(Block.id)
        .where(
            Block.document_id == document.id,
            Block.id.in_(bindparam("held", expanding=True)),
        )
        .correlate_except(Block)
    )
    return and_(
        ~document.id.in_(bindparam("pilots", expanding=True)), ~held_blocks.exists()
    )


@cache
def _documents_asked() -> Select[uuid.UUID, uuid.UUID | None]:
    """Each Work bound as `works`, with the first open registered document
    on the timeline of the run it begins that is the person's with no Block
    held (`_answerable`), else the run's first, or none."""
    start = aliased(Work)
    answerable = aliased(Item)
    return select(
        start.id,
        func.coalesce(
            _documents_of(start.id, answerable)
            .where(_answerable(answerable))
            .limit(1)
            .scalar_subquery(),
            _documents_of(start.id, aliased(Item)).limit(1).scalar_subquery(),
        ),
    ).where(start.id.in_(bindparam("works", expanding=True)))


def _asked_in(
    reading: Reading, work_ids: Collection[uuid.UUID]
) -> dict[uuid.UUID, uuid.UUID]:
    """The open registered document the person answers while the run each
    Work of `work_ids` begins holds a Block with nothing of it in flight, by
    the Work's id, where the run has one, as `reading` reads them: the first
    on the run's timeline that is theirs with no Block held, so that another
    run's hold on an earlier one sends them to one they can answer; else the
    run's first."""
    return {
        work_id: document_id
        for work_id, document_id in reading.db.execute(
            _documents_asked(),
            {
                "works": list(work_ids),
                "pilots": list(reading.found),
                "held": list(reading.held_ids),
            },
        )
        if document_id is not None
    }


def holds(reading: Reading, document_ids: Collection[uuid.UUID]) -> Holds:
    """The named Blocks of the documents `document_ids` as `reading` reads
    them: the held ones, each document's in its order, and the claimed
    actions handed back."""
    if not reading.namings or not document_ids:
        return Holds({}, frozenset())
    named = {naming.block_id: naming for naming in reading.namings}
    placed = reading.db.execute(
        select(Block.id, Block.document_id)
        .where(Block.id.in_(list(named)), Block.document_id.in_(list(document_ids)))
        .order_by(Block.document_id, Block.position)
    ).all()
    waiting = {
        named[block_id].work_id
        for block_id, _ in placed
        if named[block_id].holding and not named[block_id].going_on
    }
    asked = _asked_in(reading, waiting) if waiting else {}
    held: dict[int, Hold] = {}
    undone: set[int] = set()
    for block_id, document_id in placed:
        naming = named[block_id]
        if not naming.holding:
            if not naming.research:
                undone.add(block_id)
            continue
        held[block_id] = Hold(
            document_id=document_id,
            work_id=naming.work_id,
            research=naming.research,
            going_on=naming.going_on,
            pulse=naming.pulse,
            asked_in=None if naming.going_on else asked.get(naming.work_id),
        )
    return Holds(held, frozenset(undone))


def pilots_work(
    reading: Reading, item_ids: Collection[uuid.UUID]
) -> dict[uuid.UUID, PilotsWork]:
    """What Pilot does on each of the Items `item_ids` that is Pilot's (DB
    296), by its id, read from `Reading.pilots`'s own states in its order, as
    `reading` reads them; an Item that is the person's is left out."""
    found: dict[uuid.UUID, PilotsWork] = {}
    held_documents: list[uuid.UUID] = []
    for item_id in item_ids:
        if item_id not in reading.found:
            continue
        work = reading.found[item_id]
        if work is None:
            held_documents.append(item_id)
        else:
            found[item_id] = work
    if held_documents:
        held = holds(reading, held_documents).held.values()
        for document_id in held_documents:
            mine = [hold for hold in held if hold.document_id == document_id]
            first = ([hold for hold in mine if hold.going_on] or mine)[0]
            found[document_id] = PilotsWork(
                first.doing, first.work_id, first.pulse, first.asked_in
            )
    return found


PILOTS_ITEM = "Pilot is working on the item"
"""Why a document that is Pilot's takes no answer, Done or paste-back of a
person's (DB 295, 296)."""


def pilots_refusal(
    reading: Reading, item_id: uuid.UUID, local_id: str | None
) -> str | None:
    """Why the Item takes no answer, Done or paste-back of a person's: it is
    Pilot's, or Pilot holds its Block `local_id`, or, with none named, any
    Block of it (DB 295); none where it takes one. Read under the project's
    row, no hold begins before the write."""
    if item_id in reading.found:
        return PILOTS_ITEM
    held = select(Block.local_id).where(Block.document_id == item_id, reading.held())
    if local_id is not None:
        held = held.where(Block.local_id == local_id)
    held_ids = list(reading.db.scalars(held.order_by(Block.position)))
    if not held_ids:
        return None
    named = "block" if len(held_ids) == 1 else "blocks"
    return f"Pilot is working on {named} {', '.join(held_ids)}"


@dataclass(frozen=True)
class JobsOn:
    """Pilot's jobs on items (F59.1), by the jobs' ids."""

    shown: Mapping[uuid.UUID, uuid.UUID]
    """The job each item shows, by the item's id."""
    after_turn: Mapping[uuid.UUID, uuid.UUID]
    """The job after each worker's run's turn, by the run's id."""


def _not_withdrawn(job: _Rows) -> ColumnElement[bool]:
    """The job `job` was not withdrawn before its brief (`JobService.withdraw`)."""
    return job.item.done_cause_code.is_distinct_from(WITHDRAWN)


@cache
def _passes_on() -> tuple[Select[uuid.UUID, uuid.UUID, int], ...]:
    """The jobs of the passes not withdrawn, `_pass_over`'s and
    `_replied`'s, on the Items bound as `wanted` or triggered by them: each
    the Item's id, the job's and its timeline place."""
    wanted: BindParameter[Any] = bindparam("wanted", expanding=True)
    statements: list[Select[uuid.UUID, uuid.UUID, int]] = []
    for over in (_pass_over, _replied):
        rows = _Rows.new()
        statements.append(
            over(Item, rows)
            .with_only_columns(Item.id, rows.work.id, rows.item.seq)
            .where(
                or_(Item.id.in_(wanted), rows.work.trigger_item_id.in_(wanted)),
                _not_withdrawn(rows),
            )
        )
    return tuple(statements)


@cache
def _triggered_by() -> Select[uuid.UUID | None, WorkTrigger | None, uuid.UUID, int]:
    """The jobs not withdrawn that follow from the Items bound as `wanted`:
    those they triggered, and an offer's, whose Pilot Note is on one of them
    (DB 630); each the id of the Item it follows from, its trigger, its id
    and its timeline place."""
    job = _Rows.new()
    wanted: BindParameter[Any] = bindparam("wanted", expanding=True)
    return (
        job.select(
            job.work.trigger_code.is_not(None),
            or_(job.work.trigger_item_id.in_(wanted), PilotNote.item_id.in_(wanted)),
            _not_withdrawn(job),
        )
        .outerjoin(PilotNote, PilotNote.id == job.work.trigger_note_id)
        .with_only_columns(
            func.coalesce(job.work.trigger_item_id, PilotNote.item_id),
            job.work.trigger_code,
            job.work.id,
            job.item.seq,
        )
    )


def jobs_on(db: Session, item_ids: Collection[uuid.UUID]) -> JobsOn:
    """Which of Pilot's jobs each of the Items `item_ids` shows (F59.1),
    whatever its state: a pass on every registered document its trigger run
    registered, and the pass after the writer's reply on every document the
    pass before it asked the writer about, as `Reading.pilots` reads them; any
    other job on its trigger item, the worker's run whose turn ended, the
    item of Pilot's that was closed or the wait that fired, and an offer's
    on its Pilot Note's item (DB 630); the setup, which has none, on no
    item. Where several stand on one item, the latest placed
    shows, a Retry over the job it retries; a withdrawn job shows nowhere.
    And for each worker's run among them, the job after its turn, the latest
    of it and its Retries, wherever it shows."""
    wanted = list(item_ids)
    among = set(wanted)
    shown: dict[uuid.UUID, tuple[int, uuid.UUID]] = {}
    after_turn: dict[uuid.UUID, tuple[int, uuid.UUID]] = {}

    def latest(
        found: dict[uuid.UUID, tuple[int, uuid.UUID]],
        item_id: uuid.UUID,
        seq: int,
        job_id: uuid.UUID,
    ) -> None:
        if item_id not in found or found[item_id][0] < seq:
            found[item_id] = (seq, job_id)

    passes: set[uuid.UUID] = set()
    for statement in _passes_on():
        for document_id, job_id, seq in db.execute(statement, {"wanted": wanted}):
            passes.add(job_id)
            if document_id in among:
                latest(shown, document_id, seq, job_id)
    for trigger_id, trigger, job_id, seq in db.execute(
        _triggered_by(), {"wanted": wanted}
    ):
        assert trigger_id is not None
        if trigger is WorkTrigger.WORKER_TURN_ENDED:
            latest(after_turn, trigger_id, seq, job_id)
        if job_id not in passes:
            latest(shown, trigger_id, seq, job_id)
    return JobsOn(
        {item_id: job_id for item_id, (_, job_id) in shown.items()},
        {run_id: job_id for run_id, (_, job_id) in after_turn.items()},
    )


def flying(db: Session, work_ids: Collection[uuid.UUID]) -> set[uuid.UUID]:
    """Which of the Works `work_ids` are in flight (DB 294), as their rows
    stand."""
    rows = _Rows.new()
    return set(
        db.scalars(rows.select(rows.in_flight(), rows.work.id.in_(list(work_ids))))
    )


def holding_work(reading: Reading, document_id: uuid.UUID) -> list[uuid.UUID]:
    """The Works in flight that make the Item `document_id` Pilot's, which
    its Stop and take over stops (F28.9): the jobs of the pass over it, a
    Retry's included, the clarification runs that ask its writer and the
    jobs after their turns; and while every open Block is held, as
    `reading` reads the holds, what of each holding run is in flight, a Work
    of it or a job after one of their turns. In id order. A document
    awaiting its read, or with its every Block held by a run that waits on
    the person, has none."""
    db = reading.db
    found: set[uuid.UUID] = set()
    for states in (_passing, _asking, _after_reply):
        found.update(
            db.scalars(states(Item, _Rows.new()).where(Item.id == document_id))
        )
    if reading.held_ids and db.scalar(
        select(Item.id).where(Item.id == document_id, _all_held(Item, reading.held()))
    ):
        for work_id in {
            hold.work_id for hold in holds(reading, [document_id]).held.values()
        }:
            run = run_of(literal(work_id))
            rows = _Rows.new()
            found.update(
                db.scalars(
                    rows.select(
                        rows.in_flight(),
                        or_(
                            rows.work.id.in_(run),
                            and_(
                                rows.work.trigger_code == WorkTrigger.WORKER_TURN_ENDED,
                                rows.work.trigger_item_id.in_(run),
                            ),
                        ),
                    )
                )
            )
    return sorted(found)


@dataclass(frozen=True)
class TakenBack:
    """A Block a Cancel gives back to the person: one the run of the
    document it is pressed on holds (DB 297)."""

    block_id: int
    document_id: uuid.UUID
    research: bool
    """A research's naming, else a claim's."""


@dataclass(frozen=True)
class Cancel:
    """What a Cancel on an open registered document of a worker's run that
    is the person's reads (F28.9; DB 297): what the run holds, whether
    something of it is in flight, and whether Pilot works on one of its
    documents."""

    run_id: uuid.UUID
    """The work item that registered the document, of the run it ends."""
    takes_back: tuple[TakenBack, ...]
    """The Blocks the run holds, in timeline order."""
    going_on: bool
    """Something of the run in flight, a document of it awaiting its read
    among them."""
    pilots_in_run: bool
    """An open document of the run is Pilot's, or has a Block held: every
    document a Cancel closes is the person's, with no Block held (DB 295,
    297)."""

    @property
    def offered(self) -> bool:
        """The run holds a Block, nothing of it is in flight, and Pilot works
        on none of its documents."""
        return bool(self.takes_back) and not self.going_on and not self.pilots_in_run


@cache
def _runs_named() -> Select[uuid.UUID, uuid.UUID | None, uuid.UUID | None]:
    """Each Item bound as `items` that is an open registered document of a
    worker's run and not among the Items bound as `pilots`, with the Work
    that registered it, once with each Work of its run among the Works bound
    as `named`, or once with none."""
    creator = aliased(AgentSession)
    member = aliased(Work)
    return (
        select(Item.id, Item.created_by_session_id, member.id.label("work_id"))
        .join(Document, Document.id == Item.id)
        .join(creator, creator.id == Item.created_by_session_id)
        .outerjoin(
            member,
            and_(
                member.id.in_(bindparam("named", expanding=True)),
                member.id.in_(run_of(Item.created_by_session_id)),
            ),
        )
        .where(
            Item.id.in_(bindparam("items", expanding=True)),
            Item.done_at.is_(None),
            Document.source_path.is_not(None),
            creator.kind_code == WORK_KIND,
            ~Item.id.in_(bindparam("pilots", expanding=True)),
        )
    )


def cancels(
    reading: Reading, item_ids: Collection[uuid.UUID]
) -> dict[uuid.UUID, Cancel]:
    """What a Cancel reads on each of the Items `item_ids` that is an open
    registered document of a worker's run and the person's (DB 296, 297), by
    its id, whether it is offered or not, as `reading` reads them; every
    other Item is left out."""
    db = reading.db
    runs: dict[uuid.UUID, uuid.UUID] = {}
    works: dict[uuid.UUID, set[uuid.UUID]] = {}
    for row in db.execute(
        _runs_named(),
        {
            "items": list(item_ids),
            "named": list({naming.work_id for naming in reading.namings}),
            "pilots": list(reading.found),
        },
    ):
        runs[row.id] = row.created_by_session_id
        named = works.setdefault(row.id, set())
        if row.work_id is not None:
            named.add(row.work_id)
    if not runs:
        return {}
    of_runs = set().union(*works.values())
    by_block = {
        naming.block_id: naming
        for naming in reading.namings
        if naming.work_id in of_runs
    }
    held = [block_id for block_id, naming in by_block.items() if naming.holding]
    placed = (
        db.execute(
            select(Block.id, Block.document_id)
            .join(Item, Item.id == Block.document_id)
            .where(Block.id.in_(held))
            .order_by(Item.seq, Block.position)
        ).all()
        if held
        else []
    )
    pilots_in = _pilots_in_runs(reading, set(runs.values()))
    return {
        item_id: Cancel(
            run_id,
            tuple(
                TakenBack(block_id, document_id, by_block[block_id].research)
                for block_id, document_id in placed
                if by_block[block_id].work_id in works[item_id]
            ),
            any(
                naming.going_on
                for naming in by_block.values()
                if naming.work_id in works[item_id]
            ),
            run_id in pilots_in,
        )
        for item_id, run_id in runs.items()
    }


@cache
def _runs_with_pilots() -> Select[uuid.UUID]:
    """The Works bound as `runs` whose run has an open registered document
    among the Items bound as `pilots`, or with a Block among those bound as
    `held`."""
    run = aliased(AgentSession)
    held_blocks = (
        select(Block.id)
        .where(
            Block.document_id == Item.id,
            Block.id.in_(bindparam("held", expanding=True)),
        )
        .correlate_except(Block)
    )
    return select(run.id).where(
        run.id.in_(bindparam("runs", expanding=True)),
        _documents_of(run.id, Item)
        .where(
            or_(Item.id.in_(bindparam("pilots", expanding=True)), held_blocks.exists())
        )
        .exists(),
    )


def _pilots_in_runs(reading: Reading, run_ids: Collection[uuid.UUID]) -> set[uuid.UUID]:
    """Which of the runs the Works `run_ids` begin have an open registered
    document that is Pilot's, or with a Block held (DB 295, 296), as
    `reading` reads them: one that a Cancel's close would take from Pilot's
    work, another run's claim or research."""
    return set(
        reading.db.scalars(
            _runs_with_pilots(),
            {
                "runs": list(run_ids),
                "pilots": list(reading.found),
                "held": list(reading.held_ids),
            },
        )
    )


@cache
def _open_documents() -> Select[uuid.UUID, uuid.UUID]:
    """Each Work bound as `works`, once with each open registered document
    of the run it begins, in timeline order."""
    start = aliased(Work)
    registered = aliased(Item)
    document = aliased(Document)
    return (
        select(start.id, registered.id)
        .select_from(start)
        .join(
            registered,
            registered.created_by_session_id.in_(run_of(start.id).correlate(start)),
        )
        .join(document, document.id == registered.id)
        .where(
            start.id.in_(bindparam("works", expanding=True)),
            registered.done_at.is_(None),
            document.source_path.is_not(None),
        )
        .order_by(registered.seq)
    )


def runs_documents(
    db: Session, run_ids: Collection[uuid.UUID]
) -> dict[uuid.UUID, list[uuid.UUID]]:
    """The open registered documents of the run of each work item of
    `run_ids`, by the work item's id, in timeline order: what its Cancel
    closes (DB 298)."""
    found: dict[uuid.UUID, list[uuid.UUID]] = {run_id: [] for run_id in run_ids}
    if not found:
        return found
    for run_id, document_id in db.execute(_open_documents(), {"works": list(found)}):
        found[run_id].append(document_id)
    return found


def run_documents(db: Session, run_id: uuid.UUID) -> list[uuid.UUID]:
    """The open registered documents of the run of the work item `run_id`,
    in timeline order: what its Cancel closes (DB 298)."""
    return runs_documents(db, [run_id])[run_id]


def handed_back_in(
    reading: Reading, run_id: uuid.UUID
) -> list[tuple[uuid.UUID, str, str]]:
    """The Blocks whose standing naming names a Work of the run of the work
    item `run_id` and which that run no longer holds, as `reading` reads
    them, a claim's `done` unwritten or a research's Block unanswered: each
    its document's id and path and its local id, in timeline order."""
    handed = {
        naming.block_id: naming.work_id
        for naming in reading.namings
        if not naming.holding
    }
    if not handed:
        return []
    db = reading.db
    run = set(
        db.scalars(
            select(Work.id).where(
                Work.id.in_(list(set(handed.values()))),
                Work.id.in_(run_of(literal(run_id))),
            )
        )
    )
    blocks = [block_id for block_id, work_id in handed.items() if work_id in run]
    if not blocks:
        return []
    return [
        (document_id, path, local_id)
        for document_id, path, local_id in db.execute(
            select(Document.id, Document.path, Block.local_id)
            .join(Block, Block.document_id == Document.id)
            .join(Item, Item.id == Document.id)
            .where(Block.id.in_(blocks))
            .order_by(Item.seq, Block.position)
        )
    ]
