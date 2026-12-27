"""The record's writes by a block's answer and an item's mark (design 1
§6.4, F32.4): a person's answer, Done on an action, Done on a document, Read
and Reviewed, and a member's taking of the offer of Pilot's note (DB 629);
and an item of Pilot's own done at the save that writes its last open
block's `done` (DB 163) (`RecordService`)."""

import uuid
from collections.abc import Sequence
from datetime import UTC, datetime

import pilot_dsl as dsl
from sqlalchemy import exists, select

from app.engine.documents import (
    ARCHIVE,
    ARCHIVE_QUESTION,
    DOCUMENT,
    KEEP,
    PROSE,
    REVIEW,
)
from app.engine.paths import tree_path
from app.engine.pilot_notes import differs, standing_notes
from app.engine.record_close import (
    MARKED,
    NOTICE,
    SETTLED,
    _a_person,
    _block,
    _blocks,
    _consume,
    _not_archived,
    _not_awaiting_read,
    _not_done,
    _now,
    _published,
    _refusal_as_invalid,
    _value,
)
from app.engine.record_work_items import DEBRIEF_NOTICE, WorkItemsLayer
from app.exceptions import InvalidOperationException, RecordNotFoundException
from app.models import Block, Document, Item, PilotNote, Project, User, Work
from app.models import Session as AgentSession
from app.models.reference import AnswerChannel, UserKind, VersionCause


class AnswersLayer(WorkItemsLayer):
    """Answers a block, and marks an item done."""

    def answer(
        self,
        document: Document,
        local_id: str,
        user: User,
        answer: str,
        *,
        via: AnswerChannel = AnswerChannel.APP,
        note: str | None = None,
        to: str | None = None,
        session_id: uuid.UUID | None = None,
    ) -> None:
        """`user`'s answer to block `local_id`, through `via`, with `note`:
        an option's label, `Agree`, `Yes` or `No`, or free words; `deferred`
        with `to`, a task in the plan or `plan` (decision 47). It replaces the
        block's answer, Pilot's included, while the item is not done (F32.2);
        the answer to a one-ask item is its done (DB 163). An archive question
        takes Archive or Keep alone (DB 263). An answer through the app that
        a done item holds from `user` already (`answered_so`) is taken as done
        and changes nothing, ahead of every refusal; the chat's is refused as
        any answer to a done item, since its tool call would show as an
        answer given. The chat's is made in the brain's Session `session_id`,
        which takes an item of Pilot's own the answer closes (`_mark`)."""
        project, item = self._closing(document)
        if via is AnswerChannel.APP and self.answered_so(
            document, local_id, user, answer, note=note, to=to
        ):
            return
        operation = f"answer block {local_id} of {tree_path(project, document.path)}"
        _not_archived(project, operation)
        _not_awaiting_read(item, document, operation)
        _a_person(user, operation, "Pilot answers in the file, `by: agent`")
        _not_done(item, operation)
        answer_text, note, to = _value(answer), _value(note), _value(to)
        if answer_text is None:
            raise InvalidOperationException(operation, "the answer is blank")
        if answer_text == dsl.DEFERRED and to is None:
            raise InvalidOperationException(operation, "`deferred` names no `to`")
        if to is not None and answer_text != dsl.DEFERRED:
            raise InvalidOperationException(
                operation, "`to` goes with `deferred` alone"
            )
        if to is not None and to != dsl.PLAN and not self.in_the_plan(project, to):
            raise InvalidOperationException(
                operation, f"`to: {to}` names neither `plan` nor a task in the plan"
            )
        if (
            item is not None
            and item.kind_code == ARCHIVE_QUESTION
            and answer_text not in (ARCHIVE, KEEP)
        ):
            raise InvalidOperationException(
                operation, f"an archive question is answered {ARCHIVE} or {KEEP}"
            )
        blocks = _blocks(item, document)
        block = _block(document, blocks, local_id)
        if (
            block.kind is dsl.BlockKind.ACTION
            and not block.options
            and answer_text != dsl.DEFERRED
        ):
            raise InvalidOperationException(
                operation, "an action without options is done, not answered"
            )
        at = _now()
        with _refusal_as_invalid():
            text = dsl.write_answer(
                _published(document),
                local_id,
                answer=answer_text,
                by=user.handle,
                at=at,
                via=dsl.AnswerChannel(via.value),
                note=note,
                to=to,
            )
        self.document_service.publish(document, text)
        self._done_by_its_answer(
            project, item, document, blocks, user, at, via=via, session_id=session_id
        )

    def answered_so(
        self,
        document: Document,
        local_id: str,
        user: User,
        answer: str,
        *,
        note: str | None = None,
        to: str | None = None,
    ) -> bool:
        """Whether `answer`, with `note` and `to`, is the answer block
        `local_id` of a done item holds from `user`: a request that reaches
        the record a second time."""
        _, item = self.document_service.owner(document)
        held = _closed_by(item, document, local_id, user)
        return (
            held is not None
            and held.answer is not None
            and (held.answer, held.note, held.to)
            == (_value(answer), _value(note), _value(to))
        )

    def done_action(
        self,
        document: Document,
        local_id: str,
        user: User,
        *,
        via: AnswerChannel = AnswerChannel.APP,
        note: str | None = None,
        session_id: uuid.UUID | None = None,
    ) -> None:
        """Done on action `local_id`, given through `via`, the chat's in the
        brain's Session `session_id` (`answer`): `done` and `by`, with `note`,
        what `user` pasted back (FM §4). An action with options is answered
        with one of them instead. Done on a one-ask item's action is its done
        (DB 163). A Done through the app that a done item's action holds from
        `user` already, with the same `note`, is taken as done and changes
        nothing, ahead of every refusal; the chat's is refused there, as its
        answer is, and on an action that has its `done` in an open item too,
        so that it writes over no Done."""
        project, item = self._closing(document)
        held = _closed_by(item, document, local_id, user)
        if (
            via is AnswerChannel.APP
            and held is not None
            and held.done is not None
            and held.note == _value(note)
        ):
            return
        operation = (
            f"mark action {local_id} of {tree_path(project, document.path)} done"
        )
        _not_archived(project, operation)
        _not_awaiting_read(item, document, operation)
        _a_person(user, operation, "Pilot settles an action in the file")
        _not_done(item, operation)
        blocks = _blocks(item, document)
        block = _block(document, blocks, local_id)
        if block.kind is not dsl.BlockKind.ACTION:
            raise InvalidOperationException(
                operation, f"block {local_id} is a {block.kind}, not an action"
            )
        if block.options:
            raise InvalidOperationException(
                operation, "an action with options is answered with one of them"
            )
        if via is AnswerChannel.CHAT and block.done is not None:
            raise InvalidOperationException(
                operation, f"action {local_id} is done already"
            )
        at = _now()
        with _refusal_as_invalid():
            text = dsl.write_done(
                _published(document),
                local_id,
                by=user.handle,
                at=at,
                via=dsl.AnswerChannel(via.value),
                note=_value(note),
            )
        self.document_service.publish(document, text)
        self._done_by_its_answer(
            project, item, document, blocks, user, at, via=via, session_id=session_id
        )

    def take_offer(
        self, document: Document, local_id: str, note_id: int, user: User
    ) -> Work:
        """`user`'s press of the offer of the Pilot Note `note_id` on action
        `local_id` (F168.7; DB 629): who took it and when, set once, while
        the note stands with an offer, the action has no `done` and its item
        is open; and at that instant the job of Pilot's it places, which names
        the note (`Jobs.offer_taken`; DB 630). The document's text, the
        action's answer and Done, and what is held are untouched: the action
        stays the person's (DB 632). The project's row is held exclusively
        first, as an item's close holds it, since the press places work.

        Raises:
            RecordNotFoundException: the document has no such block, or no
                Pilot Note of the id is on it.
            InvalidOperationException: the project is archived; the item is
                done; the note's offer was taken already, or it was replaced
                or taken off, or offers no work; or the action is done.
        """
        project, item = self._closing(document)
        operation = (
            f"take the offer on {local_id} of {tree_path(project, document.path)}"
        )
        block = self.db.scalars(
            select(Block)
            .where(Block.document_id == document.id, Block.local_id == local_id)
            .execution_options(populate_existing=True)
        ).one_or_none()
        note = self.db.get(PilotNote, note_id, populate_existing=True)
        if block is None or note is None or note.block_id != block.id:
            raise RecordNotFoundException(
                "Pilot Note", f"{document.id}/{local_id}/{note_id}"
            )
        _not_archived(project, operation)
        _not_done(item, operation)
        refusal = self._offer_refusal(note, local_id)
        if refusal is None and block.done_at is not None:
            refusal = f"action {local_id} is done"
        if refusal is not None:
            raise InvalidOperationException(operation, refusal)
        note.offer_taken_at = datetime.now(UTC)
        note.offer_taken_by_user_id = user.id
        self.db.flush()
        self.view_service.timeline_moved(project)
        return self.jobs().offer_taken(project, note)

    def _offer_refusal(self, note: PilotNote, local_id: str) -> str | None:
        """Why the offer of `note`, on block `local_id`, takes no press: taken
        once already, the note no longer standing (DB 625), or no offer in it;
        None while it takes one."""
        if note.offer_taken_at is not None:
            return f"the offer on {local_id} was taken already"
        if self.db.scalar(
            select(
                exists().where(
                    PilotNote.item_id == note.item_id,
                    PilotNote.block_id == note.block_id,
                    PilotNote.id > note.id,
                )
            )
        ):
            return f"Pilot's note on {local_id} was replaced"
        if note.withdrawn_at is not None:
            return f"Pilot's note on {local_id} was taken off"
        if note.offer is None:
            return f"Pilot's note on {local_id} offers no work"
        return None

    def done(
        self,
        item: Item,
        user: User,
        *,
        via: AnswerChannel = AnswerChannel.APP,
        session_id: uuid.UUID | None = None,
    ) -> None:
        """Done on a document (F32.5), given through `via`, the chat's in the
        brain's Session `session_id` (`answer`): first every
        unanswered block that has a recommendation answered with it, `user`'s,
        `via: recommended`; then a `done` Document Version of the published
        text and the item's mark. Refused while a block has neither, a claimed
        action not yet done among them (DB 154); a block Pilot's standing
        note differs on has no recommendation (DB 628). Pilot's Done is on a document
        it settled whole, every block answered (decision 42), and on a
        registered document of one block, which takes its block's kind, once
        that block is answered, deferred, or claimed and done. Done through
        the app on a document `user`'s own Done closed is taken as done and
        changes nothing, ahead of every refusal."""
        if self.references.form(self.db, item.kind_code) != PROSE:
            raise InvalidOperationException(
                f"mark item {item.id} done",
                f"a {item.kind_code} item is not done by Done",
            )
        document = self.db.get_one(Document, item.id)
        project, _ = self._closing(document)
        if via is AnswerChannel.APP and _marked_by(item, user, DOCUMENT):
            return
        operation = f"mark {tree_path(project, document.path)} done"
        _not_archived(project, operation)
        _not_awaiting_read(item, document, operation)
        blocks = _blocks(item, document)
        pilots = user.kind_code is UserKind.AGENT
        one_block = document.source_path is not None and len(blocks) == 1
        if item.kind_code != DOCUMENT and not (pilots and one_block):
            raise InvalidOperationException(
                operation, f"a {item.kind_code} item is not done by Done"
            )
        _not_done(item, operation)
        if pilots:
            cause = SETTLED
            unready = [block for block in blocks if not block.answered]
            refusal = (
                "Pilot marks done only a document it settled whole, and these"
                " blocks are unanswered: " + ", ".join(b.local_id for b in unready)
            )
        else:
            cause = MARKED
            differing = self._differing(item, blocks)
            unready = [
                block
                for block in blocks
                if not block.answered
                and (block.local_id in differing or dsl.recommendation(block) is None)
            ]
            noted = [block.local_id for block in unready if block.local_id in differing]
            refusal = (
                "these blocks have neither an answer nor a recommendation: "
                + ", ".join(block.local_id for block in unready)
                + (
                    f" (Pilot's note on {', '.join(noted)} suggests another answer"
                    " than its recommendation)"
                    if noted
                    else ""
                )
            )
        if unready:
            raise InvalidOperationException(operation, refusal)
        at = _now()
        if cause == MARKED:
            text = dsl.write_recommended(_published(document), by=user.handle, at=at)
            if text != document.published_text:
                self.document_service.publish(document, text)
        self.document_service.cut_version(document, VersionCause.DONE)
        self._mark(
            project, item, document, cause, user, at, via=via, session_id=session_id
        )

    def _differing(self, item: Item, blocks: Sequence[dsl.Block]) -> set[str]:
        """The local ids of `blocks`, the published text's of `item`, that
        Pilot's standing note differs on (DB 628)."""
        notes = {
            standing.block: standing.note
            for standing in standing_notes(self.db, [item.id]).get(item.id, [])
        }
        return {
            block.local_id
            for block in blocks
            if (note := notes.get(block.local_id)) is not None and differs(note, block)
        }

    def read(
        self, item: Item, user: User, *, via: AnswerChannel = AnswerChannel.APP
    ) -> None:
        """Read on a notice, given through `via`: the item's mark, the text
        untouched; on a debrief's notice, which has no text, a person's alone
        (`_read_debrief_notice`). Read through the app on a notice `user`'s
        own Read closed is taken as done and changes nothing, ahead of every
        refusal."""
        if item.kind_code == DEBRIEF_NOTICE:
            self._read_debrief_notice(item, user, via)
        else:
            self._mark_by_kind(item, user, NOTICE, "Read", via, None)

    def _read_debrief_notice(self, item: Item, user: User, via: AnswerChannel) -> None:
        """A member's Read of a debrief's notice (DB 613): done `marked` by
        `user`, its Undo as `marked` offers it. Its project's row is held
        exclusively first, as every close holds it (`_closing`), then its own
        row, where a document's would be. No Session added it, so no job
        follows its Read and no Session consumes it."""
        project = self.db.scalars(
            select(Project)
            .where(Project.id == item.project_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        ).one()
        item = self.db.get_one(
            Item, item.id, with_for_update=True, populate_existing=True
        )
        if via is AnswerChannel.APP and _marked_by(item, user, DEBRIEF_NOTICE):
            return
        operation = f"mark item {item.id} Read"
        _not_archived(project, operation)
        _a_person(
            user, operation, "Pilot reads a debrief's notice only on a member's word"
        )
        _not_done(item, operation)
        item.done_at = _now()
        item.done_cause_code = MARKED
        item.done_by_user_id = user.id
        self.view_service.timeline_moved(project)

    def reviewed(
        self,
        item: Item,
        user: User,
        *,
        via: AnswerChannel = AnswerChannel.APP,
        session_id: uuid.UUID | None = None,
    ) -> None:
        """Reviewed on a review, given through `via`, the chat's in the
        brain's Session `session_id` (`answer`): the item's mark, the text
        untouched; one sent again is taken as a Read is."""
        self._mark_by_kind(item, user, REVIEW, "Reviewed", via, session_id)

    def done_by_its_save(
        self,
        project: Project,
        item: Item,
        document: Document,
        before: str,
        session: AgentSession | None,
    ) -> None:
        """An agent's save of `item`, an item of Pilot's own (`pilots_own`),
        merged and published under the project's row and the document's, its
        published text before the save `before`, credited to `session`, none
        for a save no Session's: where the save wrote the `done` of its last
        open block, a `done` Document Version of the published text and the
        item done at the save by Pilot, its Done Cause `settled` (DB 163), and
        no job after it; consumed on the spot by `session`, so that it offers
        no Undo (D226), as a Wait Pilot marks. A save no Session's took nothing,
        and the item keeps its Undo. An item done already, or of an archived
        project (D012), stays as it is."""
        if item.done_at is not None or project.archived:
            return
        if not _wrote_last_done(before, _published(document)):
            return
        pilot = self.db.scalars(
            select(User).where(User.kind_code == UserKind.AGENT)
        ).one()
        self.document_service.cut_version(document, VersionCause.DONE)
        at = _now()
        self._mark(project, item, document, SETTLED, pilot, at)
        if session is not None:
            _consume(item, session.id, at)

    def _mark_by_kind(
        self,
        item: Item,
        user: User,
        kind: str,
        mark: str,
        via: AnswerChannel,
        session_id: uuid.UUID | None,
    ) -> None:
        if self.references.form(self.db, item.kind_code) != PROSE:
            raise InvalidOperationException(
                f"mark item {item.id} {mark}",
                f"a {item.kind_code} item is not marked {mark}",
            )
        document = self.db.get_one(Document, item.id)
        project, _ = self._closing(document)
        if via is AnswerChannel.APP and _marked_by(item, user, kind):
            return
        operation = f"mark {tree_path(project, document.path)} {mark}"
        _not_archived(project, operation)
        _not_awaiting_read(item, document, operation)
        _a_person(user, operation, "Pilot marks done only a document it settled whole")
        if item.kind_code != kind:
            raise InvalidOperationException(
                operation, f"a {item.kind_code} item is not marked {mark}"
            )
        _not_done(item, operation)
        self._mark(
            project,
            item,
            document,
            MARKED,
            user,
            _now(),
            via=via,
            session_id=session_id,
        )


def _wrote_last_done(before: str, after: str) -> bool:
    """Whether `after`, the text a save of `before` published, has every
    block answered and the `done` of a block open in `before`: the save wrote
    its last open block's `done`."""
    open_before = {
        block.local_id for block in dsl.parse(before).blocks if not block.answered
    }
    blocks = dsl.parse(after).blocks
    return all(block.answered for block in blocks) and any(
        block.done is not None and block.local_id in open_before for block in blocks
    )


def _closed_by(
    item: Item | None, document: Document, local_id: str, user: User
) -> dsl.Block | None:
    """Block `local_id` of a done item as the person `user` closed it; none
    where the item is open, or has no such block, or another closed it, or
    `user` is Pilot, whose closes are the file's."""
    if item is None or item.done_at is None or user.kind_code is UserKind.AGENT:
        return None
    return next(
        (
            block
            for block in _blocks(item, document)
            if block.local_id == local_id and block.by == user.handle
        ),
        None,
    )


def _marked_by(item: Item, user: User, kind: str) -> bool:
    """Whether the item is of `kind` and done by `user`'s own mark."""
    return (
        item.kind_code == kind
        and item.done_cause_code == MARKED
        and item.done_by_user_id == user.id
    )
