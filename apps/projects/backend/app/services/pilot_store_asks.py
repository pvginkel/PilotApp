"""The brain's tools on what the record holds already (F86): an answer, a
mark, an ask called off, a work item stopped or closed, blocks named to a run
going on, and the project's finish; and the verbs of the tools' effect lines
(`PilotStoreService`)."""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import exists, select

from app.engine import researches
from app.engine.paths import DRAFT
from app.exceptions import InvalidOperationException, RecordNotFoundException
from app.models import Block, Document, Item, PilotNote, Project, Turn, User, Wait, Work
from app.models import Session as AgentSession
from app.models.reference import (
    AnswerChannel,
    DocumentRole,
    EffectKind,
    TransitionKind,
    UserKind,
    WorkTrigger,
)
from app.schemas.pilot_store import Mark
from app.services.effect_service import Change, EffectLine
from app.services.handing import hand_over, sides
from app.services.pilot_store_brain import JOB, Brain, BrainLayer
from app.services.project_draft import project_name
from app.services.session_start_stops import PILOTS_OWN
from app.services.working_on import pilots_refusal
from app.services.working_on_reading import Reading, in_flight

DRAFT_BLOCK = f"{DRAFT}/"
"""How a block of the draft's id starts, `project.md/<local id>`, the name
its definition chat gives it: the draft has no item to name it by."""

ADDED = "Added"
ANSWERED = "Answered"
MARKED: dict[Mark, str] = {
    "done": "Marked done",
    "read": "Marked read",
    "reviewed": "Marked reviewed",
}
CANCELLED = "Cancelled"
STOPPED = "Stopped"
CLOSED = "Closed"
FINISHED = "Finished"
FINISHED_AND_ARCHIVED = "Finished and archived"
"""The verbs of the tools' effect lines (F41)."""


@dataclass(frozen=True)
class _Ask:
    """A block a call names, as its document holds it."""

    document: Document
    local_id: str
    item: Item | None
    """The document's item; none for the draft's."""
    title: str
    """What its document is called on an effect line."""
    block_id: str
    """Its id as the effect line gives it."""


class AsksLayer(BrainLayer):
    """The tools on the items already there and on the project's finish."""

    def answer(
        self,
        brain: Brain,
        block_id: str,
        value: str,
        person: str,
        *,
        note: str | None,
        to: str | None,
        tool_use_id: str | None,
    ) -> EffectLine:
        """The answer `value` of the person whose handle is `person` to the
        block `block_id`, `<item id>/<local id>`, or `project.md/<local id>`,
        a block of the draft, in its definition chat (F47.4), recorded on
        their behalf through the chat, with `note` and, for `deferred`, `to`
        (F42.1, F86.2): the record's own answer, an item's undo included, but
        that an item of Pilot's own it closes is consumed by the brain's
        Session, whose turn carries it out, and offers no undo (D225). The
        call `tool_use_id`'s effect is "Answered · <local id> · <title>", the
        draft's title its own, else its file's name.

        Raises:
            RecordNotFoundException: the block is not of the brain's project,
                or no person has the handle.
            InvalidOperationException: a block of `project.md` outside its
                draft's definition chat; the record refuses the answer.
        """
        project = self._project(brain)
        ask = self._ask(brain, project, block_id, f"answer block {block_id}")
        self.record_service.answer(
            ask.document,
            ask.local_id,
            self._person(person),
            value,
            via=AnswerChannel.CHAT,
            note=note,
            to=to,
            session_id=brain.session_id,
        )
        return self._ask_settled(brain, ask, ANSWERED, tool_use_id)

    def _ask(
        self, brain: Brain, project: Project, block_id: str, operation: str
    ) -> _Ask:
        """The block `block_id`, `<item id>/<local id>`, of the brain's
        project, or `project.md/<local id>`, a block of the draft, in its
        definition chat (F47.4)."""
        if not block_id.startswith(DRAFT_BLOCK):
            item_id, local_id = _parts(block_id)
            item = self._item(brain, item_id)
            document = self.db.get(Document, item.id)
            if document is None:
                raise RecordNotFoundException("Block", block_id)
            return _Ask(
                document, local_id, item, self._title(item), f"{item.id}/{local_id}"
            )
        local_id = block_id.removeprefix(DRAFT_BLOCK)
        if not self._in_definition_chat(brain):
            raise InvalidOperationException(
                operation,
                f"`{DRAFT}` takes answers in its draft's definition chat alone",
            )
        draft = self.db.scalars(
            select(Document).where(
                Document.project_id == project.id,
                Document.role_code == DocumentRole.DRAFT,
            )
        ).one()
        # The record's refusal names the block by the draft's row id, which
        # the brain does not hold.
        if not self.db.scalar(
            select(
                exists().where(
                    Block.document_id == draft.id, Block.local_id == local_id
                )
            )
        ):
            raise RecordNotFoundException("Block", block_id)
        return _Ask(draft, local_id, None, project.name or DRAFT, block_id)

    def _ask_settled(
        self, brain: Brain, ask: _Ask, verb: str, tool_use_id: str | None
    ) -> EffectLine:
        """The effect of the call `tool_use_id`, which recorded a person's
        answer to `ask` or their Done on it: "<verb> · <local id> · <title>",
        of kind `answered`, the one that names a block, by which *In the chat*
        finds the call (F42.3)."""
        block = self.db.scalars(
            select(Block).where(
                Block.document_id == ask.document.id, Block.local_id == ask.local_id
            )
        ).one()
        line = EffectLine(
            verb,
            f"{ask.local_id} · {ask.title}",
            item_id=None if ask.item is None else ask.item.id,
            block_id=ask.block_id,
        )
        self.effect_service.record(
            brain.session_id,
            tool_use_id,
            line,
            [Change(EffectKind.ANSWERED, block_id=block.id)],
        )
        return line

    def mark(
        self,
        brain: Brain,
        item_id: uuid.UUID | None,
        mark: Mark,
        person: str | None,
        tool_use_id: str | None,
        *,
        block_id: str | None = None,
        note: str | None = None,
    ) -> EffectLine:
        """`mark` on the item for the person whose handle is `person`, given
        through the chat (F86.3): Done on a document, with its
        recommendations, Read on a notice, Reviewed on a review, as the record
        marks them, Done and Reviewed on an item of Pilot's own consumed by
        the brain's Session, which offers no undo (D225). Without `person`,
        Pilot's own Done on a document it settled whole (DB decision 42), or
        on a registered document of one block it settled, or on an open wait,
        with its `note` (F27.4, DB 300). The call `tool_use_id`'s effect is
        "Marked <mark> · <title>". With `block_id` in place of `item_id`,
        that person's Done on the one action (`_mark_action`).

        Raises:
            RecordNotFoundException: the item or the block is not of the
                brain's project, or no person has the handle.
            InvalidOperationException: both `item_id` and `block_id`, or
                neither; Read or Reviewed without a person; a wait's mark
                with a person, or without a note, or a note on any other
                item; on a block, what `_mark_action` refuses; the record
                refuses the mark.
        """
        project = self._project(brain)
        if item_id is None and block_id is not None:
            return self._mark_action(
                brain, project, block_id, mark, person, tool_use_id, note=note
            )
        if item_id is None or block_id is not None:
            raise InvalidOperationException(
                f"mark {mark}",
                "a mark is on an `item` or on one action's `block`, and the call"
                f" names {'neither' if item_id is None else 'both'}",
            )
        item = self._item(brain, item_id)
        operation = f"mark item {item.id} {mark}"
        wait = self.db.get(Wait, item.id)
        if wait is not None:
            if mark != "done" or person is not None:
                raise InvalidOperationException(
                    operation, "a wait is closed by Pilot's own `done`, with no `for`"
                )
            if note is None:
                raise InvalidOperationException(
                    operation,
                    "a wait's `done` takes a `note`: what was read and when, and"
                    " the action after it started",
                )
            self.wait_service.close(
                project, wait, self._pilot(), brain.session_id, note
            )
        elif note is not None:
            raise InvalidOperationException(
                operation, "a `note` is a wait's, at its `done`"
            )
        elif person is None:
            if mark != "done":
                raise InvalidOperationException(
                    operation,
                    "Pilot's own mark is Done, on a document it settled whole:"
                    " Read and Reviewed are a person's, named by `for`",
                )
            self.record_service.done(item, self._pilot())
        else:
            user = self._person(person)
            match mark:
                case "done":
                    self.record_service.done(
                        item, user, via=AnswerChannel.CHAT, session_id=brain.session_id
                    )
                case "read":
                    self.record_service.read(item, user, via=AnswerChannel.CHAT)
                case "reviewed":
                    self.record_service.reviewed(
                        item, user, via=AnswerChannel.CHAT, session_id=brain.session_id
                    )
        line = EffectLine(MARKED[mark], self._title(item), item_id=item.id)
        self.effect_service.record(
            brain.session_id,
            tool_use_id,
            line,
            [Change(EffectKind.MARKED, item_id=item.id)],
        )
        return line

    def _mark_action(
        self,
        brain: Brain,
        project: Project,
        block_id: str,
        mark: Mark,
        person: str | None,
        tool_use_id: str | None,
        *,
        note: str | None,
    ) -> EffectLine:
        """Done on the action `block_id`, named as `answer` names a block, by
        the person whose handle is `person`, given through the chat with
        `note`, their words (F42.1): what the app's Done on it records and
        closes, an item of Pilot's own it closes consumed by the brain's
        Session, which offers no undo (D225). It is refused where the app's
        is, on an item that is Pilot's and on a block Pilot holds. The call
        `tool_use_id`'s effect is "Marked done · <local id> · <title>".

        Raises:
            RecordNotFoundException: the block is not of the brain's project,
                or no person has the handle.
            InvalidOperationException: another mark than Done, or no person;
                a block of `project.md` outside its draft's definition chat;
                the item is Pilot's or the block held; the record refuses the
                Done.
        """
        operation = f"mark block {block_id} {mark}"
        if mark != "done":
            raise InvalidOperationException(
                operation, "a block takes `done` alone: Read and Reviewed are an item's"
            )
        if person is None:
            raise InvalidOperationException(
                operation,
                "Done on one action is a person's, named by `for`: Pilot settles"
                " an action in the file",
            )
        ask = self._ask(brain, project, block_id, operation)
        if ask.item is not None:
            refusal = pilots_refusal(Reading(self.db), ask.item.id, ask.local_id)
            if refusal is not None:
                raise InvalidOperationException(operation, refusal)
        self.record_service.done_action(
            ask.document,
            ask.local_id,
            self._person(person),
            via=AnswerChannel.CHAT,
            note=note,
            session_id=brain.session_id,
        )
        return self._ask_settled(brain, ask, MARKED[mark], tool_use_id)

    def cancel_ask(
        self,
        brain: Brain,
        item_id: uuid.UUID,
        person: str,
        tool_use_id: str | None,
    ) -> EffectLine:
        """The ask Pilot added called off on the word of the person whose
        handle is `person`, given in the chat (DB 297): the item done
        `cancelled`, by them, as the record calls it off. The call
        `tool_use_id`'s effect is "Cancelled · <title>", of kind `marked`.

        Raises:
            RecordNotFoundException: the item is not of the brain's project,
                or no person has the handle.
            InvalidOperationException: the record refuses the cancel.
        """
        self._project(brain)
        item = self._item(brain, item_id)
        self.record_service.call_off(item, self._person(person))
        line = EffectLine(CANCELLED, self._title(item), item_id=item.id)
        self.effect_service.record(
            brain.session_id,
            tool_use_id,
            line,
            [Change(EffectKind.MARKED, item_id=item.id)],
        )
        return line

    def stop_work(
        self,
        brain: Brain,
        item_id: uuid.UUID,
        tool_use_id: str | None,
        *,
        reason: str | None = None,
    ) -> EffectLine:
        """The work item's Session stopped by Pilot where it is, as a Stop
        stops it (F86.4, F67.1). The call `tool_use_id`'s effect is "Stopped ·
        <title>". With `reason`, the work item is closed for good in the same
        act, by Pilot, `reason` on its done line (DB 345, 346, 651): one
        stopped or failed already, or one done at its turn's end that waits
        on its documents, as it stands; one a Stop takes stopped first. Its
        effect is "Closed · <title>", of kind `stopped` as the stop's is (DB
        350).

        Raises:
            RecordNotFoundException: the item is not of the brain's project.
            InvalidOperationException: it is no work item, it is a job of
                Pilot's own (F26.3), or its Session is neither running,
                starting, held nor idle with its nudge owed; with `reason`,
                it is done and does not wait on its documents, its project is
                archived, or it is open and its Session is none of those nor
                stopped nor failed.
        """
        self._project(brain)
        item = self._item(brain, item_id)
        pilot = self._pilot()
        if reason is not None:
            self.session_start_service.close(self.db, item.id, pilot, reason=reason)
        elif self.db.get(Work, item.id) is None:
            raise InvalidOperationException(
                f"stop {self._title(item)}", "it is no work item"
            )
        else:
            self.session_start_service.stop(self.db, item.id, pilot)
        line = EffectLine(
            STOPPED if reason is None else CLOSED, self._title(item), item_id=item.id
        )
        self.effect_service.record(
            brain.session_id,
            tool_use_id,
            line,
            [Change(EffectKind.STOPPED, item_id=item.id)],
        )
        return line

    def add_researches(
        self, brain: Brain, item_id: uuid.UUID, block_ids: Sequence[str]
    ) -> list[str]:
        """The worker's run `item_id`, already going, named for the Blocks
        `block_ids`, each `<item id>/<local id>`, as `add_item`'s
        `researches` names them for a new one: each held through that run as
        a researched Block is, its line naming it, the latest naming standing
        (F65.5; DB 292, 295). The run is in flight at the call (DB 293, 294);
        the server holds no resume of it. No Effect: the call changes no ask,
        and the Blocks' lines show it.

        Returns:
            The ids of every Block whose standing naming names the run, this
            call's among them, in timeline order and each document's order

        Raises:
            RecordNotFoundException: the item, or a block's item, is not of
                the brain's project, or its document has no such block.
            InvalidOperationException: the item is no work item, is a job of
                Pilot's own (F26.3), or is not in flight: done, or stopped or
                failed where nothing goes on with it; a block the record
                refuses (`RecordService.researchable`), or one the run names
                already.
        """
        project = self._project(brain)
        item = self._item(brain, item_id)
        operation = f"name blocks to {self._title(item)}"
        work = self.db.get(Work, item.id)
        if work is None:
            raise InvalidOperationException(operation, "it is no work item")
        if work.session_kind_code == JOB:
            raise InvalidOperationException(operation, PILOTS_OWN)
        if item.done_at is not None:
            raise InvalidOperationException(operation, "it is done")
        if not self.db.scalar(
            select(
                exists().where(
                    Work.id == item.id,
                    Item.id == Work.id,
                    AgentSession.id == Work.id,
                    in_flight(Item, AgentSession, Work),
                )
            )
        ):
            state = self.db.get_one(AgentSession, item.id).state_code
            raise InvalidOperationException(
                operation, f"it is not going on: its session is {state.value}"
            )
        blocks = self.record_service.researchable(project, block_ids, operation)
        handing = sides(self.db, project.id)
        now = datetime.now(UTC)
        self.record_service.research_going(project, work, blocks, now, operation)
        hand_over(self.db, handing, now)
        named = researches.standing().subquery()
        return [
            f"{document_id}/{local_id}"
            for document_id, local_id in self.db.execute(
                select(Block.document_id, Block.local_id)
                .join(named, named.c.block_id == Block.id)
                .join(Item, Item.id == Block.document_id)
                .where(named.c.work_id == work.id)
                .order_by(Item.seq, Block.position)
            )
        ]

    def finish(
        self, brain: Brain, tool_use_id: str | None, *, archive: bool = False
    ) -> EffectLine:
        """The brain's project finished by Pilot as Finish finishes it (F86.5,
        F5.4), the call's effect, "Finished · <name>", written first: every
        Session of the project that runs, starts or is held is then stopped,
        the brain's own among them, whose turn the interrupt ends once this
        commits. With `archive`, Finish and archive: the project is archived
        in the same act and no archive question is placed, the finish Pilot's
        still and the archive the person's the call acts for (`_acts_for`),
        Pilot's where there is none, and the effect reads "Finished and
        archived · <name>". An unattended project is finished and archived so
        whatever `archive` says, its archive Pilot's too (F151.5; DB 343).

        Raises:
            InvalidOperationException: the project is a draft, finished or
                archived.
        """
        project = self._project(brain)
        archives = archive or project.unattended
        line = EffectLine(
            FINISHED_AND_ARCHIVED if archives else FINISHED, project_name(project)
        )
        self.effect_service.record(
            brain.session_id, tool_use_id, line, [Change(EffectKind.FINISHED)]
        )
        pilot = self._pilot()
        if archives:
            archiver = pilot if project.unattended else self._acts_for(brain)
            self.project_service.finish_and_archive(
                pilot, archiver or pilot, project.id
            )
        else:
            self.project_service.transition_as(
                pilot, project.id, TransitionKind.FINISHED
            )
        return line

    def _acts_for(self, brain: Brain) -> User | None:
        """The person whose word the brain's call carries out: a job's, the
        one whose close of its trigger item placed it (`JobService.item_done`)
        or whose press of an offer did, the note's taker
        (`JobService.offer_taken`); a chat's, the author of its Turn in
        flight. None where no person stands behind it: a job after a worker's
        turn, a wait's run, the setup, or a Turn the server wrote."""
        if brain.kind_code == JOB:
            user_id = self.db.scalar(
                select(Item.done_by_user_id)
                .join(Work, Work.trigger_item_id == Item.id)
                .where(
                    Work.id == brain.session_id,
                    Work.trigger_code == WorkTrigger.ITEM_DONE,
                )
            ) or self.db.scalar(
                select(PilotNote.offer_taken_by_user_id)
                .join(Work, Work.trigger_note_id == PilotNote.id)
                .where(
                    Work.id == brain.session_id,
                    Work.trigger_code == WorkTrigger.OFFER_TAKEN,
                )
            )
        else:
            user_id = self.db.scalar(
                select(Turn.author_user_id)
                .where(Turn.session_id == brain.session_id, Turn.ended_at.is_(None))
                .order_by(Turn.seq.desc())
                .limit(1)
            )
        if user_id is None:
            return None
        user = self.db.get_one(User, user_id)
        return user if user.kind_code == UserKind.PERSON else None


def _parts(block_id: str) -> tuple[uuid.UUID, str]:
    """A block's id, `<item id>/<local id>` (TD §4.9), as its two parts."""
    item, _, local = block_id.partition("/")
    return uuid.UUID(item), local
