"""A project's timeline as a screen draws it (F8, F12, F13, F18, F31, F78); a
document read on its own, an item's, as it was done (F13.3), the project's
draft, its handbook or its journal (F37.4, F129.4, F169.4); a done work item's debrief (F26.9,
F26.10); and the items waiting on a person, which a tab's badge counts (F1.4,
F94.5)."""

import uuid
from collections.abc import Collection, Iterable
from dataclasses import dataclass
from datetime import datetime
from itertools import groupby
from operator import attrgetter
from pathlib import PurePosixPath
from typing import cast

import pilot_dsl as dsl
from sqlalchemy import exists, func, select
from sqlalchemy.orm import Session

from app.engine.documents import ARCHIVE_QUESTION, OPENING, awaiting_read, awaits_read
from app.engine.paths import tree_path
from app.engine.permalinks import ROLE_PATHS, UNTITLED, item_path, project_link
from app.engine.pilot_notes import StandingAlert, standing_alerts, standing_notes
from app.engine.record_close import TURN_ENDED, close_starts_work
from app.engine.record_work_items import DEBRIEF_NOTICE
from app.exceptions import RecordNotFoundException
from app.models import (
    Attachment,
    Block,
    DebriefEntry,
    Document,
    Item,
    ItemAttachment,
    ItemKind,
    Project,
    ProjectTransition,
    SaveError,
    User,
    Wait,
    Work,
    WriterQuestion,
)
from app.models.reference import (
    DocumentRole,
    ErrorKind,
    ProjectState,
    TransitionKind,
    UserKind,
    WorkTrigger,
)
from app.schemas.timeline import (
    CardTransitionSchema,
    ClarificationSchema,
    DebriefEntrySchema,
    DebriefSchema,
    DebriefSectionSchema,
    ItemDocumentSchema,
    ItemForm,
    ItemKindCode,
    ProjectDocumentSchema,
    TimelineItemSchema,
    TimelineSchema,
    WaitFiringSchema,
    WaitRequestSchema,
    WaitSchema,
    WriterQuestionSchema,
)
from app.schemas.timeline_parts import (
    AwaitedAskSchema,
    PilotsWorkSchema,
    SendAlertSchema,
    StepSchema,
)
from app.schemas.timeline_work import JobSchema, WorkSchema
from app.services.clarification_service import Clarification, on_documents
from app.services.conversation_timeline import on_timeline
from app.services.timeline_reads import (
    ReadsLayer,
    _attachment,
    _DocumentLink,
    _Pilots,
    _pilots_note,
    _Reader,
)
from app.services.timeline_status import WAIT, WORK, Badge, waiting_on, work_status
from app.services.wait_service import REQUESTS, ShownFiring
from app.services.working_on import jobs_on
from app.services.working_on_reading import Reading

_WORDS_A_MINUTE = 230
"""The reading speed of a review's "N min read" (F25.1)."""


def debrief_sections(entries: Iterable[DebriefEntry]) -> list[DebriefSectionSchema]:
    """The full debrief's sections, derived from `entries` in their order
    (F26.10; DB 326): each run of consecutive entries of one section's name,
    by that name, with the number of distinct rounds in it and the sum of its
    entries' times; the same name further on starts a section of its own."""
    sections: list[DebriefSectionSchema] = []
    for name, run in groupby(entries, key=attrgetter("section")):
        section = list(run)
        sections.append(
            DebriefSectionSchema(
                name=name,
                rounds=len({entry.round for entry in section}),
                duration=sum(entry.duration for entry in section),
                entries=[
                    DebriefEntrySchema.model_validate(entry, from_attributes=True)
                    for entry in section
                ],
            )
        )
    return sections


def writer_asked(
    db: Session, document_ids: Collection[uuid.UUID]
) -> dict[uuid.UUID, list[str]]:
    """The local ids of the blocks each of the documents' writer is asked
    about (DB Writer Question), in their order in it; a document whose writer
    is asked nothing is left out."""
    asked: dict[uuid.UUID, list[str]] = {}
    if not document_ids:
        return asked
    for document_id, local_id in db.execute(
        select(Block.document_id, Block.local_id)
        .join(WriterQuestion, WriterQuestion.block_id == Block.id)
        .where(Block.document_id.in_(document_ids))
        .order_by(Block.document_id, Block.position)
    ):
        asked.setdefault(document_id, []).append(local_id)
    return asked


@dataclass(frozen=True)
class ItemMarks:
    """What an item's entry on the timeline says of it that its row of
    `timeline.json` does not, read as the entry reads it."""

    link: str
    """The item's full link."""
    folded: bool
    awaiting_read: bool
    pilots_work: PilotsWorkSchema | None


class TimelineService(ReadsLayer):
    def badges(
        self, person: User | None, project_ids: Iterable[uuid.UUID], reading: Reading
    ) -> dict[uuid.UUID, Badge]:
        """Each project's badge for `person` (F1.4), Pilot's items as
        `reading` reads them, with the ones folded among them (F12.3); a
        project nothing waits on is left out."""
        rows = self.db.execute(
            select(
                Item.project_id,
                func.count().label("waiting"),
                func.bool_or(Item.urgent).label("urgent"),
                func.count().filter(Item.folded).label("folded"),
            )
            .where(Item.project_id.in_(list(project_ids)), waiting_on(person, reading))
            .group_by(Item.project_id)
        ).all()
        return {
            row.project_id: Badge(row.waiting, row.urgent, row.folded) for row in rows
        }

    def marks(self, project_id: uuid.UUID) -> dict[int, ItemMarks]:
        """Each of the project's items' link, its fold, whether it awaits its
        read and what Pilot's own work does on it, by its `seq`, read from the
        record at this read as its timeline entry reads them (F12.3, F85.1,
        F13.7): false, false and none once it is done. The store's tree holds
        none of them.

        Raises:
            RecordNotFoundException: no project has the id.
        """
        base = project_link(self.base_url, self._project(project_id))
        rows = self.db.execute(
            select(
                Item.id,
                Item.seq,
                Item.title,
                Item.folded,
                Document.id.label("document_id"),
                Document.path,
                awaiting_read().label("awaiting_read"),
            )
            .outerjoin(Document, Document.id == Item.id)
            .where(Item.project_id == project_id)
        ).all()
        doing = self._pilots_work(
            Reading(self.db),
            [row.document_id for row in rows if row.document_id is not None],
        )
        return {
            row.seq: ItemMarks(
                link=f"{base}/{item_path(row.seq, row.title, row.path)}",
                folded=row.folded,
                awaiting_read=row.awaiting_read,
                pilots_work=doing.get(row.id),
            )
            for row in rows
        }

    def work(self, item_id: uuid.UUID) -> WorkSchema:
        """The work item's status, as its line and head show it.

        Raises:
            RecordNotFoundException: no work item has the id.
        """
        work = self.works([item_id]).get(item_id)
        if work is None:
            raise RecordNotFoundException("Work item", str(item_id))
        return work

    def works(self, item_ids: Collection[uuid.UUID]) -> dict[uuid.UUID, WorkSchema]:
        """The status of each work item among `item_ids`, as its line and head
        show it; an item of another kind is left out."""
        return work_status(
            self.db,
            item_ids,
            unreachable=self.controller_outage.holds,
            halts=self.usage_halts,
            slots=self.work_slots,
            estimates=self.step_estimates,
            uses=self.session_uses,
        )

    def timeline(self, project_id: uuid.UUID) -> TimelineSchema:
        """The project's every item in order, as its line and its open form
        show it, its conversations placed among them (F150.24), and the
        attachments hung on none, a draft's (F36.6). A prose item's text is
        the one last published, a held save's never (F78).

        Raises:
            RecordNotFoundException: no project has the id.
        """
        project = self._project(project_id)
        rows = self.db.execute(
            select(Item, Document, ItemKind.form)
            .join(ItemKind, ItemKind.code == Item.kind_code)
            .outerjoin(Document, Document.id == Item.id)
            .where(Item.project_id == project.id)
            .order_by(Item.seq)
        ).all()
        finished_at = self._finished_at(project)
        items = [item for item, _, _ in rows]
        return TimelineSchema(
            finished_at=finished_at,
            archive_question=self._archive_question(project, finished_at, items),
            ready_after=self._ready_after(project),
            items=self._items(
                project,
                [(item, document, form) for item, document, form in rows],
                {
                    item.id: document.published_text
                    for item, document, _ in rows
                    if document is not None
                    and item.kind_code != OPENING
                    and document.published_text is not None
                },
            ),
            conversations=on_timeline(self.db, project.id, items),
            unhung_attachments=[
                _attachment(attachment, project_link(self.base_url, project))
                for attachment in self.db.scalars(
                    select(Attachment)
                    .where(
                        Attachment.project_id == project.id,
                        ~exists().where(ItemAttachment.attachment_id == Attachment.id),
                    )
                    .order_by(Attachment.batch, Attachment.filename)
                )
            ],
        )

    def item_document(self, item_id: uuid.UUID) -> ItemDocumentSchema:
        """The item's document read on its own, as its timeline entry shows
        it, but that an item done by Done, Pilot's included, reads as Done
        fixed it (F13.3): the text of its latest `done` Version. Only Done
        cuts one; an open item, and one done any other way, reads as last
        published. A registered document with no text reads with no body.
        The read carries that text as written, null where it has none.

        Raises:
            RecordNotFoundException: no item has the id, or it has no
                document: work and waits.
        """
        row = self.db.execute(
            select(Item, Document, ItemKind.form)
            .join(ItemKind, ItemKind.code == Item.kind_code)
            .join(Document, Document.id == Item.id)
            .where(Item.id == item_id)
        ).one_or_none()
        if row is None:
            raise RecordNotFoundException("Document of item", str(item_id))
        item, document, form = row
        project = self.db.get_one(Project, item.project_id)
        fixed = self._fixed_at_done(item)
        text = document.published_text if fixed is None else fixed
        if item.kind_code == OPENING:
            text = None
        texts = {} if text is None else {item.id: text}
        (entry,) = self._items(project, [(item, document, form)], texts)
        if fixed is not None:
            parsed = dsl.parse(fixed)
            entry = entry.model_copy(
                update={"title": parsed.title, "summary": parsed.front_matter.summary}
            )
        return ItemDocumentSchema(project_id=project.id, text=text, **dict(entry))

    def debrief(self, item_id: uuid.UUID) -> DebriefSchema:
        """The done work item's debrief, as its Debrief opens it and the full
        debrief shows it (F26.9, F26.10): the stage session's own words, and
        every entry in its section (`debrief_sections`). An open one shows
        none (DB 329).

        Raises:
            RecordNotFoundException: no work item has the id, it is not
                done, or its session gave no debrief.
        """
        debrief = self.db.scalar(
            select(Work.debrief)
            .join(Item, Item.id == Work.id)
            .where(Work.id == item_id, Item.done_at.is_not(None))
        )
        if debrief is None:
            raise RecordNotFoundException("Debrief of work item", str(item_id))
        entries = self.db.scalars(
            select(DebriefEntry)
            .where(DebriefEntry.work_id == item_id)
            .order_by(DebriefEntry.position)
        )
        return DebriefSchema(debrief=debrief, sections=debrief_sections(entries))

    def project_document(
        self, project_id: uuid.UUID, role: DocumentRole
    ) -> ProjectDocumentSchema:
        """The project's draft, its handbook or its journal as last published,
        read only.

        Raises:
            RecordNotFoundException: no project has the id, or it has no
                document of the role: a draft has no handbook and no journal
                (F129.2, F169.1).
        """
        project = self._project(project_id)
        document = self.db.scalars(
            select(Document).where(
                Document.project_id == project.id, Document.role_code == role
            )
        ).one_or_none()
        if document is None:
            raise RecordNotFoundException(
                f"{role.value.capitalize()} of project", str(project.id)
            )
        text = _published(document)
        parts = dsl.body(text)
        link = f"{project_link(self.base_url, project)}/{ROLE_PATHS[role]}"
        reader = self._reader(
            project,
            self._users(set(), _answerers([parts])),
            self._chat_places({document.id: parts}),
            {},
            frozenset(),
            _Pilots({}, {}, frozenset(), {}),
            {},
            # The draft's blocks have links of their own, the handbook's and
            # the journal's none (DB 694).
            (
                {document.id: _DocumentLink(link, project.name or UNTITLED)}
                if role is DocumentRole.DRAFT
                else {}
            ),
        )
        return ProjectDocumentSchema(
            link=link,
            title=dsl.parse(text).title,
            body=[reader.part(document.id, part) for part in parts],
            writing=document.writing_session_id is not None,
        )

    def _items(
        self,
        project: Project,
        rows: list[tuple[Item, Document | None, str]],
        texts: dict[uuid.UUID, str],
    ) -> list[TimelineItemSchema]:
        """`rows`, items of `project` with their documents and forms, as their
        lines and open forms show them; a prose item's text as drawn is its
        text in `texts`, where the opening, work, waits, a debrief's notice
        and a registered document with no text have none."""
        bodies = {item_id: dsl.body(text) for item_id, text in texts.items()}
        counts = {item_id: dsl.words(text) for item_id, text in texts.items()}
        edited = self._edited(list(texts))
        base = project_link(self.base_url, project)
        links = {
            item.id: f"{base}/{item_path(item.seq, item.title, None if document is None else document.path)}"
            for item, document, _ in rows
        }
        attachments = self._attachments([item.id for item, _, _ in rows], base)
        documents = [item.id for item, document, _ in rows if document is not None]
        asked = writer_asked(self.db, documents)
        clarified = on_documents(self.db, documents)
        pilots = self._pilots(Reading(self.db), documents, list(bodies))
        notes = standing_notes(self.db, documents)
        on_blocks = {
            (item_id, standing.block): standing
            for item_id, each in notes.items()
            for standing in each
            if standing.block is not None
        }
        on_items = {
            item_id: each[0].note
            for item_id, each in notes.items()
            if each[0].block is None
        }
        handed = self._handed(list(on_items))
        alerts = standing_alerts(self.db, documents)
        on = jobs_on(self.db, [item.id for item, _, _ in rows])
        job_ids = set(on.shown.values()) | set(on.after_turn.values())
        works = self.works(
            {item.id for item, _, form in rows if form == WORK} | job_ids
        )
        job_titles = self._titles(job_ids)
        starts = close_starts_work(
            self.db, project, [(item, document) for item, document, _ in rows]
        )

        def job(job_id: uuid.UUID | None) -> JobSchema | None:
            if job_id is None:
                return None
            return JobSchema(id=job_id, title=job_titles[job_id], work=works[job_id])

        carried = self._carried(
            project, [item.id for item, _, form in rows if form == DEBRIEF_NOTICE]
        )
        waits = [item for item, _, form in rows if form == WAIT]
        fields = (
            {
                wait.id: wait
                for wait in self.db.scalars(
                    select(Wait).where(Wait.id.in_([wait.id for wait in waits]))
                )
            }
            if waits
            else {}
        )
        firings = self.wait_service.firings(waits)
        refusals = self.wait_service.refusals(project, waits)
        reader = self._reader(
            project,
            self._users(
                {
                    user_id
                    for item, _, _ in rows
                    for user_id in (
                        item.for_user_id,
                        item.done_by_user_id,
                        item.created_by_user_id,
                    )
                    if user_id is not None
                }
                | {
                    shown.firing.requested_by_user_id
                    for each in firings.values()
                    for shown in each
                    if shown.firing.requested_by_user_id is not None
                },
                _answerers(bodies.values()),
            ),
            self._chat_places(bodies),
            self._claims(bodies),
            frozenset(
                (document_id, local_id)
                for document_id, local_ids in asked.items()
                for local_id in local_ids
            ),
            pilots,
            on_blocks,
            {
                item.id: _DocumentLink(
                    links[item.id],
                    item.title or PurePosixPath(document.source_path or "").name,
                )
                for item, document, _ in rows
                if document is not None
            },
        )
        paths = [
            tree_path(project, document.path)
            for _, document, _ in rows
            if document is not None
        ]
        held = (
            set(
                self.db.scalars(
                    select(SaveError.path).where(
                        SaveError.kind_code == ErrorKind.PARSE,
                        SaveError.path.in_(paths),
                    )
                )
            )
            if paths
            else set()
        )
        return [
            TimelineItemSchema(
                id=item.id,
                seq=item.seq,
                link=links[item.id],
                kind=cast(ItemKindCode, item.kind_code),
                form=cast(ItemForm, form),
                title=item.title,
                file_name=(
                    None
                    if document is None or document.source_path is None
                    else PurePosixPath(document.source_path).name
                ),
                created_at=item.created_at,
                step=(
                    None
                    if item.plan_task_id is None
                    else StepSchema(
                        id=item.plan_task_id,
                        title=reader.tasks[item.plan_task_id],
                    )
                ),
                urgent=item.urgent,
                for_user=reader.user(item.for_user_id),
                done=self._done(item, reader),
                folded=item.folded,
                close_starts_work=item.id in starts,
                concept=(
                    document is not None and tree_path(project, document.path) in held
                ),
                author=reader.user(item.created_by_user_id),
                words=(
                    _published(document)
                    if document is not None and item.kind_code == OPENING
                    else None
                ),
                body=(
                    None
                    if item.id not in bodies
                    else [reader.part(item.id, part) for part in bodies[item.id]]
                ),
                summary=None if document is None else document.summary,
                word_count=counts.get(item.id),
                read_minutes=(
                    None if item.id not in counts else _read_minutes(counts[item.id])
                ),
                writing=(
                    document is not None and document.writing_session_id is not None
                ),
                awaiting_read=document is not None and awaits_read(item, document),
                edited_at=edited.get(item.id),
                attachments=attachments.get(item.id, []),
                clarifications=[
                    _clarification(clarification)
                    for clarification in clarified.get(item.id, [])
                ],
                work=works[item.id] if form == WORK else None,
                wait=(
                    _wait(
                        item,
                        fields[item.id],
                        firings.get(item.id, []),
                        refusals[item.id],
                        reader,
                    )
                    if form == WAIT
                    else None
                ),
                debriefs=carried[item.id] if form == DEBRIEF_NOTICE else None,
                pilots_work=pilots.items.get(item.id),
                cancel=pilots.cancels.get(item.id),
                job=job(on.shown.get(item.id)),
                after_turn=job(on.after_turn.get(item.id)),
                pilots_note=(
                    None
                    if item.id not in on_items
                    else _pilots_note(
                        on_items[item.id], differs=False, handed_at=handed.get(item.id)
                    )
                ),
                send_alert=(
                    None
                    if item.id not in alerts or item.done_at is not None
                    else _send_alert(alerts[item.id])
                ),
            )
            for item, document, form in rows
        ]

    def _project(self, project_id: uuid.UUID) -> Project:
        project = self.db.get(Project, project_id)
        if project is None:
            raise RecordNotFoundException("Project", str(project_id))
        return project

    def _ready_after(self, project: Project) -> uuid.UUID | None:
        """The setup's work item while the project is paused by Create's pause
        and its setup is done (`TimelineSchema.ready_after`; F48.3); None
        otherwise. Pilot pauses a project at its Create alone, and a resume
        ends that pause for good."""
        if (
            project.state_code is not ProjectState.OPEN
            or project.archived
            or not project.paused
        ):
            return None
        since_opened = self.db.execute(
            select(ProjectTransition.kind_code, User.kind_code)
            .join(User, User.id == ProjectTransition.by_user_id)
            .where(
                ProjectTransition.project_id == project.id,
                ProjectTransition.id
                >= select(ProjectTransition.id)
                .where(
                    ProjectTransition.project_id == project.id,
                    ProjectTransition.kind_code == TransitionKind.OPENED,
                )
                .scalar_subquery(),
            )
            .order_by(ProjectTransition.id)
        ).all()
        if (
            len(since_opened) < 2
            or tuple(since_opened[1]) != (TransitionKind.PAUSED, UserKind.AGENT)
            or any(kind is TransitionKind.RESUMED for kind, _ in since_opened)
        ):
            return None
        return self.db.scalar(
            select(Item.id)
            .join(Work, Work.id == Item.id)
            .where(
                Item.project_id == project.id,
                Work.trigger_code == WorkTrigger.SETUP,
                Work.retried_by_id.is_(None),
                Item.done_cause_code == TURN_ENDED,
            )
        )

    def _finished_at(self, project: Project) -> datetime | None:
        if project.state_code is not ProjectState.FINISHED:
            return None
        return self.db.scalar(
            select(func.max(ProjectTransition.at)).where(
                ProjectTransition.project_id == project.id,
                ProjectTransition.kind_code == TransitionKind.FINISHED,
            )
        )

    def _archive_question(
        self, project: Project, finished_at: datetime | None, items: list[Item]
    ) -> uuid.UUID | None:
        """The archive question the finish at `finished_at` placed, the last
        of `items`, the project's in their order: none where an Archive
        stands at that finish's instant, a Finish and archive, which places
        none (DB 343), so that the question of a finish before a Reopen is
        never taken for it."""
        if finished_at is None:
            return None
        and_archived = self.db.scalar(
            select(
                exists().where(
                    ProjectTransition.project_id == project.id,
                    ProjectTransition.kind_code == TransitionKind.ARCHIVED,
                    ProjectTransition.at == finished_at,
                )
            )
        )
        if and_archived:
            return None
        return next(
            (item.id for item in reversed(items) if item.kind_code == ARCHIVE_QUESTION),
            None,
        )


def _send_alert(standing: StandingAlert) -> SendAlertSchema | None:
    """An open item's standing alert as the page reads it: none once the
    item of the ask it awaits is done (DB 631)."""
    if not standing.open:
        return None
    return SendAlertSchema(
        text=standing.alert.text,
        awaits=AwaitedAskSchema(
            item=standing.item_id, title=standing.title, block=standing.block
        ),
    )


def _wait(
    item: Item,
    wait: Wait,
    firings: list[ShownFiring],
    refusal: str | None,
    reader: _Reader,
) -> WaitSchema:
    return WaitSchema(
        cards=wait.cards,
        states=wait.states,
        due_at=wait.due_at,
        firings=[
            WaitFiringSchema(
                seq=shown.firing.seq,
                cause=shown.firing.cause_code,
                fired_at=shown.firing.fired_at,
                transition=(
                    None
                    if shown.transition is None
                    else CardTransitionSchema(
                        card=shown.transition.card,
                        from_state=shown.transition.from_state,
                        to_state=shown.transition.to_state,
                        at=shown.transition.at,
                        by=shown.transition.by,
                    )
                ),
                requested_by=reader.user(shown.firing.requested_by_user_id),
                outcome=shown.outcome,
            )
            for shown in firings
        ],
        request=WaitRequestSchema(
            label=REQUESTS[item.kind_code], open=refusal is None, refusal=refusal
        ),
        note=wait.done_note,
    )


def _clarification(clarification: Clarification) -> ClarificationSchema:
    return ClarificationSchema(
        asked_at=clarification.asked_at,
        questions=[
            WriterQuestionSchema(
                block=each.local_id,
                question=each.question,
                asked_at=each.asked_at,
                heading=clarification.headings[each.block_id],
                reply=clarification.parts.get(each.block_id),
            )
            for each in clarification.questions
        ],
        reply=clarification.reply,
        replied_at=clarification.replied_at,
        split=clarification.split,
    )


def _answerers(bodies: Iterable[Iterable[dsl.Prose | dsl.Block]]) -> set[str]:
    """The handles of those who answered a block of `bodies`."""
    return {
        part.by
        for parts in bodies
        for part in parts
        if isinstance(part, dsl.Block) and part.by is not None
    }


def _read_minutes(words: int) -> int:
    """`words` at the reading speed, rounded half up, at least 1."""
    return max(1, (words + _WORDS_A_MINUTE // 2) // _WORDS_A_MINUTE)


def _published(document: Document) -> str:
    # Every document but a registered one is born published: the opening and
    # a project's draft, handbook and journal are.
    assert document.published_text is not None
    return document.published_text
