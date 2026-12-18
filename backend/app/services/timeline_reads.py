"""A timeline's first layer: what its items show beyond their own rows,
each read once for them all: the people they name, where in a chat a
block's answer was recorded, the work items Pilot's claims are given to,
what Pilot does on its documents, when a document last came to a person
and was edited, the attachments, the titles of the jobs, the debriefs a
notice carries, the text Done fixed and an item's Done; and the reader
that draws a document's parts from what was read (`TimelineService`)."""

import uuid
from collections.abc import Callable, Collection, Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime
from functools import partial
from pathlib import PurePosixPath
from typing import cast

import pilot_dsl as dsl
from sqlalchemy import and_, func, or_, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session

from app.engine.claims import standing
from app.engine.debriefs import stage_times
from app.engine.permalinks import attachment_link_path, block_path
from app.engine.pilot_notes import StandingNote, differs
from app.engine.record import RecordService
from app.engine.record_close import MARKED, SETTLED
from app.engine.references import Reason, References
from app.models import (
    Attachment,
    Block,
    Chat,
    ClaimAssignment,
    Document,
    DocumentVersion,
    Effect,
    Item,
    ItemAttachment,
    PilotNote,
    PlanTask,
    Project,
    Turn,
    User,
    Work,
)
from app.models.reference import AnswerChannel, BlockKind, EffectKind, VersionCause
from app.schemas.timeline import CarriedDebriefSchema
from app.schemas.timeline_parts import (
    AttachmentSchema,
    BlockPartSchema,
    BlockSchema,
    BodyPartSchema,
    CancelSchema,
    ChatPlaceSchema,
    ClaimSchema,
    ConfirmationReasonSchema,
    DeferralSchema,
    DocumentLinkSchema,
    DoneCauseCode,
    DoneSchema,
    HoldSchema,
    OptionSchema,
    PilotNoteSchema,
    PilotsWorkSchema,
    ProsePartSchema,
    SectionSchema,
    TakenBackSchema,
    UserSchema,
    WorkLinkSchema,
)
from app.services.controller_outage import ControllerOutage
from app.services.session_record_service import read_records
from app.services.session_use import SessionUses
from app.services.start_gate import WorkSlots
from app.services.step_estimate import StepEstimates
from app.services.timeline_status import _user_schema
from app.services.usage_halts import UsageHalts
from app.services.wait_service import WaitService
from app.services.working_on import (
    TakenBack,
    cancels,
    holds,
    pilots_work,
    runs_documents,
)
from app.services.working_on_reading import Reading


class ReadsLayer:
    """Reads what a timeline's items name, once for them all."""

    def __init__(
        self,
        db: Session,
        record_service: RecordService,
        controller_outage: ControllerOutage,
        work_slots: WorkSlots,
        usage_halts: UsageHalts,
        wait_service: WaitService,
        references: References,
        step_estimates: StepEstimates,
        session_uses: SessionUses,
        base_url: str,
    ) -> None:
        self.db = db
        self.base_url = base_url
        self.record_service = record_service
        self.controller_outage = controller_outage
        self.work_slots = work_slots
        self.usage_halts = usage_halts
        self.wait_service = wait_service
        self.references = references
        self.step_estimates = step_estimates
        self.session_uses = session_uses

    def _carried(
        self, project: Project, notice_ids: Collection[uuid.UUID]
    ) -> dict[uuid.UUID, list[CarriedDebriefSchema]]:
        """The work items each of `project`'s debrief's notices `notice_ids`
        carries, in their order on the timeline, as they stand now, each with
        the time its stage took and Pilot's lines on its debrief (DB 612,
        637)."""
        if not notice_ids:
            return {}
        rows = self.db.execute(
            select(
                Work.debrief_notice_id,
                Item.id,
                Item.title,
                Item.done_at,
                Work.debrief,
                Work.debrief_notable,
            )
            .join(Item, Item.id == Work.id)
            .where(
                Work.project_id == project.id,
                Work.debrief_notice_id.in_(list(notice_ids)),
            )
            .order_by(Item.seq)
        ).all()
        times = stage_times(self.db, [row.id for row in rows])
        carried: dict[uuid.UUID, list[CarriedDebriefSchema]] = {}
        for notice_id, item_id, title, done_at, debrief, notable in rows:
            # Each row is a carried Work's, done with its debrief (DB 609), of
            # an Item that has the title it was placed with.
            assert notice_id is not None and title is not None
            assert done_at is not None and debrief is not None
            carried.setdefault(notice_id, []).append(
                CarriedDebriefSchema(
                    id=item_id,
                    title=title,
                    ended_at=done_at,
                    debrief=debrief,
                    stage_time=times[item_id],
                    notable=notable,
                )
            )
        return carried

    def _titles(self, item_ids: Collection[uuid.UUID]) -> dict[uuid.UUID, str]:
        """The titles of the work items `item_ids`, each of which has one."""
        titles: dict[uuid.UUID, str] = {}
        if not item_ids:
            return titles
        for item_id, title in self.db.execute(
            select(Item.id, Item.title).where(Item.id.in_(list(item_ids)))
        ):
            assert title is not None
            titles[item_id] = title
        return titles

    def _fixed_at_done(self, item: Item) -> str | None:
        """The text Done fixed of an item it marked done (F13.3), from its
        latest `done` Version; none for an open item and one done otherwise.
        Undo cuts no Version, so the cause tells a Done in force from one
        undone before the item was closed another way (`finished`)."""
        if item.done_cause_code not in (MARKED, SETTLED):
            return None
        return self.db.scalars(
            select(DocumentVersion.text)
            .where(
                DocumentVersion.document_id == item.id,
                DocumentVersion.cause_code == VersionCause.DONE,
            )
            .order_by(DocumentVersion.number.desc())
            .limit(1)
        ).first()

    def _reader(
        self,
        project: Project,
        users: dict[uuid.UUID | str, User],
        places: dict[tuple[uuid.UUID, str], ChatPlaceSchema],
        claims: dict[tuple[uuid.UUID, str], WorkLinkSchema],
        asked: frozenset[tuple[uuid.UUID, str]],
        pilots: "_Pilots",
        notes: dict[tuple[uuid.UUID, str], StandingNote],
        documents: dict[uuid.UUID, "_DocumentLink"],
    ) -> "_Reader":
        return _Reader(
            users=users,
            places=places,
            claims=claims,
            asked=asked,
            pilots=pilots,
            notes=notes,
            documents=documents,
            tasks=dict(
                self.db.execute(
                    select(PlanTask.task_id, PlanTask.title).where(
                        PlanTask.project_id == project.id
                    )
                ).all()
            ),
            reason=partial(self.references.reason, self.db),
        )

    def _chat_places(
        self, bodies: Mapping[uuid.UUID, Iterable[dsl.Prose | dsl.Block]]
    ) -> dict[tuple[uuid.UUID, str], ChatPlaceSchema]:
        """Where in a chat each block of `bodies`, by its document's id, had
        its answer recorded, keyed by the document's id and its local id
        (F42.3): the `server` record placing the latest `answered` Effect on
        it. A block whose answer's channel is not chat is left out, as is one
        whose latest such Effect's call ran in a session no chat is, a job's."""
        answered = {
            (document_id, part.local_id)
            for document_id, parts in bodies.items()
            for part in parts
            if isinstance(part, dsl.Block) and part.via == AnswerChannel.CHAT
        }
        if not answered:
            return {}
        placed = [
            row
            for row in self.db.execute(
                select(
                    Block.document_id,
                    Block.local_id,
                    Effect.record_id,
                    Chat.id.label("chat_id"),
                )
                .join(Effect, Effect.block_id == Block.id)
                .join(Turn, Turn.id == Effect.turn_id)
                .outerjoin(Chat, Chat.id == Turn.session_id)
                .where(
                    Block.document_id.in_({key[0] for key in answered}),
                    Effect.kind_code == EffectKind.ANSWERED,
                )
                .ext(distinct_on(Block.id))
                .order_by(Block.id, Effect.id.desc())
            )
            if row.chat_id is not None and (row.document_id, row.local_id) in answered
        ]
        # An Effect's record is a `server` record of its Turn's Session (DB 216).
        records: dict[uuid.UUID, set[int]] = {}
        for row in placed:
            records.setdefault(row.chat_id, set()).add(row.record_id)
        seqs = {
            stored.record.id: stored.record.seq
            for chat_id, ids in records.items()
            for stored in read_records(self.db, chat_id, ids=ids, limit=len(ids))
        }
        return {
            (row.document_id, row.local_id): ChatPlaceSchema(
                chat=row.chat_id, seq=seqs[row.record_id]
            )
            for row in placed
        }

    def _claims(
        self, bodies: Mapping[uuid.UUID, Iterable[dsl.Prose | dsl.Block]]
    ) -> dict[tuple[uuid.UUID, str], WorkLinkSchema]:
        """The work item each action of `bodies` that Pilot claimed and has
        not done is given to, by its standing Claim Assignment (DB 260),
        keyed by its document's id and its local id; a claim no work item is
        named for is left out."""
        claims = {
            (document_id, part.local_id)
            for document_id, parts in bodies.items()
            for part in parts
            if isinstance(part, dsl.Block) and part.claimed
        }
        if not claims:
            return {}
        latest = (
            standing()
            .where(
                ClaimAssignment.block_id.in_(
                    select(Block.id).where(
                        Block.document_id.in_({key[0] for key in claims})
                    )
                )
            )
            .subquery()
        )
        given: dict[tuple[uuid.UUID, str], WorkLinkSchema] = {}
        for document_id, local_id, work_id, title in self.db.execute(
            select(
                Block.document_id, Block.local_id, ClaimAssignment.work_id, Item.title
            )
            .join(ClaimAssignment, ClaimAssignment.block_id == Block.id)
            .join(
                latest,
                and_(
                    latest.c.block_id == ClaimAssignment.block_id,
                    latest.c.work_id == ClaimAssignment.work_id,
                ),
            )
            .join(Item, Item.id == ClaimAssignment.work_id)
        ):
            # A work item is born titled (DB decision 50).
            assert title is not None
            if (document_id, local_id) in claims:
                given[(document_id, local_id)] = WorkLinkSchema(id=work_id, title=title)
        return given

    def _pilots(
        self,
        working_on: Reading,
        document_ids: list[uuid.UUID],
        body_ids: list[uuid.UUID],
    ) -> "_Pilots":
        """What Pilot does on each of the documents `document_ids` that is
        Pilot's (`_pilots_work`), and on the held blocks of those of
        `body_ids`, and the Cancel each of `document_ids` offers, as
        `working_on` reads them."""
        items = self._pilots_work(working_on, document_ids)
        reading = holds(working_on, body_ids)
        offered = {
            item_id: cancel
            for item_id, cancel in cancels(working_on, document_ids).items()
            if cancel.offered
        }
        taken = [each for cancel in offered.values() for each in cancel.takes_back]
        closed = runs_documents(self.db, {cancel.run_id for cancel in offered.values()})
        named = set(reading.held) | reading.undone | {each.block_id for each in taken}
        blocks = (
            {
                block_id: (document_id, local_id)
                for block_id, document_id, local_id in self.db.execute(
                    select(Block.id, Block.document_id, Block.local_id).where(
                        Block.id.in_(named)
                    )
                )
            }
            if named
            else {}
        )
        linked = self._linked(
            {hold.work_id for hold in reading.held.values()}
            | {hold.asked_in for hold in reading.held.values() if hold.asked_in}
            | {each.document_id for each in taken}
            | {each for documents in closed.values() for each in documents}
        )
        sections: dict[tuple[uuid.UUID, str], dsl.Block] = {}
        taken_documents = {each.document_id for each in taken}
        for document_id, text in (
            self.db.execute(
                select(Document.id, Document.published_text).where(
                    Document.id.in_(taken_documents)
                )
            )
            if taken_documents
            else ()
        ):
            # A held block is of a registered document read, or of an item of
            # Pilot's own, born published (DB 261, 293).
            assert text is not None
            for block in dsl.parse(text).blocks:
                sections[(document_id, block.local_id)] = block

        def taken_back(each: TakenBack) -> TakenBackSchema:
            block = sections[blocks[each.block_id]]
            return TakenBackSchema(
                document=linked.link(each.document_id),
                block=block.local_id,
                heading=None if block.section is None else block.section.heading,
                kind=BlockKind(block.kind.value),
                research=each.research,
            )

        return _Pilots(
            items=items,
            held={
                blocks[block_id]: HoldSchema(
                    doing=hold.doing,
                    work=linked.work(hold.work_id),
                    pulse=hold.pulse,
                    asked_in=linked.document(hold.asked_in),
                )
                for block_id, hold in reading.held.items()
            },
            undone=frozenset(blocks[block_id] for block_id in reading.undone),
            cancels={
                item_id: CancelSchema(
                    takes_back=[taken_back(each) for each in cancel.takes_back],
                    also_closes=[
                        linked.link(each)
                        for each in closed[cancel.run_id]
                        if each != item_id
                    ],
                )
                for item_id, cancel in offered.items()
            },
        )

    def _pilots_work(
        self, working_on: Reading, item_ids: Collection[uuid.UUID]
    ) -> dict[uuid.UUID, PilotsWorkSchema]:
        """What Pilot does on each of the items `item_ids` that is Pilot's
        (F13.7; DB 296), by its id, as `working_on` reads it; an item that
        is the person's is left out. The one read of it, a timeline's
        entries' and the index's of its items alike."""
        doing = pilots_work(working_on, item_ids)
        linked = self._linked(
            {each.work_id for each in doing.values() if each.work_id}
            | {each.asked_in for each in doing.values() if each.asked_in}
        )
        return {
            item_id: PilotsWorkSchema(
                doing=each.doing,
                work=None if each.work_id is None else linked.work(each.work_id),
                pulse=each.pulse,
                asked_in=linked.document(each.asked_in),
            )
            for item_id, each in doing.items()
        }

    def _linked(self, item_ids: Collection[uuid.UUID]) -> "_Linked":
        """The items `item_ids` as what Pilot does links them."""
        if not item_ids:
            return _Linked({})
        return _Linked(
            {
                item_id: (title, source_path)
                for item_id, title, source_path in self.db.execute(
                    select(Item.id, Item.title, Document.source_path)
                    .outerjoin(Document, Document.id == Item.id)
                    .where(Item.id.in_(item_ids))
                )
            }
        )

    def _handed(
        self, document_ids: list[uuid.UUID]
    ) -> dict[uuid.UUID, datetime | None]:
        """When each of the documents `document_ids` last came to a person:
        the latest `handed_at` among its blocks, none where none has one."""
        if not document_ids:
            return {}
        return dict(
            self.db.execute(
                select(Block.document_id, func.max(Block.handed_at))
                .where(Block.document_id.in_(document_ids))
                .group_by(Block.document_id)
            ).all()
        )

    def _edited(self, document_ids: list[uuid.UUID]) -> dict[uuid.UUID, datetime]:
        """Each document's *Edited <time>* (F28.7, the planning's ruling): the
        time of its latest `turn` Version where a Version before it holds
        text as drawn, the first text it was shown with. A document with
        none is left out."""
        if not document_ids:
            return {}
        latest = {
            row.document_id: row
            for row in self.db.execute(
                select(
                    DocumentVersion.document_id,
                    DocumentVersion.number,
                    DocumentVersion.created_at,
                )
                .where(
                    DocumentVersion.document_id.in_(document_ids),
                    DocumentVersion.cause_code == VersionCause.TURN,
                )
                .ext(distinct_on(DocumentVersion.document_id))
                .order_by(DocumentVersion.document_id, DocumentVersion.number.desc())
            )
        }
        edited: dict[uuid.UUID, datetime] = {}
        number = 1
        pending = {key for key, turn in latest.items() if number < turn.number}
        while pending:
            for document_id, text in self.db.execute(
                select(DocumentVersion.document_id, DocumentVersion.text).where(
                    DocumentVersion.document_id.in_(pending),
                    DocumentVersion.number == number,
                )
            ):
                if dsl.body(text):
                    edited[document_id] = latest[document_id].created_at
                    pending.discard(document_id)
            number += 1
            pending = {key for key in pending if number < latest[key].number}
        return edited

    def _attachments(
        self, item_ids: list[uuid.UUID], base: str
    ) -> dict[uuid.UUID, list[AttachmentSchema]]:
        """The attachments hung on each item, in their order, their links
        under the project's link `base`; an item with none is left out."""
        hung: dict[uuid.UUID, list[AttachmentSchema]] = {}
        for item_id, attachment in self.db.execute(
            select(ItemAttachment.item_id, Attachment)
            .join(Attachment, Attachment.id == ItemAttachment.attachment_id)
            .where(ItemAttachment.item_id.in_(item_ids))
            .order_by(ItemAttachment.item_id, ItemAttachment.position)
        ):
            hung.setdefault(item_id, []).append(_attachment(attachment, base))
        return hung

    def _done(self, item: Item, reader: "_Reader") -> DoneSchema | None:
        if item.done_at is None:
            return None
        return DoneSchema(
            at=item.done_at,
            cause=cast(DoneCauseCode, item.done_cause_code),
            by=reader.user(item.done_by_user_id),
            undo=self.record_service.offers_undo(item),
        )

    def _users(
        self, user_ids: set[uuid.UUID], handles: set[str]
    ) -> dict[uuid.UUID | str, User]:
        """The users by id and by handle."""
        found: dict[uuid.UUID | str, User] = {}
        if not user_ids and not handles:
            return found
        for user in self.db.scalars(
            select(User).where(or_(User.id.in_(user_ids), User.handle.in_(handles)))
        ):
            found[user.id] = user
            found[user.handle] = user
        return found


@dataclass(frozen=True)
class _Pilots:
    """What Pilot does on a timeline's items, as the reading reads it: on
    each item that is Pilot's by its id, and on each held block and each
    claim handed back undone by its document's id and its local id; and the
    Cancels offered."""

    items: dict[uuid.UUID, PilotsWorkSchema]
    held: dict[tuple[uuid.UUID, str], HoldSchema]
    undone: frozenset[tuple[uuid.UUID, str]]
    cancels: dict[uuid.UUID, CancelSchema]
    """The Cancel each open registered document of a run offers, by its
    id."""


@dataclass(frozen=True)
class _Linked:
    """The items what Pilot does links, each by its title and its
    document's source path, by its id."""

    titles: Mapping[uuid.UUID, tuple[str | None, str | None]]

    def work(self, work_id: uuid.UUID) -> WorkLinkSchema:
        title, _ = self.titles[work_id]
        # A work item is born titled (DB decision 50).
        assert title is not None
        return WorkLinkSchema(id=work_id, title=title)

    def link(self, item_id: uuid.UUID) -> DocumentLinkSchema:
        title, source_path = self.titles[item_id]
        if title is None:
            # An untitled document is a registered one, named by its file
            # (F35): `asked_in` names a registered document alone
            # (`working_on`), a Cancel closes registered documents alone
            # (DB 298), and a claim's other document, an item of Pilot's
            # own, is born titled and saved titled (`dsl.validate`).
            assert source_path is not None
            title = PurePosixPath(source_path).name
        return DocumentLinkSchema(id=item_id, title=title)

    def document(self, item_id: uuid.UUID | None) -> DocumentLinkSchema | None:
        return None if item_id is None else self.link(item_id)


@dataclass(frozen=True)
class _DocumentLink:
    """A document's link, its item's or the draft's, and the title its
    blocks' links take where they have no heading (DB 697)."""

    link: str
    title: str

    def block_link(self, local_id: str, heading: str | None) -> str:
        """The link of the document's block `local_id`, its slug its own
        section's `heading`, else the document's title."""
        return block_path(self.link, local_id, heading or self.title)


@dataclass(frozen=True)
class _Reader:
    """What a timeline's items name, read once for them all."""

    users: dict[uuid.UUID | str, User]
    places: dict[tuple[uuid.UUID, str], ChatPlaceSchema]
    claims: dict[tuple[uuid.UUID, str], WorkLinkSchema]
    asked: frozenset[tuple[uuid.UUID, str]]
    pilots: _Pilots
    notes: dict[tuple[uuid.UUID, str], StandingNote]
    """Pilot's note standing on each block, by its document's id and its
    local id."""
    tasks: dict[str, str]
    reason: Callable[[str], Reason]
    documents: dict[uuid.UUID, "_DocumentLink"]
    """The link of each document whose blocks have links, by its id."""

    def user(self, key: uuid.UUID | str | None) -> UserSchema | None:
        if key is None:
            return None
        return _user_schema(self.users[key])

    def part(
        self, document_id: uuid.UUID, part: dsl.Prose | dsl.Block
    ) -> BodyPartSchema:
        """A part of the document `document_id`'s text."""
        if isinstance(part, dsl.Prose):
            return ProsePartSchema(
                type="prose", markdown=part.markdown, section=part.section
            )
        return BlockPartSchema(type="block", block=self._block(document_id, part))

    def _note(self, document_id: uuid.UUID, block: dsl.Block) -> PilotNoteSchema | None:
        standing = self.notes.get((document_id, block.local_id))
        if standing is None:
            return None
        return _pilots_note(
            standing.note,
            differs=differs(standing.note, block),
            handed_at=standing.handed_at,
        )

    def _block(self, document_id: uuid.UUID, block: dsl.Block) -> BlockSchema:
        because = None if block.because is None else self.reason(block.because)
        heading = None if block.section is None else block.section.heading
        document = self.documents.get(document_id)
        return BlockSchema(
            id=block.local_id,
            link=(
                None
                if document is None
                else document.block_link(block.local_id, heading)
            ),
            kind=BlockKind(block.kind.value),
            confirmation=block.confirmation,
            because=(
                None
                if because is None
                else ConfirmationReasonSchema(
                    code=because.code,
                    name=because.name,
                    description=because.description,
                    asks_under_autopilot=because.asks_under_autopilot,
                )
            ),
            proposal=block.proposal,
            default=block.default,
            check=block.check,
            options=[
                OptionSchema(
                    label=option.label,
                    text=option.text,
                    recommended=option.recommended,
                )
                for option in block.options
            ],
            answer=block.answer,
            by=self.user(block.by),
            at=block.at,
            note=block.note,
            via=None if block.via is None else AnswerChannel(block.via),
            in_chat=self.places.get((document_id, block.local_id)),
            done=block.done,
            claim=(
                ClaimSchema(
                    work=self.claims.get((document_id, block.local_id)),
                    undone=(document_id, block.local_id) in self.pilots.undone,
                )
                if block.claimed
                else None
            ),
            held=self.pilots.held.get((document_id, block.local_id)),
            deferral=(
                DeferralSchema(
                    to=block.to,
                    title=None if block.to == dsl.PLAN else self.tasks[block.to],
                )
                if block.answer == dsl.DEFERRED and block.to is not None
                else None
            ),
            writer_asked=(document_id, block.local_id) in self.asked,
            pilots_note=self._note(document_id, block),
            section=(
                None
                if block.section is None
                else SectionSchema(heading=block.section.heading)
            ),
        )


def _pilots_note(
    note: PilotNote, *, differs: bool, handed_at: datetime | None
) -> PilotNoteSchema:
    """`note` as the page reads it, its place last handed to a person at
    `handed_at`."""
    return PilotNoteSchema(
        id=note.id,
        text=note.text,
        suggested_answer=note.suggested_answer,
        suggested_note=note.suggested_note,
        offer=note.offer,
        offer_taken=note.offer_taken_at is not None,
        differs=differs,
        late=handed_at is not None and note.created_at > handed_at,
        at=note.created_at,
    )


def _attachment(attachment: Attachment, base: str) -> AttachmentSchema:
    """An attachment, its link under its project's link `base`."""
    return AttachmentSchema(
        id=attachment.id,
        link=f"{base}/{attachment_link_path(attachment.batch, attachment.filename)}",
        title=attachment.title,
        filename=attachment.filename,
        content_type=attachment.content_type,
        size=attachment.size,
        batch=attachment.batch,
        copied_at=attachment.copied_at,
        source=(
            None
            if attachment.source_path is None
            else f"{attachment.source_environment_id}:{attachment.source_path}"
        ),
    )
