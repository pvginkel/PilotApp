"""The record's own writes (design 1 §6.4, F32.4): a person's answer, Done on
an action, undo, Done on a document, Read and Reviewed; Finish's close of the
open items (F5.1); Archive's and Reopen's close of the archive question (DB
265); the switch's Yes to the confirmations it answers (F4.2);
a work item's place and its done at its turn's end (DB Work, decision 44);
the debrief's notice a work item's done places (DB decision 82); the claimed
actions a work item is named for at its `add_item`, of a registered document
or an item of Pilot's own (DB decision 64, widened by D224); an item of
Pilot's own done at the save that writes its last open block's `done` (DB
163); a person's fold of an open item and their unfold (DB decision 75);
the chat's cancel of an ask Pilot added, on a person's word (DB 297); a
stopped work item's close for good, a person's or Pilot's (DB decision 78);
and a member's taking of the offer of Pilot's note, which places Pilot's job
(DB 629).

Each is a write of the caller's transaction, under the document's row lock
(TD §8.5), a close and an Undo under its project's row first, and refused
while the project is archived (D012); a work item's, which has no document,
under its project's row or its item's. A
write that touches the text splices it into the published text and publishes
it, whether or not the path's latest save is held: the tree keeps the agent's
ingest then, and the next clean save's merge carries the write to the file
(design 1 §5.2, §7). No write raises *modified*. A close of a registered
document owes its text to the file it was registered from, written back once
the transaction commits (F65.1). The close that leaves no document of a work
item's ended run open continues its conversation in the same transaction
(decision 44, review 1): the session start places the continuation, and every
document of the run is consumed by it, its Undo gone. A person's close of an
item of Pilot's own places the job after it in the same transaction (F59; DB
decision 45), whose brief consumes the item, and an Undo before that brief
withdraws the job (`Jobs`). One the chat records on their behalf, whose own
turn carries the ruling out, places none and is consumed on the spot by the
chat's Session; an item of Pilot's own that a save closes, writing its last
open block's `done`, by the Session the save is credited to. Neither offers
an Undo after it (D225, D226), as after a brief; a notice's Read keeps its Undo.
"""

import uuid
from collections.abc import Sequence
from datetime import datetime

import pilot_dsl as dsl
from sqlalchemy import ColumnElement, Select, and_, select

from app.engine.bus import ProjectChanged, WriteBackOwed
from app.engine.documents import (
    ARCHIVE_BLOCK,
    ARCHIVE_QUESTION,
    CONFIRMATION,
    DOCUMENT,
    OPENING,
    PROSE,
)
from app.engine.paths import tree_path
from app.engine.record_answers import AnswersLayer
from app.engine.record_close import (
    ANSWERED,
    ARCHIVED,
    CANCELLED,
    FINISHED,
    NOTICE,
    _a_person,
    _not_archived,
    _not_done,
    _now,
    _published,
    _refusal_as_invalid,
    _value,
)
from app.engine.record_work_items import DEBRIEF_NOTICE, WORK
from app.exceptions import InvalidOperationException
from app.models import Block, ConfirmationReason, Document, Item, Project, User, Work
from app.models.reference import AnswerChannel, ProjectState, WorkTrigger

ASKS = ("decision", CONFIRMATION, "question", "action", DOCUMENT)
"""The kinds of an ask Pilot added that the chat calls off (DB 297)."""

REGISTERED_CANCEL = (
    "a document a work item's run registered is called off by the Cancel on its"
    " page, which ends that run"
)
"""Why the chat's cancel takes no registered document (DB 297)."""

YES = "Yes"


class RecordService(AnswersLayer):
    def undo(self, item: Item) -> None:
        """Undo of a done prose item but an archive question (DB 265), or of a
        debrief's notice (`_undo_read`; DB 613), while no session has consumed
        it, its Done Cause offers it (DB 164, F14.1) and its project is
        neither finished (D028) nor archived (D012): its done cleared, and on
        a one-ask item its block's answer with it, an answer of Pilot's it
        replaced not restored (decision 6); a registered document's
        write-back of that close with it, so that its next close writes it
        again (F65.1); and the job its close placed, held before its brief,
        withdrawn, its work item done `withdrawn`, so that its next close
        places another.

        The project's row is held shared before the document's, so that
        Finish and Reopen, which change the project's state under its row
        lock, never interleave with an Undo. The job's Session is locked
        before the item is read, so that the brief, which consumes the item
        under that lock, and the Undo never both take effect.
        """
        operation = f"undo item {item.id}"
        form = self.references.form(self.db, item.kind_code)
        if form not in (PROSE, DEBRIEF_NOTICE):
            raise InvalidOperationException(
                operation, f"a {item.kind_code} item offers no undo"
            )
        self.db.scalars(
            select(Project.id)
            .where(Project.id == item.project_id)
            .with_for_update(read=True)
        ).one()
        if form == DEBRIEF_NOTICE:
            self._undo_read(item, operation)
            return
        document = self.db.get_one(Document, item.id)
        project, _ = self._locked(document)
        job = self.jobs().unbriefed(item)
        self.db.refresh(item)
        refusal = self._undo_refusal(item)
        if refusal is not None:
            raise InvalidOperationException(operation, refusal)
        if item.done_cause_code == ANSWERED:
            # The one answer a person gave the one-ask item: a done item takes
            # no other.
            block = next(
                block
                for block in dsl.parse(_published(document)).blocks
                if block.by is not None and block.by != dsl.AGENT
            )
            with _refusal_as_invalid():
                text = dsl.clear_answer(_published(document), block.local_id)
            self.document_service.publish(document, text)
        item.done_at = None
        item.done_cause_code = None
        item.done_by_user_id = None
        document.written_back_at = None
        document.write_back_refused_at = None
        if job is not None:
            self.jobs().withdraw(job, _now())
        self.view_service.timeline_moved(project)

    def _undo_read(self, item: Item, operation: str) -> None:
        """Undo of a debrief's notice's Read, under its project's row held
        shared (`undo`): the same notice open again (DB 607). It has no
        Document, so its own row is held where a document's would be, and no
        job followed its Read, so none is withdrawn."""
        item = self.db.get_one(
            Item, item.id, with_for_update=True, populate_existing=True
        )
        refusal = self._undo_refusal(item)
        if refusal is not None:
            raise InvalidOperationException(operation, refusal)
        item.done_at = None
        item.done_cause_code = None
        item.done_by_user_id = None
        self.view_service.timeline_moved(self.db.get_one(Project, item.project_id))

    def fold(self, project: Project, item: Item, folded: bool) -> None:
        """A person's fold of `item`, or, `folded` false, their unfold (F12.3;
        DB 316, 317), in the caller's transaction, which holds the project's
        row: taken on an open item the timeline draws as a box of its own, a
        prose item but the opening, a work item's run or the setup's job
        while not retried, and a wait. Whether the item is Pilot's is the
        caller's to refuse. One that stands so already is taken and changes
        nothing. The item's row is held and read again, so that a close
        committed before it refuses the fold; one committed after it clears
        the fold (`Item.done_at`). The store's tree holds no fold, so the
        project's screens alone are told (DB 321).

        Raises:
            InvalidOperationException: the project is archived, the item is
                done, or the timeline draws no box of its own for it.
        """
        operation = f"{'fold' if folded else 'unfold'} item {item.id}"
        _not_archived(project, operation)
        item = self.db.get_one(
            Item, item.id, with_for_update=True, populate_existing=True
        )
        _not_done(item, operation)
        boxless = self._boxless(item)
        if boxless is not None:
            raise InvalidOperationException(operation, boxless)
        if item.folded == folded:
            return
        item.folded = folded
        self.db.flush()
        self.engine_bus.emit(ProjectChanged(project.id))

    def _boxless(self, item: Item) -> str | None:
        """Why the timeline draws no box of its own for the open `item`, none
        where it draws one (DB 317): the opening is its prompt, a retried job
        its line (D078), and every job but the setup's shows on the item it
        follows from (F59.1)."""
        if item.kind_code == OPENING:
            return "the opening does not fold"
        if item.kind_code != WORK:
            return None
        work = self.db.get_one(Work, item.id)
        if work.retried_by_id is not None:
            return "a retried job is a line"
        if (
            work.session_kind_code != WORK
            and work.trigger_code is not WorkTrigger.SETUP
        ):
            return "a job shows on the item it follows from"
        return None

    def retry_write_backs(self, continuation_id: uuid.UUID) -> None:
        """A Resume of the continuation `continuation_id`, in the caller's
        transaction: each document it carries whose write-back the controller
        refused owes it again, under the document's row lock, so that its
        start writes it before it sends (F125)."""
        refused = self.db.execute(
            select(Document, Item.created_by_session_id)
            .join(Item, Item.id == Document.id)
            .where(
                Item.consumed_session_id == continuation_id,
                Document.write_back_refused_at.is_not(None),
            )
            .order_by(Document.id)
            .with_for_update(of=Document)
            .execution_options(populate_existing=True)
        ).all()
        for document, run_id in refused:
            # A registered document is its Session's.
            assert run_id is not None
            document.write_back_refused_at = None
            self.engine_bus.emit(WriteBackOwed(run_id))
        self.db.flush()

    def offers_undo(self, item: Item) -> bool:
        """Whether `undo` takes the item now, as it stands."""
        return (
            self.references.form(self.db, item.kind_code) in (PROSE, DEBRIEF_NOTICE)
            and self._undo_refusal(item) is None
        )

    def close_unanswered(self, project: Project, user: User, at: datetime) -> None:
        """Finish's close (F5.1): every open item of the project but the
        opening, which is never done, done unanswered at `at` by `user`, its
        Done Cause `finished`, which offers no undo. The text is untouched.

        Each prose item's document row is held first, so a write of one
        document waits for the close or the close finds its item done.
        """
        self.db.scalars(
            select(Document.id)
            .join(Item, Item.id == Document.id)
            .where(_open_in(project))
            .order_by(Document.id)
            .with_for_update(of=Document)
        ).all()
        items = self.db.scalars(
            select(Item)
            .where(_open_in(project))
            .order_by(Item.seq)
            .with_for_update()
            .execution_options(populate_existing=True)
        ).all()
        for item in items:
            item.done_at = at
            item.done_cause_code = FINISHED
            item.done_by_user_id = user.id
        if items:
            self.view_service.timeline_moved(project)

    def cancel(
        self,
        project: Project,
        document_ids: Sequence[uuid.UUID],
        user: User,
        operation: str,
    ) -> None:
        """A person's Cancel on a document of a run (F28.9; DB 297 to 299):
        the run's open registered documents `document_ids` done at once by
        `user`, their Done Cause `cancelled`, which offers no undo, in the
        caller's transaction, which holds the project's row exclusively. The
        texts are untouched: no Version is cut, no write-back is owed and no
        continuation is placed, so the run is ended.

        Raises:
            InvalidOperationException: `user` is Pilot, or the project is
                archived.
        """
        _a_person(user, operation, "a Cancel is a person's")
        _not_archived(project, operation)
        self.db.scalars(
            select(Document.id)
            .where(Document.id.in_(document_ids))
            .order_by(Document.id)
            .with_for_update()
        ).all()
        items = self.db.scalars(
            select(Item)
            .where(Item.id.in_(document_ids), Item.done_at.is_(None))
            .order_by(Item.seq)
            .with_for_update()
            .execution_options(populate_existing=True)
        ).all()
        at = _now()
        for item in items:
            item.done_at = at
            item.done_cause_code = CANCELLED
            item.done_by_user_id = user.id
        if items:
            self.view_service.timeline_moved(project)

    def call_off(self, item: Item, user: User) -> None:
        """The chat's cancel of an ask Pilot added, on the word of the person
        `user` (DB 297, 299): an open decision, confirmation, question, action
        or document that a session of Pilot's own added, done at once by
        `user`, its Done Cause `cancelled`, which offers no undo. Its text
        and its blocks stand as they are; no job is placed after it and no
        run is ended.

        Raises:
            InvalidOperationException: the item is a work item, a wait or a
                debrief's notice; the project is archived; `user` is Pilot;
                the item is a registered document, a notice, or no ask Pilot
                added; or it is done.
        """
        if self.references.form(self.db, item.kind_code) != PROSE:
            raise InvalidOperationException(
                f"cancel item {item.id}", f"a {item.kind_code} item is no ask"
            )
        document = self.db.get_one(Document, item.id)
        project, _ = self._closing(document)
        operation = f"cancel {tree_path(project, document.path)}"
        _not_archived(project, operation)
        _a_person(user, operation, "Pilot calls off no ask on its own word")
        if document.source_path is not None:
            raise InvalidOperationException(operation, REGISTERED_CANCEL)
        if item.kind_code == NOTICE:
            raise InvalidOperationException(
                operation, "a notice asks nothing, and takes its Read"
            )
        if item.kind_code not in ASKS or not self.pilots_own(item):
            raise InvalidOperationException(operation, "it is no ask Pilot added")
        _not_done(item, operation)
        item.done_at = _now()
        item.done_cause_code = CANCELLED
        item.done_by_user_id = user.id
        self.view_service.timeline_moved(project)

    def close_archive_question(
        self,
        project: Project,
        user: User,
        answer: str,
        *,
        note: str | None = None,
    ) -> Item | None:
        """The project's open archive question, if it has one, answered
        `answer`, Archive or Keep, by `user`, with `note`, its done
        `answered`: the menu's Archive closes it as its Archive and Reopen as
        its Keep (DB 265). Returns the question it closed.

        In the caller's transaction, which holds the project's row shared, as
        a change of its standing does (`ProjectService._locked`), so that no
        other close runs beside it. The question's document row is held, not
        the project's: a change that stops the project's sessions never
        upgrades its hold on the row, which a send holding its chat's Session
        waits on for its inserts."""
        document = self.db.scalars(
            select(Document)
            .join(Item, Item.id == Document.id)
            .where(
                Item.project_id == project.id,
                Item.kind_code == ARCHIVE_QUESTION,
                Item.done_at.is_(None),
            )
            .with_for_update(of=Document)
            .execution_options(populate_existing=True)
        ).one_or_none()
        if document is None:
            return None
        question = self.db.get_one(Item, document.id)
        at = _now()
        with _refusal_as_invalid():
            text = dsl.write_answer(
                _published(document),
                ARCHIVE_BLOCK,
                answer=answer,
                by=user.handle,
                at=at,
                via=dsl.AnswerChannel(AnswerChannel.APP.value),
                note=_value(note),
            )
        self.document_service.publish(document, text)
        self._mark(project, question, document, ANSWERED, user, at)
        return question

    def autopilot_yes(self, project: Project, user: User) -> None:
        """The switch's Yes (F4.2; DB decisions 7, 58), in the caller's
        transaction, which holds the project's row exclusively: every
        confirmation the switch answers that is open once its document's row
        is held, answered `Yes` by `user` through `autopilot` as `answer`
        answers it, so that an item of Pilot's own places the job after it and
        a registered document owes its write-back and may continue its run."""
        taken = autopilot_may_take(project).subquery()
        documents = self.db.scalars(
            select(Document.id)
            .where(Document.id.in_(select(taken.c.document_id)))
            .order_by(Document.id)
            .with_for_update()
        ).all()
        for document_id, local_id in self.db.execute(
            autopilot_may_take(project).where(Block.document_id.in_(documents))
        ).all():
            self.answer(
                self.db.get_one(Document, document_id),
                local_id,
                user,
                YES,
                via=AnswerChannel.AUTOPILOT,
            )

    def _undo_refusal(self, item: Item) -> str | None:
        """Why a prose item takes no undo now, or none."""
        if item.done_at is None:
            return "the item is not done"
        if item.kind_code == ARCHIVE_QUESTION:
            return "an archive question offers no undo"
        if item.consumed_at is not None:
            return "a session has taken the item's answers"
        # A done item has its cause (`ck_items_done`).
        assert item.done_cause_code is not None
        if not self.references.undo_offered(self.db, item.done_cause_code):
            return f"an item done as {item.done_cause_code} offers no undo"
        project = self.db.get_one(Project, item.project_id)
        if project.archived:
            return ARCHIVED
        if project.state_code is ProjectState.FINISHED:
            return "the project is finished"
        return None


def autopilot_may_take(project: Project) -> Select[uuid.UUID, str]:
    """The project's open confirmations the switch answers (F4.2, F4.4; DB
    decision 58), each as its document's id and its local id, in timeline
    order: unanswered, on an open item, `because` a reason that does not ask
    under auto pilot."""
    return (
        select(Block.document_id, Block.local_id)
        .join(Item, Item.id == Block.document_id)
        .join(ConfirmationReason, ConfirmationReason.code == Block.because_code)
        .where(
            Item.project_id == project.id,
            Item.done_at.is_(None),
            Block.confirmation,
            Block.answer.is_(None),
            ConfirmationReason.asks_under_autopilot.is_(False),
        )
        .order_by(Item.seq, Block.position)
    )


def _open_in(project: Project) -> ColumnElement[bool]:
    """The project's open items but the opening."""
    return and_(
        Item.project_id == project.id,
        Item.done_at.is_(None),
        Item.kind_code != OPENING,
    )
