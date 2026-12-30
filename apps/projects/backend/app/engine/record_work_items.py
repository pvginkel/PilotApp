"""The record's writes on a work item: its place and its done at its turn's
end (DB Work, decision 44); the claimed actions and the Blocks it is named
for (DB decision 64, widened by D224; DB 292); a stopped work item's close
for good (DB decision 78), and whether one takes it; and the debrief's notice
its done places, with Pilot's lines on the debrief (DB decision 82)
(`RecordService`)."""

import uuid
from collections.abc import Callable, Collection, Sequence
from datetime import datetime
from functools import cache

import pilot_dsl as dsl
from sqlalchemy import ColumnElement, Select, bindparam, select
from sqlalchemy.orm import Session, aliased

from app.engine.bus import TreeHashMoved
from app.engine.debriefs import awaiting_notice
from app.engine.paths import brief_path, sha256_hex, tree_path
from app.engine.record_close import (
    CANCELLED,
    TURN_ENDED,
    WORKERS_RUN,
    CloseLayer,
    _block,
    _blocks,
    _not_archived,
    _not_awaiting_read,
    _now,
)
from app.exceptions import InvalidOperationException, RecordNotFoundException
from app.models import (
    Block,
    ClaimAssignment,
    Document,
    Item,
    Project,
    ResearchAssignment,
    User,
    Work,
)
from app.models import Session as AgentSession
from app.models.reference import ProjectState, SessionState, UserKind, WorkTrigger

WORK = "work"

DEBRIEF_NOTICE = "debrief_notice"
"""A Debrief Notice's kind, and its form (DB decision 82)."""

DEBRIEF_TITLE = "Debrief · {subject}"
"""A Debrief Notice's title, by its completing Work's subject, else by that
Work's title (DB 611)."""

CLOSED_FOR_GOOD = "it is closed for good"
"""Why a work item closed for good takes no Resume and no second close (DB
347)."""

GONE_ON = "its conversation has gone on"
"""Why a work item done at its turn's end that is not the latest of its
conversation takes no close for good (DB 345)."""

NONE_OPEN = "no document of its conversation is open"
"""Why a work item done at its turn's end with no document of its
conversation open takes no close for good (DB 345)."""


class WorkItemsLayer(CloseLayer):
    """Places a work item, names it for Blocks, and closes it."""

    def close_work(
        self,
        project: Project,
        work_id: uuid.UUID,
        user: User,
        operation: str,
        *,
        note: str | None = None,
    ) -> None:
        """A work item's close for good (DB 345 to 350), in the caller's
        transaction, which holds the project's row exclusively and the work
        item's Session, `stopped` or `failed` while its item is open, or
        whatever its state where the item waits on its documents
        (`close_refusal`): the item done at once by `user`, its done state
        written anew where its turn's end wrote one (DB 651), its Done Cause
        `cancelled`, which offers no undo, and `note`, Pilot's reason, its
        Work's `done_note`, none for a person's Close. An open one has the
        debrief's notice, which the close places, no pass following it
        (`_place_debrief_notice`); one whose turn had ended has its notice
        from the end of the pass after that turn, and the close places none.
        No document is closed, no job is placed and nothing continues its
        conversation (`_release`).

        Raises:
            InvalidOperationException: the project is archived, or the item
                is done and does not wait on its documents.
        """
        _not_archived(project, operation)
        item = self.db.get_one(
            Item, work_id, with_for_update=True, populate_existing=True
        )
        refusal = close_refusal(self.db, item)
        if refusal is not None:
            raise InvalidOperationException(operation, refusal)
        open_ = item.done_at is None
        item.done_at = _now()
        item.done_cause_code = CANCELLED
        item.done_by_user_id = user.id
        self.db.get_one(Work, work_id).done_note = note
        if open_:
            self._place_debrief_notice(project, item)
        self.view_service.timeline_moved(project)

    def place_work(
        self,
        project: Project,
        session: AgentSession,
        title: str,
        plan_task_id: str | None = None,
        *,
        repo: str | None = None,
        trigger: WorkTrigger | None = None,
        trigger_item_id: uuid.UUID | None = None,
        trigger_note_id: int | None = None,
        brief: str | None = None,
    ) -> Work:
        """A work item of `session`, one identity with it (DB Work, decision
        3): its Item of kind `work` at the project's next place on the
        timeline, on the plan's task `plan_task_id` when given, created by its
        own Session, and its Work under the switch's setting as it stands
        (F54.7), placed by the repository `repo` its environment is made from
        (F61.1), none for a job; a job has the Work Trigger `trigger` that
        started it, a worker's run none (DB 167); a job's Item
        `trigger_item_id` is the one whose event triggered it (decision 5), a
        run's that continues a conversation after Done the one whose close
        released it (decision 44); an offer's job names the Pilot Note
        `trigger_note_id` whose offer was taken, and no Item (DB 630). A
        worker's run `add_item` added keeps `brief`, the brain's text, whose
        file in the project's folder the bus is told of with the timeline
        (DB 652).

        Raises:
            RecordNotFoundException: the project's plan has no task
                `plan_task_id`.
        """
        if plan_task_id is not None and not self.in_the_plan(project, plan_task_id):
            raise RecordNotFoundException("Plan task", f"{project.id}/{plan_task_id}")
        item = Item(
            id=session.id,
            project_id=project.id,
            seq=self.document_service.next_seq(project),
            kind_code=WORK,
            title=title,
            plan_task_id=plan_task_id,
            created_by_session_id=session.id,
        )
        self.db.add(item)
        self.db.flush()
        work = Work(
            id=session.id,
            project_id=project.id,
            session_kind_code=session.kind_code,
            repo=repo,
            trigger_code=trigger,
            trigger_item_id=trigger_item_id,
            trigger_note_id=trigger_note_id,
            autopilot=project.autopilot,
            brief=brief,
        )
        self.db.add(work)
        self.db.flush()
        if brief is not None:
            self.engine_bus.emit(
                TreeHashMoved(tree_path(project, brief_path(item)), sha256_hex(brief))
            )
        self.view_service.timeline_moved(project)
        return work

    def claimable(
        self, project: Project, block_ids: Sequence[str], operation: str
    ) -> list[Block]:
        """The Blocks `block_ids`, each `<item id>/<local id>`, that a work
        item added to `project` may be named for as the claimed actions it
        does (DB 261, widened by D224): open actions, a claim not yet done among
        them, of open registered documents of the project or of its open
        items of Pilot's own (`pilots_own`), each document's row held until
        the transaction ends, in the caller's, which holds the project's row.

        Raises:
            RecordNotFoundException: an item is not of the project, or its
                document has no such block.
            InvalidOperationException: a block is named twice; an item is
                neither a registered document nor an item of Pilot's own, is
                done, or has not been read yet; a block is no action, or is
                answered.
        """

        def refusal(block: dsl.Block, path: str) -> str | None:
            if block.kind is not dsl.BlockKind.ACTION:
                return (
                    f"block {block.local_id} of {path} is a {block.kind}, not an action"
                )
            if block.answered:
                return f"action {block.local_id} of {path} is answered"
            return None

        return self._nameable(
            project,
            block_ids,
            operation,
            "action",
            refusal,
            pilots_own=True,
            unnamed=(
                "is neither a registered document nor an item of Pilot's own:"
                " Pilot claims an action of a worker's document or of its own item"
            ),
        )

    def researchable(
        self, project: Project, block_ids: Sequence[str], operation: str
    ) -> list[Block]:
        """The Blocks `block_ids`, each `<item id>/<local id>`, that a work
        item added to `project` may be named for as the Blocks it checks a
        fact for (DB 293): Blocks with neither an answer, a claim included,
        nor a `done`, of open registered documents of the project, each
        document's row held until the transaction ends, in the caller's,
        which holds the project's row.

        Raises:
            RecordNotFoundException: an item is not of the project, or its
                document has no such block.
            InvalidOperationException: a block is named twice; an item is no
                registered document, is done, or has not been read yet; a
                block is answered or done.
        """

        def refusal(block: dsl.Block, path: str) -> str | None:
            if block.done is not None:
                return f"block {block.local_id} of {path} is done"
            if block.answer is not None:
                return f"block {block.local_id} of {path} is answered"
            return None

        return self._nameable(
            project,
            block_ids,
            operation,
            "block",
            refusal,
            pilots_own=False,
            unnamed=(
                "is no registered document: Pilot researches a block of a worker's"
                " document"
            ),
        )

    def _nameable(
        self,
        project: Project,
        block_ids: Sequence[str],
        operation: str,
        noun: str,
        refusal: Callable[[dsl.Block, str], str | None],
        *,
        pilots_own: bool,
        unnamed: str,
    ) -> list[Block]:
        """The Blocks `block_ids` of open registered documents of `project`,
        and with `pilots_own` of its open items of Pilot's own, for none of
        which `refusal`, given the block and its document's tree path, gives
        a reason, each document's row held until the transaction ends. A
        refusal of any other item says `unnamed` of it, and one of a block
        named twice names it `noun`."""
        named: list[tuple[Item, Document, str]] = []
        for block_id in block_ids:
            item_id, _, local_id = block_id.partition("/")
            item = self.db.get(Item, uuid.UUID(item_id))
            if item is None or item.project_id != project.id:
                raise RecordNotFoundException("Item", item_id)
            document = self.db.get(Document, item.id)
            if document is None or not (
                document.source_path is not None
                or (pilots_own and self.pilots_own(item))
            ):
                raise InvalidOperationException(operation, f"item {item.id} {unnamed}")
            named.append((item, document, local_id))
        documents = {document.id: document for _, document, _ in named}
        for document_id in sorted(documents):
            self.document_service.lock(documents[document_id])
        blocks: list[Block] = []
        for item, document, local_id in named:
            path = tree_path(project, document.path)
            _not_awaiting_read(item, document, operation)
            if item.done_at is not None:
                raise InvalidOperationException(operation, f"{path} is done")
            refused = refusal(_block(document, _blocks(item, document), local_id), path)
            if refused is not None:
                raise InvalidOperationException(operation, refused)
            row = self.db.scalars(
                select(Block).where(
                    Block.document_id == document.id, Block.local_id == local_id
                )
            ).one()
            if row in blocks:
                raise InvalidOperationException(
                    operation, f"it names {noun} {local_id} of {path} twice"
                )
            blocks.append(row)
        return blocks

    def give(self, project: Project, work: Work, blocks: Sequence[Block]) -> None:
        """The work item `work` named for the claimed actions `blocks`, which
        `claimable` gave, one Claim Assignment each, never changed: of a
        Block's namings the latest stands, the earlier kept (DB 260)."""
        self.db.add_all(
            ClaimAssignment(work_id=work.id, block_id=block.id) for block in blocks
        )
        self.db.flush()
        if blocks:
            self.view_service.timeline_moved(project)

    def research(self, project: Project, work: Work, blocks: Sequence[Block]) -> None:
        """The work item `work`, which `add_item` adds, named for the Blocks
        `blocks` whose facts it checks, which `researchable` gave, one
        Research Assignment each, named at its Item's `created_at` and never
        changed: of a Block's namings the latest stands, the earlier kept (DB
        292)."""
        if blocks:
            named_at = self.db.get_one(Item, work.id).created_at
            self._research(project, work, blocks, named_at)

    def research_going(
        self,
        project: Project,
        work: Work,
        blocks: Sequence[Block],
        at: datetime,
        operation: str,
    ) -> None:
        """The work item `work`, already going, named at `at` for the Blocks
        `blocks`, which `researchable` gave, one Research Assignment each,
        never changed, standing over every earlier naming of them (F65.5; DB
        292). That `work` is a worker's run in flight (DB 293, 294) is the
        caller's check.

        Raises:
            InvalidOperationException: `work` names one of the Blocks
                already.
        """
        named = set(
            self.db.scalars(
                select(ResearchAssignment.block_id).where(
                    ResearchAssignment.work_id == work.id,
                    ResearchAssignment.block_id.in_([block.id for block in blocks]),
                )
            )
        )
        for block in blocks:
            if block.id in named:
                document = self.db.get_one(Document, block.document_id)
                raise InvalidOperationException(
                    operation,
                    f"it names block {block.local_id} of"
                    f" {tree_path(project, document.path)} already",
                )
        self._research(project, work, blocks, at)

    def _research(
        self,
        project: Project,
        work: Work,
        blocks: Sequence[Block],
        named_at: datetime,
    ) -> None:
        self.db.add_all(
            ResearchAssignment(work_id=work.id, block_id=block.id, named_at=named_at)
            for block in blocks
        )
        self.db.flush()
        self.view_service.timeline_moved(project)

    def work_done(self, work_id: uuid.UUID, at: datetime) -> None:
        """The work item done at `at`, its turn's end, by no one, its Done
        Cause `turn_ended`, which is final (decision 44). An item Finish
        closed first stays as Finish closed it. A worker's run's debrief's
        notice is placed at the end of the job after its turn
        (`debrief_notice_after_pass`), never here."""
        item = self.db.get_one(
            Item, work_id, with_for_update=True, populate_existing=True
        )
        if item.done_at is not None:
            return
        item.done_at = at
        item.done_cause_code = TURN_ENDED
        self.view_service.timeline_moved(self.db.get_one(Project, item.project_id))

    def debrief_notice_after_pass(self, project: Project, job: Work) -> None:
        """The end of the job `job` of `project`, at its last turn's end, its
        failure, or a stop nothing of the server's retries, in the caller's
        transaction, which holds the project's row exclusively: where it is
        the job after a worker's turn, the pass, the debrief's notice of the
        run whose turn it followed, placed now, so that the lines the pass
        wrote are in it when it is first seen (DB 609;
        `place_debrief_notice`). A job of any other trigger places none."""
        if job.trigger_code is not WorkTrigger.WORKER_TURN_ENDED:
            return
        # The job after a worker's turn names the run.
        assert job.trigger_item_id is not None
        self.place_debrief_notice(project, self.db.get_one(Item, job.trigger_item_id))

    def place_debrief_notice(self, project: Project, work_item: Item) -> None:
        """The debrief's notice of the done work item `work_item`, placed
        where it is owed (`_place_debrief_notice`), the project's timeline
        told. Under the project's row held exclusively."""
        if self._place_debrief_notice(project, work_item):
            self.view_service.timeline_moved(project)

    def _place_debrief_notice(self, project: Project, work_item: Item) -> bool:
        """For the done work item `work_item`, under its project's row held
        exclusively: where its Work's debrief completes, its Debrief Notice
        placed next on the timeline, by Pilot and no session, on the work
        item's task, titled by the debrief's subject, else by the work item's
        title, never urgent and for no one (DB 609, 611). It carries that
        debrief and, where it names a subject, the debrief of every done Work
        of the project with the same subject that does not complete and that
        no notice carries yet, each Work naming it (DB 610). None in a
        project finished or archived, whose Finish left nothing open (DB
        613), for a debrief that does not complete, for one given before its
        completion was taken, which has none (DB 609), and for a Work a
        notice carries already: once per Work (DB 607).

        Returns:
            Whether it placed one.
        """
        if project.archived or project.state_code is ProjectState.FINISHED:
            return False
        work = self.db.get_one(Work, work_item.id)
        if not work.debrief_completes or work.debrief_notice_id is not None:
            return False
        carried = [work]
        if work.debrief_subject is not None:
            carried.extend(
                self.db.scalars(
                    select(Work)
                    .join(Item, Item.id == Work.id)
                    .where(awaiting_notice(work))
                )
            )
        # A work item has the title it was placed with.
        assert work_item.title is not None
        pilot = self.db.scalars(
            select(User).where(User.kind_code == UserKind.AGENT)
        ).one()
        notice = Item(
            project_id=project.id,
            seq=self.document_service.next_seq(project),
            kind_code=DEBRIEF_NOTICE,
            title=DEBRIEF_TITLE.format(
                subject=(
                    work_item.title
                    if work.debrief_subject is None
                    else work.debrief_subject
                )
            ),
            plan_task_id=work_item.plan_task_id,
            created_by_user_id=pilot.id,
        )
        self.db.add(notice)
        self.db.flush()
        for each in carried:
            each.debrief_notice_id = notice.id
            each.debrief_notice_kind_code = DEBRIEF_NOTICE
        self.db.flush()
        return True

    def write_notable(self, work_id: uuid.UUID, text: str) -> bool:
        """Pilot's lines `text` on the debrief of the Work `work_id`, a write
        after the first replacing them (DB 636). Its project's row is held
        exclusively before the Work is read, the row the placement of its
        notice takes for the notice's `seq` (`_place_debrief_notice`), so a
        write that waited on a placement reads the Work as the placement left
        it. Where a Debrief Notice carries the Work, its row in
        `timeline.json` and its box move with the lines (DB 611, 612).

        Returns:
            Whether lines stood there, which `text` replaced.

        Raises:
            RecordNotFoundException: no Work has the id.
            InvalidOperationException: the Work has no debrief, nothing
                changed.
        """
        project_id = self.db.scalar(select(Work.project_id).where(Work.id == work_id))
        if project_id is None:
            raise RecordNotFoundException("Work item", str(work_id))
        project = self.db.scalars(
            select(Project)
            .where(Project.id == project_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        ).one()
        work = self.db.get_one(Work, work_id, populate_existing=True)
        if work.debrief is None:
            raise InvalidOperationException(
                f"write Pilot's lines on the debrief of work item {work_id}",
                "it gave no debrief",
            )
        replaced = work.debrief_notable is not None
        work.debrief_notable = text
        self.db.flush()
        if work.debrief_notice_id is not None:
            self.view_service.timeline_moved(project)
        return replaced


def _latest_of_conversation() -> ColumnElement[bool]:
    """On a query of a worker's run's Item joined to its Session: no worker's
    run of its conversation has a higher `seq` (DB 183, 348)."""
    later = aliased(Item)
    later_session = aliased(AgentSession)
    later_work = aliased(Work)
    return ~(
        select(later.id)
        .join(later_session, later_session.id == later.id)
        .join(later_work, later_work.id == later.id)
        .where(
            later_work.session_kind_code == WORKERS_RUN,
            later_session.conversation_id == AgentSession.conversation_id,
            later.seq > Item.seq,
        )
        .correlate(Item, AgentSession)
        .exists()
    )


def _documents_open() -> ColumnElement[bool]:
    """On a query of a worker's run's Session: a registered document that a
    Work of its conversation registered is open (DB 345)."""
    document = aliased(Item)
    author = aliased(AgentSession)
    return (
        select(document.id)
        .join(Document, Document.id == document.id)
        .join(author, author.id == document.created_by_session_id)
        .where(
            author.conversation_id == AgentSession.conversation_id,
            Document.source_path.is_not(None),
            document.done_at.is_(None),
        )
        .correlate(AgentSession)
        .exists()
    )


def waiting_on_documents(db: Session, run_ids: Collection[uuid.UUID]) -> set[uuid.UUID]:
    """The ids of the work items among `run_ids` that wait on their
    documents, which a person's Close and Pilot's close take (DB 345, 651):
    a worker's run of a project not archived, done at its turn's end, the
    latest Work of its conversation, while a registered document that a
    Work of that conversation registered is open. `close_refusal` says why
    another done one takes no close."""
    if not run_ids:
        return set()
    return set(db.scalars(_waiting(), {"ids": list(run_ids)}))


@cache
def _waiting() -> Select[uuid.UUID]:
    """`waiting_on_documents`'s statement, built once, of the work items
    bound as `ids`."""
    return (
        select(Item.id)
        .join(AgentSession, AgentSession.id == Item.id)
        .join(Work, Work.id == Item.id)
        .join(Project, Project.id == Item.project_id)
        .where(
            Item.id.in_(bindparam("ids", expanding=True)),
            Work.session_kind_code == WORKERS_RUN,
            Project.archived.is_(False),
            Item.done_cause_code == TURN_ENDED,
            _latest_of_conversation(),
            _documents_open(),
        )
    )


def latest_of_its_conversation(db: Session, run_id: uuid.UUID) -> bool:
    """Whether the worker's run `run_id` is the last on its conversation, as
    `waiting_on_documents` has it; one with no conversation yet is, and a job is
    no worker's run."""
    return bool(
        db.scalar(
            select(Item.id)
            .join(AgentSession, AgentSession.id == Item.id)
            .where(
                Item.id == run_id,
                AgentSession.kind_code == WORKERS_RUN,
                _latest_of_conversation(),
            )
        )
    )


def close_refusal(db: Session, item: Item) -> str | None:
    """Why the worker's run `item` takes no close for good as its Item stands
    (DB 345): None while it is open, its Session's state deciding then, and
    while it waits on its documents (`waiting_on_documents`), its project's
    standing apart; else that it is done, closed for good or otherwise, that
    its conversation has gone on, or that no document of it is open."""
    if item.done_cause_code != TURN_ENDED:
        return done_refusal(item)
    latest, open_ = db.execute(_waiting_parts(), {"id": item.id}).one()
    if not latest:
        return GONE_ON
    if not open_:
        return NONE_OPEN
    return None


@cache
def _waiting_parts() -> Select[bool, bool]:
    """`close_refusal`'s statement, built once, of the work item bound as
    `id`: whether it is the latest of its conversation, and whether a
    document of that conversation is open."""
    return (
        select(_latest_of_conversation(), _documents_open())
        .select_from(Item)
        .join(AgentSession, AgentSession.id == Item.id)
        .where(Item.id == bindparam("id"))
    )


def ended_its_turn(item: Item, session: AgentSession) -> bool:
    """Whether the worker's run `item`, its Session `session`, is done at its
    turn's end: done `turn_ended`, or closed for good since, while it waited
    on its documents, its Session `idle` or `ended` as its turn's end left it
    (DB 347, 651). One closed for good while open is `stopped` or `failed`,
    and its turn's end owes no job (DB 348)."""
    return item.done_cause_code == TURN_ENDED or (
        item.done_cause_code == CANCELLED
        and session.state_code in (SessionState.IDLE, SessionState.ENDED)
    )


def done_refusal(item: Item) -> str | None:
    """Why a work item takes no Resume: it is done, closed for good or
    otherwise (DB 347); None while it is open. A close reads it for one done
    any way but at its turn's end (`close_refusal`)."""
    if item.done_at is None:
        return None
    if item.done_cause_code == CANCELLED:
        return CLOSED_FOR_GOOD
    return "it is done"
