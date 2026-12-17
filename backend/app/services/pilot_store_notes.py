"""The brain's tools by which Pilot speaks beside the asks, none writing an
Effect: the pre-ruling pass's question to a document's writer (DB decision
59), its lines on a debrief (DB decision 85), and Pilot's notes and alerts on
an item (DB decision 84) (`PilotStoreService`)."""

import uuid
from datetime import UTC, datetime

import pilot_dsl as dsl
from prometheus_client import Counter
from sqlalchemy import exists, literal, select

from app.exceptions import (
    AuthorizationException,
    InvalidOperationException,
    RecordNotFoundException,
)
from app.models import (
    Block,
    BlockOption,
    ClarificationRun,
    Document,
    Item,
    PilotNote,
    SendAlert,
    Turn,
    User,
    Work,
    WriterQuestion,
)
from app.models.reference import BlockKind, WorkTrigger
from app.schemas.pilot_store import NotableOutcome, StandingOutcome
from app.services.pilot_store_asks import AsksLayer, _parts
from app.services.pilot_store_brain import JOB, Brain
from app.services.timeline_service import writer_asked
from app.services.working_on import run_of
from app.services.working_on_reading import Reading

PASS_QUESTIONS_TOTAL = Counter(
    "pilot_pass_questions_total",
    "Questions the pre-ruling pass put to a registered document's writer, by project",
    ["project"],
)


class NotesLayer(AsksLayer):
    """Records the pass's question and its lines, and Pilot's notes and
    alerts."""

    def ask_writer(self, brain: Brain, block_id: str, question: str) -> list[str]:
        """The pre-ruling pass's `question` to the writer of the registered
        document whose unanswered block `block_id` names, recorded as a
        Writer Question of the job's Turn in flight, once a block (F86.8; DB
        assertion 250), the document's line saying so and the question
        counted. No Effect: the call changes no ask. One round per worker
        turn: the job after a clarification run asks nothing (DB 256), nor
        does a pass whose run another pass asked about, a Retry of a pass
        that asked (DB 254).

        Returns:
            The local ids of the document's blocks its writer is asked about,
            in their order

        Raises:
            AuthorizationException: the brain is a chat's, or its turn has
                ended.
            RecordNotFoundException: the block's item is not of the brain's
                project, or its document has no such block.
            InvalidOperationException: the question is blank, the job asks
                nothing, the item is no registered document or is done, or the
                block is answered or was asked about already.
        """
        operation = f"ask the writer about block {block_id}"
        if brain.kind_code != JOB:
            raise AuthorizationException(
                f"Cannot {operation} because session {brain.session_id} is a"
                f" {brain.kind_code} session: the pre-ruling pass, a job's, asks"
            )
        if not question.strip():
            raise InvalidOperationException(operation, "the question is blank")
        project = self._project(brain)
        refusal = self._asks_nothing(brain)
        if refusal is not None:
            raise InvalidOperationException(operation, refusal)
        item_id, local_id = _parts(block_id)
        item = self._item(brain, item_id)
        document = self.db.get(Document, item.id)
        if document is None or document.source_path is None:
            raise InvalidOperationException(
                operation, f"item {item.id} is no registered document"
            )
        self.document_service.lock(document)
        if item.done_at is not None:
            raise InvalidOperationException(operation, "the document is done")
        block = self.db.scalars(
            select(Block).where(
                Block.document_id == item.id, Block.local_id == local_id
            )
        ).one_or_none()
        if block is None:
            raise RecordNotFoundException("Block", f"{item.id}/{local_id}")
        if block.answer is not None or block.done_at is not None:
            raise InvalidOperationException(operation, f"block {local_id} is answered")
        if self.db.scalar(select(exists().where(WriterQuestion.block_id == block.id))):
            raise InvalidOperationException(
                operation, f"its writer was asked about block {local_id} already"
            )
        self.db.add(
            WriterQuestion(
                turn_id=self._turn_in_flight(brain),
                block_id=block.id,
                question=question,
            )
        )
        self.db.flush()
        PASS_QUESTIONS_TOTAL.labels(project=str(project.id)).inc()
        self.view_service.timeline_moved(project)
        return writer_asked(self.db, [item.id])[item.id]

    def _asks_nothing(self, brain: Brain) -> str | None:
        """Why the job asks its writer nothing, one round per worker turn;
        None while it may ask. Its trigger item is the run whose turn it
        takes: a clarification run's (DB 256), or one another pass of it
        asked about already (DB 254)."""
        run_id = self.db.scalar(
            select(Work.trigger_item_id).where(Work.id == brain.session_id)
        )
        if run_id is None:
            return None
        if self.db.get(ClarificationRun, run_id) is not None:
            return (
                "the writer has answered the questions of the pass before it:"
                " this pass asks nothing"
            )
        if self.db.scalar(
            select(
                exists().where(
                    WriterQuestion.turn_id == Turn.id,
                    Turn.session_id == Work.id,
                    Work.trigger_item_id == run_id,
                    Work.id != brain.session_id,
                )
            )
        ):
            return (
                "another pass of the same run asked its writer already:"
                " one round per worker turn"
            )
        return None

    def write_notable(self, brain: Brain, text: str) -> NotableOutcome:
        """Pilot's lines `text` on the debrief of the work item whose turn
        the brain's job follows, the pre-ruling pass after it, a Retry of
        that pass included, which is a job for the same trigger; a later
        call replaces them (F52.4; DB 636). No Effect: the call changes no
        ask.

        Raises:
            AuthorizationException: the brain is a chat's.
            InvalidOperationException: the job follows no work item's turn,
                or the work item gave no debrief.
        """
        operation = "write Pilot's lines on a debrief"
        if brain.kind_code != JOB:
            raise AuthorizationException(
                f"Cannot {operation} because session {brain.session_id} is a"
                f" {brain.kind_code} session: the job after a work item's turn"
                " writes them"
            )
        self._project(brain)
        run_id = self.db.scalar(
            select(Work.trigger_item_id).where(
                Work.id == brain.session_id,
                Work.trigger_code == WorkTrigger.WORKER_TURN_ENDED,
            )
        )
        if run_id is None:
            raise InvalidOperationException(
                operation, "this job follows no work item's turn"
            )
        replaced = self.record_service.write_notable(run_id, text)
        return "replaced" if replaced else "written"

    def note(
        self,
        brain: Brain,
        item_id: uuid.UUID,
        block_id: str | None,
        *,
        text: str | None,
        suggested_answer: str | None,
        suggested_note: str | None,
        offer: str | None,
    ) -> StandingOutcome:
        """Pilot's note on the block `block_id`, `<item id>/<local id>`, of
        the open prose item `item_id`, or without it on the item as a whole,
        recorded as a Pilot Note of the brain's Turn in flight (F86.10; DB
        616 to 627): a later one in the same place replaces the one standing
        there, which stays on the record, and a call that gives none of the
        four withdraws it. No Effect: the call changes no ask, neither the
        document's text nor what waits or is held (DB 632). A block a run
        holds takes a note from the job after the turn of a Work of that run
        alone, a Retry of it included: the job whose plan notes a claimed
        action that run left undone, which the run holds until that job
        ends.

        Raises:
            AuthorizationException: the brain's turn has ended.
            RecordNotFoundException: the item is not of the brain's project,
                or its document has no such block.
            InvalidOperationException: the item has no block or is done; the
                block is of another item, is answered by Pilot or held by
                another run; a suggested answer on a block that takes none,
                an offer on anything but an open action, anything but `text`
                on the item as a whole; a withdrawal where no note stands.
        """
        place = str(item_id) if block_id is None else block_id
        operation = f"note {place}"
        project = self._project(brain)
        item = self._item(brain, item_id)
        document = self.db.get(Document, item.id)
        if document is None or not self.db.scalar(
            select(exists().where(Block.document_id == item.id))
        ):
            raise InvalidOperationException(operation, f"item {item.id} has no block")
        self.document_service.lock(document)
        if item.done_at is not None:
            raise InvalidOperationException(operation, f"item {item.id} is done")
        block = None if block_id is None else self._noted_block(brain, item, block_id)
        standing = self._standing_note(item.id, None if block is None else block.id)
        outcome: StandingOutcome
        if (text, suggested_answer, suggested_note, offer) == (None, None, None, None):
            if standing is None:
                raise InvalidOperationException(
                    operation, f"no note of Pilot's stands on {place}"
                )
            standing.withdrawn_at = datetime.now(UTC)
            outcome = "withdrawn"
        else:
            refusal = self._note_refusal(
                block,
                suggested_answer=suggested_answer is not None,
                suggested_note=suggested_note is not None,
                offer=offer is not None,
            )
            if refusal is not None:
                raise InvalidOperationException(operation, refusal)
            self.db.add(
                PilotNote(
                    item_id=item.id,
                    block_id=None if block is None else block.id,
                    turn_id=self._turn_in_flight(brain),
                    text=text,
                    suggested_answer=suggested_answer,
                    suggested_note=suggested_note,
                    offer=offer,
                )
            )
            outcome = "written" if standing is None else "replaced"
        self.db.flush()
        self.view_service.timeline_moved(project)
        return outcome

    def _noted_block(self, brain: Brain, item: Item, block_id: str) -> Block:
        """The block `block_id` of `item` that a note may stand on: neither
        answered by Pilot nor held by a run other than the brain's own (DB
        627)."""
        operation = f"note {block_id}"
        block_item, local_id = _parts(block_id)
        if block_item != item.id:
            raise InvalidOperationException(
                operation, f"block {block_id} is not of item {item.id}"
            )
        block = self.db.scalars(
            select(Block).where(
                Block.document_id == item.id, Block.local_id == local_id
            )
        ).one_or_none()
        if block is None:
            raise RecordNotFoundException("Block", block_id)
        if _answered_by(block, self._pilot()):
            raise InvalidOperationException(
                operation, f"block {local_id} is answered by Pilot"
            )
        if self._held_elsewhere(brain, block):
            raise InvalidOperationException(
                operation, f"block {local_id} is held by another run of Pilot's"
            )
        return block

    def _held_elsewhere(self, brain: Brain, block: Block) -> bool:
        """Whether a run holds `block` (DB 295) and the brain is not the job
        after the turn of one of that run's Works, a Retry of it included."""
        holding = next(
            (
                naming
                for naming in Reading(self.db).namings
                if naming.block_id == block.id and naming.holding
            ),
            None,
        )
        if holding is None:
            return False
        after = self.db.scalar(
            select(Work.trigger_item_id).where(
                Work.id == brain.session_id,
                Work.trigger_code == WorkTrigger.WORKER_TURN_ENDED,
            )
        )
        return after is None or after not in set(
            self.db.scalars(run_of(literal(holding.work_id)))
        )

    def _note_refusal(
        self,
        block: Block | None,
        *,
        suggested_answer: bool,
        suggested_note: bool,
        offer: bool,
    ) -> str | None:
        """Why a note that gives the fields named true is refused on
        `block`, none for the item as a whole; None where it is taken (DB
        626, 627)."""
        if block is None:
            if suggested_answer or suggested_note or offer:
                return "a note on the item as a whole holds `text` alone"
            return None
        is_action = block.kind_code is BlockKind.ACTION
        if (
            suggested_answer
            and is_action
            and not self.db.scalar(
                select(exists().where(BlockOption.block_id == block.id))
            )
        ):
            return (
                f"action {block.local_id} has no options: a suggested answer"
                " is on a block that takes an answer"
            )
        if offer and not is_action:
            return (
                f"block {block.local_id} is a {block.kind_code}: an offer is on"
                " an open action alone"
            )
        if offer and block.done_at is not None:
            return (
                f"action {block.local_id} is done: an offer is on an open action alone"
            )
        return None

    def _standing_note(
        self, item_id: uuid.UUID, block_id: int | None
    ) -> PilotNote | None:
        """The Pilot Note standing in a place, the item's block `block_id` or
        with none the item as a whole: its latest, unless withdrawn (DB
        625)."""
        latest = self.db.scalars(
            select(PilotNote)
            .where(PilotNote.item_id == item_id, PilotNote.block_id == block_id)
            .order_by(PilotNote.id.desc())
            .limit(1)
        ).one_or_none()
        return None if latest is None or latest.withdrawn_at is not None else latest

    def alert(
        self,
        brain: Brain,
        item_id: uuid.UUID,
        *,
        text: str | None,
        awaits: str | None,
    ) -> StandingOutcome:
        """Pilot's alert on the open prose item `item_id` that the block
        `awaits`, `<item id>/<local id>`, of another open item of the
        project, comes before its Send, `text` saying what to answer first
        and what the Send starts, recorded as a Send Alert of the brain's
        Turn in flight (F86.11; DB 621 to 623, 631): a later one replaces
        the one standing, which stays on the record, and a call that gives
        neither withdraws it. No Effect: it stops no Send and holds nothing
        (DB 632).

        Raises:
            AuthorizationException: the brain's turn has ended.
            RecordNotFoundException: the item or the awaited block's item is
                not of the brain's project, or that block's document has no
                such block.
            InvalidOperationException: one of `text` and `awaits` without the
                other; the item is no prose item or is done; the awaited
                block is of the item itself or of an item that is done; a
                withdrawal where no alert stands.
        """
        operation = f"alert on item {item_id}"
        if (text is None) != (awaits is None):
            raise InvalidOperationException(
                operation,
                "an alert gives its `text` and the block it `awaits` together,"
                " or neither to take it off",
            )
        project = self._project(brain)
        item = self._item(brain, item_id)
        document = self.db.get(Document, item.id)
        if document is None:
            raise InvalidOperationException(
                operation, f"item {item.id} is a {item.kind_code} item, no prose item"
            )
        self.document_service.lock(document)
        if item.done_at is not None:
            raise InvalidOperationException(operation, f"item {item.id} is done")
        latest = self.db.scalars(
            select(SendAlert)
            .where(SendAlert.item_id == item.id)
            .order_by(SendAlert.id.desc())
            .limit(1)
        ).one_or_none()
        standing = None if latest is None or latest.withdrawn_at is not None else latest
        outcome: StandingOutcome
        if text is None or awaits is None:
            if standing is None:
                raise InvalidOperationException(
                    operation, f"no alert of Pilot's stands on item {item.id}"
                )
            standing.withdrawn_at = datetime.now(UTC)
            outcome = "withdrawn"
        else:
            self.db.add(
                SendAlert(
                    item_id=item.id,
                    awaits_block_id=self._awaited(brain, item, awaits, operation).id,
                    turn_id=self._turn_in_flight(brain),
                    text=text,
                )
            )
            outcome = "written" if standing is None else "replaced"
        self.db.flush()
        self.view_service.timeline_moved(project)
        return outcome

    def _awaited(self, brain: Brain, item: Item, awaits: str, operation: str) -> Block:
        """The block `awaits` an alert on `item` names: a block of another
        open item of the brain's project (DB 631)."""
        awaited_id, local_id = _parts(awaits)
        awaited = self._item(brain, awaited_id)
        if awaited.id == item.id:
            raise InvalidOperationException(
                operation,
                f"block {awaits} is of the item itself: an alert awaits an ask of"
                " another item",
            )
        if awaited.done_at is not None:
            raise InvalidOperationException(
                operation,
                f"item {awaited.id} is done: an alert awaits an ask of an open item",
            )
        block = self.db.scalars(
            select(Block).where(
                Block.document_id == awaited.id, Block.local_id == local_id
            )
        ).one_or_none()
        if block is None:
            raise RecordNotFoundException("Block", awaits)
        return block


def _answered_by(block: Block, pilot: User) -> bool:
    """Whether `pilot` answered the Block (DB 627): answered as
    `pilot_dsl.Block.answered` reads it, a claim only once it is done, its
    `by` Pilot's."""
    claimed = (
        block.kind_code is BlockKind.ACTION
        and block.answer == dsl.CLAIM
        and block.done_at is None
    )
    answered = block.done_at is not None or (block.answer is not None and not claimed)
    return answered and block.answered_by_user_id == pilot.id
