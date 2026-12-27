"""The record's first layer: an item's close, under its project's row and
its document's, and what the close starts: a registered document's
write-back and its run's continuation (F65.1; decision 44), or the job after
an item of Pilot's own (F59); the Done Causes; and the refusals and the
readings every write of the record shares (`RecordService`)."""

import uuid
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Protocol

import pilot_dsl as dsl
from sqlalchemy import ColumnElement, and_, exists, select
from sqlalchemy.orm import Session

from app.engine.bus import EngineBus, ProjectChanged, WriteBackOwed
from app.engine.documents import OPENING, DocumentService, awaits_read
from app.engine.references import References
from app.engine.views import ViewService
from app.exceptions import InvalidOperationException, RecordNotFoundException
from app.models import (
    Document,
    Item,
    PilotNote,
    PlanTask,
    Project,
    SessionKind,
    User,
    Work,
)
from app.models import Session as AgentSession
from app.models.reference import AnswerChannel, Surface, UserKind

NOTICE = "notice"

WORKERS_RUN = "work"
"""The Session Kind of a worker's run, as its Work carries it."""

ANSWERED = "answered"
MARKED = "marked"
SETTLED = "settled"
TURN_ENDED = "turn_ended"
FINISHED = "finished"
CANCELLED = "cancelled"
WITHDRAWN = "withdrawn"

ENDS_RUN = (FINISHED, CANCELLED)
"""The Done Causes of a registered document's close that ends its run: no
continuation follows it and it owes no write-back (D049; DB 299)."""

WRITTEN_BACK = (
    "Your documents were answered and written back in place: {paths}."
    " Read the answers and continue."
)
"""The continuation's message naming the run's documents written back, verbatim
(the rulings)."""

UNREAD = "Could not be read: {paths}."
"""Its line naming the run's documents whose turn-end read failed (ruling D1)."""

ARCHIVED = "its project is archived"
"""Why an archived project's item takes no close and no Undo (D012), as the
start of its work is refused."""


class Continuations(Protocol):
    """Places a work item's continuation through the gate: the session start."""

    def continue_run(
        self,
        db: Session,
        project: Project,
        run_id: uuid.UUID,
        released: Item,
        message: str,
    ) -> AgentSession:
        """The conversation of the work item `run_id` continued as a new work
        item, its trigger the Item `released`, its first Turn `message`, in
        the caller's transaction, which holds the project's row."""
        ...


class Jobs(Protocol):
    """Places the job after a person's close of an item of Pilot's own, and
    withdraws it on the item's Undo before its brief, and the job a member's
    press of a Pilot Note's offer places: the job service."""

    def item_done(self, project: Project, item: Item) -> Work:
        """The job after the close of `item`, placed in the caller's
        transaction, which holds the project's row exclusively."""
        ...

    def offer_taken(self, project: Project, note: PilotNote) -> Work:
        """The job the taking of `note`'s offer places, in the caller's
        transaction, which holds the project's row exclusively."""
        ...

    def unbriefed(self, item: Item) -> AgentSession | None:
        """The job a close of `item` placed that is held before its brief,
        its Session locked until the transaction ends; None when there is
        none."""
        ...

    def withdraw(self, job: AgentSession, at: datetime) -> None:
        """The job `job`, locked and held before its brief, withdrawn at
        `at`: it never starts."""
        ...


class CloseLayer:
    """Closes an item, and starts what its close owes."""

    def __init__(
        self,
        db: Session,
        engine_bus: EngineBus,
        document_service: DocumentService,
        view_service: ViewService,
        continuations: Callable[[], Continuations],
        jobs: Callable[[], Jobs],
        references: References,
    ) -> None:
        self.db = db
        self.engine_bus = engine_bus
        self.document_service = document_service
        self.view_service = view_service
        self.continuations = continuations
        self.jobs = jobs
        self.references = references

    def in_the_plan(self, project: Project, task_id: str) -> bool:
        """Whether the project's plan has the task `task_id`, not removed."""
        return bool(
            self.db.scalar(
                select(
                    exists().where(
                        PlanTask.project_id == project.id,
                        PlanTask.task_id == task_id,
                        PlanTask.removed_at.is_(None),
                    )
                )
            )
        )

    def _locked(self, document: Document) -> tuple[Project, Item | None]:
        self.document_service.lock(document)
        return self.document_service.owner(document)

    def _closing(self, document: Document) -> tuple[Project, Item | None]:
        """`_locked`, for a write that may close the document, the project's
        row locked first, before the document's, so that the close serialises
        with Archive and reads the project as it stands (D012). An item's
        close may place work: a registered document's continue its run
        (`_release`), an item of Pilot's own's the job after it (`_mark`). Its
        project's row is locked exclusively from the start, as the start that
        places the work locks it (the start's lock order; review 3), so that
        two closes never both upgrade a shared hold. So the close serialises
        with Finish, with an Undo, and with every other item's close. A
        project document's, the draft's, holds the row shared, as an Undo
        does."""
        project, _ = self.document_service.owner(document)
        self.db.execute(
            select(Project.id)
            .where(Project.id == project.id)
            .with_for_update(read=document.project_id is not None)
        )
        return self._locked(document)

    def _done_by_its_answer(
        self,
        project: Project,
        item: Item | None,
        document: Document,
        blocks: tuple[dsl.Block, ...],
        user: User,
        at: datetime,
        *,
        via: AnswerChannel,
        session_id: uuid.UUID | None,
    ) -> None:
        """A one-ask item, done when its one block is answered (F32.3)."""
        if item is not None and len(blocks) == 1:
            self._mark(
                project,
                item,
                document,
                ANSWERED,
                user,
                at,
                via=via,
                session_id=session_id,
            )

    def _mark(
        self,
        project: Project,
        item: Item,
        document: Document,
        cause: str,
        user: User,
        at: datetime,
        *,
        via: AnswerChannel = AnswerChannel.APP,
        session_id: uuid.UUID | None = None,
    ) -> None:
        """The item done at `at` by `user`, its Done Cause `cause`, given
        through `via`: a registered document's close owes its write-back
        (`owes_write_back`) and may continue its run (`_release`); a person's
        close of an item of
        Pilot's own, but a notice's Read, places the job after it, or, the
        chat's, is consumed by the brain's Session `session_id`, whose own
        turn carries it out (D225)."""
        item.done_at = at
        item.done_cause_code = cause
        item.done_by_user_id = user.id
        self.view_service.timeline_moved(project)
        if owes_write_back(item, document):
            # A registered document is its Session's.
            assert item.created_by_session_id is not None
            self.engine_bus.emit(WriteBackOwed(item.created_by_session_id))
        # `close_starts_work` reads these two branches for the page (F59.3).
        if document.source_path is not None:
            self._release(project, item)
        elif (
            user.kind_code is UserKind.PERSON
            and item.kind_code != NOTICE
            and self.pilots_own(item)
        ):
            if via is AnswerChannel.CHAT:
                # A record through the chat names the brain's Session
                # (`PilotStoreService`).
                assert session_id is not None
                _consume(item, session_id, at)
            else:
                self.jobs().item_done(project, item)

    def pilots_own(self, item: Item) -> bool:
        """Whether a session of Pilot's own, one handed `pilot-store`, added
        the item: a person's close of it, but a notice's Read, starts the job
        after it (DB Work Trigger `item_done`); Pilot's own close, made by a
        session acting on the item already, starts none, nor does one the chat
        records on a person's behalf, whose own turn carries it out and which
        that turn's Session consumes (D225)."""
        return (
            self.db.scalar(
                select(SessionKind.surface)
                .join(AgentSession, AgentSession.kind_code == SessionKind.code)
                .where(AgentSession.id == item.created_by_session_id)
            )
            == Surface.STORE
        )

    def _release(self, project: Project, item: Item) -> None:
        """The close of the registered document `item`, under the project's
        row (`_closing`): once its run has ended, its work item done at its
        turn's end, and none of the documents it registered is open, nor any
        closed by Finish or a Cancel, which continue nothing (review 4; DB
        299), the run's conversation continues as a new work item, released
        by `item` (`Continuations`), and every document of the run is
        consumed by it: no Undo from now (review 1). A conversation whose
        latest work item was closed for good continues no more (DB 348)."""
        run_id = item.created_by_session_id
        # A registered document is its Session's.
        assert run_id is not None
        run = self.db.get(Item, run_id, populate_existing=True)
        if run is None or run.done_cause_code != TURN_ENDED:
            return
        if closed_for_good(self.db, run_id):
            return
        registered = self.db.execute(
            select(Item, Document)
            .join(Document, Document.id == Item.id)
            .where(
                Item.created_by_session_id == run_id,
                Document.source_path.is_not(None),
            )
            .order_by(Item.seq)
            .execution_options(populate_existing=True)
        ).all()
        if any(
            each.done_at is None or each.done_cause_code in ENDS_RUN
            for each, _ in registered
        ):
            return
        written: list[str] = []
        unread: list[str] = []
        for _, document in registered:
            # The query takes registered documents alone.
            assert document.source_path is not None
            # A closed registered document was read: one with no text failed
            # its read (review 7).
            if document.published_text is not None:
                written.append(document.source_path)
            else:
                unread.append(document.source_path)
        continuation = self.continuations().continue_run(
            self.db, project, run_id, item, resume_message(written, unread)
        )
        at = datetime.now(UTC)
        for each, _ in registered:
            each.consumed_at = at
            each.consumed_session_id = continuation.id
        self.db.flush()
        self.engine_bus.emit(ProjectChanged(project.id))


def closed_for_good(db: Session, run_id: uuid.UUID) -> bool:
    """Whether a close for good ended the conversation of the work item
    `run_id` (DB 348): the latest worker's run on it, the one whose Item
    has the highest `seq`, is done `cancelled`."""
    conversation = (
        select(AgentSession.conversation_id)
        .where(AgentSession.id == run_id)
        .scalar_subquery()
    )
    latest = db.scalar(
        select(Item.done_cause_code)
        .join(AgentSession, AgentSession.id == Item.id)
        .join(Work, Work.id == Item.id)
        .where(
            Work.session_kind_code == WORKERS_RUN,
            AgentSession.conversation_id == conversation,
        )
        .order_by(Item.seq.desc())
        .limit(1)
    )
    return latest == CANCELLED


def close_starts_work(
    db: Session, project: Project, items: Sequence[tuple[Item, Document | None]]
) -> set[uuid.UUID]:
    """The ids of the open items among `items`, `project`'s, whose close by a
    person on the page starts Pilot's work as the rows stand now (F59.3), as
    `_mark` starts it: a registered document's continues its run
    (`_release`); an item's a session of Pilot's own added, but a notice's,
    places the job after it (`pilots_own`). None while the project is
    archived, whose items take no close (D012). A statement is sent only
    where it can find something."""
    if project.archived:
        return set()
    closable = [
        (item, document)
        for item, document in items
        if document is not None and item.done_at is None
    ]
    added = {
        item.id: item.created_by_session_id
        for item, document in closable
        if document.source_path is None
        and item.kind_code != NOTICE
        and item.created_by_session_id is not None
    }
    pilots = (
        set(
            db.scalars(
                select(AgentSession.id)
                .join(SessionKind, SessionKind.code == AgentSession.kind_code)
                .where(
                    AgentSession.id.in_(set(added.values())),
                    SessionKind.surface == Surface.STORE,
                )
            )
        )
        if added
        else set()
    )
    return {
        item_id for item_id, session_id in added.items() if session_id in pilots
    } | _continuing(
        db,
        [item for item, document in closable if document.source_path is not None],
    )


def _continuing(db: Session, registered: list[Item]) -> set[uuid.UUID]:
    """The ids of the open registered documents `registered` whose close
    continues their run, as `_release` has it: its work item done at its
    turn's end, its conversation not closed for good, and every other
    document it registered closed, by neither Finish nor a Cancel."""
    run_of: dict[uuid.UUID, uuid.UUID] = {}
    for item in registered:
        # A registered document is its Session's.
        assert item.created_by_session_id is not None
        run_of[item.id] = item.created_by_session_id
    if not run_of:
        return set()
    ended = {
        run_id
        for run_id in db.scalars(
            select(Item.id).where(
                Item.id.in_(set(run_of.values())), Item.done_cause_code == TURN_ENDED
            )
        )
        if not closed_for_good(db, run_id)
    }
    if not ended:
        return set()
    holding: dict[uuid.UUID, set[uuid.UUID]] = {run_id: set() for run_id in ended}
    for item_id, run_id, done_at, cause in db.execute(
        select(Item.id, Item.created_by_session_id, Item.done_at, Item.done_cause_code)
        .join(Document, Document.id == Item.id)
        .where(
            Item.created_by_session_id.in_(ended),
            Document.source_path.is_not(None),
        )
    ):
        # The query takes the documents of the runs in `ended` alone.
        assert run_id is not None
        if done_at is None or cause in ENDS_RUN:
            holding[run_id].add(item_id)
    return {
        item_id
        for item_id, run_id in run_of.items()
        if run_id in ended and holding[run_id] <= {item_id}
    }


def _consume(item: Item, session_id: uuid.UUID, at: datetime) -> None:
    """The done `item` consumed at `at` by the Session `session_id`, which
    took it: it offers no Undo from now (DB 164)."""
    item.consumed_at = at
    item.consumed_session_id = session_id


def resume_message(written: list[str], unread: list[str]) -> str:
    """The continuation's first message (the rulings): the paths of the run's
    documents written back, then those whose turn-end read failed, each line
    only when it names one."""
    lines = []
    if written:
        lines.append(WRITTEN_BACK.format(paths=", ".join(written)))
    if unread:
        lines.append(UNREAD.format(paths=", ".join(unread)))
    return "\n".join(lines)


def owes_write_back(item: Item, document: Document) -> bool:
    """Whether the document is a registered one whose text, the answers in it,
    is owed to the file it was registered from (F65.1): closed by a person or
    by Pilot, Finish's close and a Cancel owing none (review 4; DB 299); with
    a text, which one whose read failed has not (ruling D1); and neither
    written back nor refused since that close."""
    return (
        document.source_path is not None
        and document.published_text is not None
        and item.done_at is not None
        and item.done_cause_code not in ENDS_RUN
        and document.written_back_at is None
        and document.write_back_refused_at is None
    )


def write_back_owed() -> ColumnElement[bool]:
    """`owes_write_back` as a query's condition on a Document joined to its
    Item."""
    return and_(
        Document.source_path.is_not(None),
        Document.published_text.is_not(None),
        Item.done_at.is_not(None),
        Item.done_cause_code.not_in(ENDS_RUN),
        Document.written_back_at.is_(None),
        Document.write_back_refused_at.is_(None),
    )


def _a_person(user: User, operation: str, cause: str) -> None:
    if user.kind_code is UserKind.AGENT:
        raise InvalidOperationException(operation, cause)


def _not_archived(project: Project, operation: str) -> None:
    """An archived project takes Bring back alone (D012): no close, as no Undo,
    so the round trip's last close is not the only one it refuses."""
    if project.archived:
        raise InvalidOperationException(operation, ARCHIVED)


def _not_awaiting_read(item: Item | None, document: Document, operation: str) -> None:
    """A registered document takes no close before its read at the end of the
    turn that registered it (review 7)."""
    if item is not None and awaits_read(item, document):
        raise InvalidOperationException(
            operation,
            "its file has not been read yet: it is read at the end of the turn"
            " that registered it",
        )


def _not_done(item: Item | None, operation: str) -> None:
    """Done fixes an item's answers (F15, F24.3)."""
    if item is not None and item.done_at is not None:
        raise InvalidOperationException(operation, "the item is done")


def _blocks(item: Item | None, document: Document) -> tuple[dsl.Block, ...]:
    """The published text's blocks; none in the opening, whose text the
    record never reads (DB decision 2), nor in a registered document whose
    read failed, which has no text (ruling D1)."""
    if (item is not None and item.kind_code == OPENING) or (
        document.published_text is None
    ):
        return ()
    return dsl.parse(document.published_text).blocks


def _block(
    document: Document, blocks: tuple[dsl.Block, ...], local_id: str
) -> dsl.Block:
    block = next((block for block in blocks if block.local_id == local_id), None)
    if block is None:
        raise RecordNotFoundException("Block", f"{document.id}/{local_id}")
    return block


@contextmanager
def _refusal_as_invalid() -> Iterator[None]:
    """A refusal of the DSL's writer as the engine's own
    `InvalidOperationException`, with its message."""
    try:
        yield
    except dsl.WriteRefused as refused:
        raise InvalidOperationException(refused.operation, refused.cause) from refused


def _published(document: Document) -> str:
    # Every document but a registered one is born published, and a registered
    # one with no text has no blocks and is a review, which Done does not take.
    assert document.published_text is not None
    return document.published_text


def _value(text: str | None) -> str | None:
    """A value as the file reads it back: trimmed, an empty one absent."""
    if text is None:
        return None
    return text.strip() or None


def _now() -> datetime:
    """Now, to the second: the text holds its times to the second, and an
    item done by its answer is done at the answer's time (DB 163)."""
    return datetime.now(UTC).replace(microsecond=0)
