"""A project's timeline as a screen draws it (F8, F12, F13, F18, F31, F78); a
document read on its own, an item's, as it was done (F13.3), the project's
draft, its handbook or its journal (F37.4, F129.4, F169.4); a done work item's debrief (F26.9,
F26.10); and the items waiting on a person, which a tab's badge counts (F1.4,
F94.5)."""

import uuid
from collections.abc import Callable, Collection, Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import cache, partial
from itertools import groupby
from operator import attrgetter
from pathlib import PurePosixPath
from typing import Any, cast

import pilot_dsl as dsl
from sqlalchemy import ColumnElement, Select, and_, bindparam, exists, func, or_, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session, aliased, defer

from app.engine.claims import standing
from app.engine.debriefs import stage_times
from app.engine.documents import ARCHIVE_QUESTION, OPENING, PROSE, awaits_read
from app.engine.paths import tree_path
from app.engine.permalinks import (
    ROLE_PATHS,
    UNTITLED,
    attachment_link_path,
    block_path,
    item_path,
    project_link,
)
from app.engine.pilot_notes import (
    StandingAlert,
    StandingNote,
    differs,
    standing_alerts,
    standing_notes,
)
from app.engine.record import RecordService
from app.engine.record_close import (
    MARKED,
    NOTICE,
    SETTLED,
    TURN_ENDED,
    close_starts_work,
)
from app.engine.record_work_items import DEBRIEF_NOTICE, waiting_on_documents
from app.engine.references import Reason, References
from app.exceptions import RecordNotFoundException
from app.models import (
    Attachment,
    Block,
    Chat,
    ClaimAssignment,
    DebriefEntry,
    Document,
    DocumentVersion,
    Effect,
    Environment,
    Item,
    ItemAttachment,
    ItemKind,
    PilotNote,
    PlanTask,
    ProgressStep,
    Project,
    ProjectMember,
    ProjectTransition,
    SaveError,
    Turn,
    User,
    Wait,
    Work,
    WriterQuestion,
)
from app.models import Session as AgentSession
from app.models.reference import (
    AnswerChannel,
    BlockKind,
    DocumentRole,
    EffectKind,
    ErrorKind,
    ProjectState,
    RecordKind,
    SessionState,
    TransitionKind,
    UsageWindow,
    UserKind,
    VersionCause,
    WorkTrigger,
)
from app.schemas.links import EnvironmentNameSchema
from app.schemas.pilot_work import ProgressStepSchema
from app.schemas.timeline import (
    AttachmentSchema,
    AwaitedAskSchema,
    BlockPartSchema,
    BlockSchema,
    BodyPartSchema,
    CancelSchema,
    CardTransitionSchema,
    CarriedDebriefSchema,
    ChatPlaceSchema,
    ClaimSchema,
    ClarificationSchema,
    ConfirmationReasonSchema,
    CurrentLineSchema,
    DebriefEntrySchema,
    DebriefSchema,
    DebriefSectionSchema,
    DeferralSchema,
    DocumentLinkSchema,
    DoneCauseCode,
    DoneSchema,
    EstimateSchema,
    HoldSchema,
    ItemDocumentSchema,
    ItemForm,
    ItemKindCode,
    JobSchema,
    OptionSchema,
    PilotNoteSchema,
    PilotsWorkSchema,
    ProjectDocumentSchema,
    ProsePartSchema,
    RetriedSchema,
    SectionSchema,
    SendAlertSchema,
    StepSchema,
    StopCause,
    TakenBackSchema,
    TimelineItemSchema,
    TimelineSchema,
    UserSchema,
    WaitFiringSchema,
    WaitRequestSchema,
    WaitSchema,
    WorkLinkSchema,
    WorkSchema,
    WriterQuestionSchema,
)
from app.services.clarification_service import Clarification, on_documents
from app.services.controller_outage import ControllerOutage
from app.services.conversation_timeline import on_timeline
from app.services.people_service import initials
from app.services.project_uses import project_id_of
from app.services.relay_service import ENVIRONMENT_STOPPED
from app.services.session_record_service import last_record, read_records
from app.services.session_use import SessionUses
from app.services.start_gate import (
    JOB_KIND,
    WORK_KIND,
    Held,
    WorkSlots,
    conversing,
    held_reason,
    queued,
)
from app.services.step_estimate import StepEstimates
from app.services.store_update_service import stopped_for_update, unlifted
from app.services.usage_halts import UsageHalts
from app.services.wait_service import REQUESTS, ShownFiring, WaitService
from app.services.working_on import (
    TakenBack,
    cancels,
    holds,
    jobs_on,
    pilots_work,
    runs_documents,
)
from app.services.working_on_reading import Reading

WORK = "work"
WAIT = "wait"

_STOPPED = (SessionState.STOPPED, SessionState.FAILED)
"""The states in which a work item waits on a person: stopped, or failed to
start (F1.4, F125), unless its nudge is owed (DB 225, 269)."""

_HALT_STOPS = {
    UsageWindow.SEVEN_DAY: StopCause.WEEK_HALT,
    UsageWindow.FIVE_HOUR: StopCause.FIVE_HOUR_HALT,
    None: StopCause.USAGE_LIMIT,
}
"""A hard-stopped work item's cause by the halt that holds a work item now,
the week's first: none once both lifted (decision 66)."""

_WORDS_A_MINUTE = 230
"""The reading speed of a review's "N min read" (F25.1)."""


@dataclass(frozen=True)
class Badge:
    """The items waiting on a person in one project, and whether one is urgent."""

    count: int
    urgent: bool


def waiting_on(person: User | None, reading: Reading) -> ColumnElement[bool]:
    """The items waiting on `person` (F94.5, DB 225): F94.5's set, `for`
    nobody or for them, Pilot's as `reading` reads them. Before a person has
    chosen their handle, every `for` item is another's."""
    addressed: ColumnElement[bool] = Item.for_user_id.is_(None)
    if person is not None:
        addressed = or_(addressed, Item.for_user_id == person.id)
    return and_(waiting(reading), addressed)


def waiting_on_a_member(reading: Reading) -> ColumnElement[bool]:
    """The items waiting on a member of their project (DB 225, 228): F94.5's
    set, Pilot's as `reading` reads them, `for` nobody while the project has
    a member, or for one of its members."""
    member = (
        select(ProjectMember.id)
        .where(
            ProjectMember.project_id == Item.project_id,
            ProjectMember.left_at.is_(None),
            or_(Item.for_user_id.is_(None), ProjectMember.user_id == Item.for_user_id),
        )
        .correlate(Item)
    )
    return and_(waiting(reading), member.exists())


def waiting(reading: Reading) -> ColumnElement[bool]:
    """F94.5's set, whoever an item is for: open; a prose item but the
    opening, a notice only when it is urgent (F23.2, F10.3), and none that
    is Pilot's as `reading` reads it (DB 225, 296; `Reading.pilots`): a
    registered document awaiting its read, under its pass or its
    clarification, or with every open block held; a work item stopped or
    failed, a job only until it is retried, and neither while its nudge is
    owed: one a usage halt's hard stop stopped (DB 225, 269), or one whose
    turn died at the quota wall; never a wait (F27.5), nor a debrief's notice
    (F26.14)."""
    form = (
        select(ItemKind.form)
        .where(ItemKind.code == Item.kind_code)
        .correlate(Item)
        .scalar_subquery()
    )
    state = (
        select(AgentSession.state_code)
        .where(AgentSession.id == Item.id)
        .correlate(Item)
        .scalar_subquery()
    )
    retried = (
        select(Work.id)
        .where(Work.id == Item.id, Work.retried_by_id.is_not(None))
        .correlate(Item)
        .exists()
    )
    owed = (
        select(AgentSession.id)
        .where(AgentSession.id == Item.id, AgentSession.nudge_owed_at.is_not(None))
        .correlate(Item)
        .exists()
    )
    return and_(
        Item.done_at.is_(None),
        or_(
            and_(
                form == PROSE,
                Item.kind_code != OPENING,
                or_(Item.kind_code != NOTICE, Item.urgent),
                ~reading.pilots(),
            ),
            and_(form == WORK, state.in_(_STOPPED), ~retried, ~owed),
        ),
    )


@cache
def _work_rows() -> Select[
    AgentSession,
    str,
    str,
    Work,
    bool,
    User,
    datetime,
    bool,
    bool,
]:
    """`work_status`'s rows, built once, of the work items bound as `ids`:
    each Session with its Environment's id and name, its Work, its Project's
    pause, the User who stopped it, the creation of the job its Retry
    placed, whether its item is done with a debrief, and whether it is done
    at its turn's end. The Work's debrief is left unread: the line shows
    none of it."""
    stopper = aliased(User)
    retry = aliased(AgentSession)
    return (
        select(
            AgentSession,
            Environment.id,
            Environment.name,
            Work,
            Project.paused,
            stopper,
            retry.created_at,
            and_(Item.done_at.is_not(None), Work.debrief.is_not(None)),
            Item.done_cause_code == TURN_ENDED,
        )
        .join(Work, Work.id == AgentSession.id)
        .join(Item, Item.id == AgentSession.id)
        .outerjoin(Environment, Environment.id == AgentSession.environment_id)
        .join(Project, Project.id == AgentSession.project_id)
        .outerjoin(stopper, stopper.id == AgentSession.stopped_by_user_id)
        .outerjoin(retry, retry.id == Work.retried_by_id)
        .where(AgentSession.id.in_(bindparam("ids", expanding=True)))
        .options(defer(Work.debrief))
    )


def work_status(
    db: Session,
    item_ids: Collection[uuid.UUID],
    *,
    unreachable: bool,
    halts: UsageHalts,
    slots: WorkSlots,
    estimates: StepEstimates,
    uses: SessionUses,
) -> dict[uuid.UUID, WorkSchema]:
    """The work status of each work item among `item_ids`, as its line and
    head show it, the controller `unreachable` or not; an item of another kind
    is left out. A failed one's error is its latest Turn's, else its
    Session's: a turn's failure is its Turn's, a start's the Session's (DB
    Session `error?`). A held one's reason is the gate's as it reads now, of
    the reasons its use's gate takes (`uses`), a
    work item's usage halt read for it (`halts`), the slot's with the count
    that closed it (`slots`), a job's queue read for it (`queued`), a work
    item's conversation for it (`conversing`), a job's the store's update
    (`unlifted`). A stopped one's stop is when and by whom, a Resume keeping
    both on the Session (DB Session `stopped_at?`, `stopped_by?`); one no one
    stopped has the cause its environment's stop under it left as its last
    record, one a usage halt's hard stop stopped, its nudge owed, the halt
    that holds a work item now (`halts`; decision 66), and a job the store's
    update stopped that update, derived from its stop (DB 280). One whose
    turn ended under a halt or a pause, its nudge owed, has for its held
    reason what holds that nudge now, read as the gate reads a start's halt,
    pause and the store's update; one Finish closed owes none, its nudge
    never sent to a done item. One whose start has no environment yet has
    none (DB 107). A job's is Pilot's own (F59.1), the setup's and its
    Retries' the setup (F49); a retried one's names the job its Retry
    placed, created at the press. Its progress is its list of
    steps, in order, each with its why (F145.1). One Pilot closed for good has
    its reason as its note (DB 346). One done at its turn's end that waits on
    its documents says so, which its done line's Close takes (DB 345, 651;
    `waiting_on_documents`). One done whose session gave its debrief
    says so, and one still open never does (DB 329). One that runs has the
    time it still takes as it reads now (`estimates`), read for those that
    run alone (F156.8)."""
    if not item_ids:
        return {}
    rows = db.execute(_work_rows(), {"ids": list(item_ids)}).all()
    progress: dict[uuid.UUID, list[ProgressStepSchema]] = {}
    for step in db.scalars(
        select(ProgressStep)
        .where(ProgressStep.work_id.in_(list(item_ids)))
        .order_by(ProgressStep.work_id, ProgressStep.position)
    ):
        progress.setdefault(step.work_id, []).append(
            ProgressStepSchema(
                code=step.code, label=step.label, state=step.state_code, why=step.why
            )
        )
    failed = [
        session.id for session, *_ in rows if session.state_code is SessionState.FAILED
    ]
    turn_errors: dict[uuid.UUID, str | None] = (
        dict(
            db.execute(
                select(Turn.session_id, Turn.error)
                .where(Turn.session_id.in_(failed))
                .ext(distinct_on(Turn.session_id))
                .order_by(Turn.session_id, Turn.seq.desc())
            ).all()
        )
        if failed
        else {}
    )
    stopped = [
        session for session, *_ in rows if session.state_code is SessionState.STOPPED
    ]
    hard_stopped = [
        session.id for session in stopped if session.nudge_owed_at is not None
    ]
    waiting = {
        project_id_of(session)
        for session, *_ in rows
        if session.state_code is SessionState.HELD and session.kind_code == WORK_KIND
    }
    owed_ends = [
        session.id
        for session, *_ in rows
        if session.state_code is SessionState.IDLE and session.nudge_owed_at is not None
    ]
    halted_ends = set(owed_ends) - set(
        db.scalars(
            select(Item.id).where(Item.id.in_(owed_ends), Item.done_at.is_not(None))
        )
        if owed_ends
        else ()
    )
    halted = halts.halted(db) if waiting or hard_stopped or halted_ends else None
    updating = (
        any(
            session.kind_code == JOB_KIND
            and (session.state_code is SessionState.HELD or session.id in halted_ends)
            for session, *_ in rows
        )
        and unlifted(db) is not None
    )
    by_pilot = [
        session.id
        for session in stopped
        if session.kind_code == JOB_KIND and session.stopped_by_user_id is not None
    ]
    causes = (
        dict.fromkeys(hard_stopped, _HALT_STOPS[halted])
        | {
            session.id: _stop_cause(db, session.id)
            for session in stopped
            if session.stopped_by_user_id is None
        }
        | dict.fromkeys(
            db.scalars(
                select(AgentSession.id).where(
                    AgentSession.id.in_(by_pilot), stopped_for_update()
                )
            )
            if by_pilot
            else (),
            StopCause.STORE_UPDATE,
        )
    )
    filled = slots.filled(db, waiting) if waiting else {}
    on_documents = waiting_on_documents(
        db, [session.id for session, *_, turn_ended in rows if turn_ended]
    )
    left = estimates.of(
        db,
        [
            session.id
            for session, *_ in rows
            if session.state_code is SessionState.RUNNING
        ],
        datetime.now(UTC),
    )
    behind = queued(
        db,
        [
            session.id
            for session, *_ in rows
            if session.state_code is SessionState.HELD and session.kind_code == JOB_KIND
        ],
    )
    resuming = conversing(
        db,
        [
            session.id
            for session, *_ in rows
            if session.state_code is SessionState.HELD
            and session.kind_code == WORK_KIND
        ],
    )
    held: dict[uuid.UUID, Held] = {}
    for session, _, _, work, paused, *_ in rows:
        if session.id in halted_ends:
            reason = held_reason(
                gate=uses.of(session).gate(db, session),
                halted=halted,
                paused=paused,
                setup=False,
                updating=updating,
                unreachable=False,
                filled=None,
                queued=False,
                conversing=False,
            )
        elif session.state_code is SessionState.HELD:
            reason = held_reason(
                gate=uses.of(session).gate(db, session),
                halted=halted,
                paused=paused,
                setup=work.trigger_code is WorkTrigger.SETUP,
                updating=updating,
                unreachable=unreachable,
                filled=filled.get(project_id_of(session)),
                queued=session.id in behind,
                conversing=session.id in resuming,
            )
        else:
            continue
        if reason is not None:
            held[session.id] = reason
    return {
        session.id: WorkSchema(
            state=session.state_code,
            current_line=_current_line(session.current_line),
            environment=(
                None if env_id is None else EnvironmentNameSchema(id=env_id, name=name)
            ),
            started_at=session.started_at,
            error=(
                turn_errors.get(session.id) or session.error
                if session.state_code is SessionState.FAILED
                else None
            ),
            autopilot=work.autopilot,
            pilots_own=session.kind_code == JOB_KIND,
            setup=work.trigger_code is WorkTrigger.SETUP,
            held_reason=held[session.id].reason if session.id in held else None,
            held_running=held[session.id].running if session.id in held else None,
            note=work.done_note,
            waiting_on_documents=session.id in on_documents,
            stopped_at=(
                session.stopped_at
                if session.state_code is SessionState.STOPPED
                else None
            ),
            stopped_by=(
                _user_schema(stopped_by)
                if session.state_code is SessionState.STOPPED and stopped_by is not None
                else None
            ),
            stopped_cause=causes.get(session.id),
            nudge_owed=(
                session.id in halted_ends
                if session.state_code is SessionState.IDLE
                else session.nudge_owed_at is not None
            ),
            retried=(
                None
                if work.retried_by_id is None
                else RetriedSchema(id=work.retried_by_id, at=retried_at)
            ),
            progress=progress.get(session.id, []),
            debriefed=debriefed,
            estimate=(
                EstimateSchema.model_validate(left[session.id], from_attributes=True)
                if session.id in left
                else None
            ),
        )
        for (
            session,
            env_id,
            name,
            work,
            _,
            stopped_by,
            retried_at,
            debriefed,
            _,
        ) in rows
    }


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


def _stop_cause(db: Session, session_id: uuid.UUID) -> StopCause | None:
    """The cause of the Session's stop when its environment was stopped under
    its turn: its last record is the `server` record that ended the turn
    naming it (design 2 §9.6); None for any other stop."""
    last = last_record(db, session_id)
    if last is None or last.record.kind_code != RecordKind.SERVER:
        return None
    payload = last.record.payload
    if payload.get("type") != ENVIRONMENT_STOPPED:
        return None
    return StopCause(payload["cause"])


def _user_schema(user: User) -> UserSchema:
    return UserSchema(
        kind=user.kind_code,
        handle=user.handle,
        name=user.name,
        initials=initials(user.name),
        avatar_slot=user.avatar_slot,
    )


class TimelineService:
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

    def badges(
        self, person: User | None, project_ids: Iterable[uuid.UUID], reading: Reading
    ) -> dict[uuid.UUID, Badge]:
        """Each project's badge for `person` (F1.4), Pilot's items as
        `reading` reads them; a project nothing waits on is left out."""
        rows = self.db.execute(
            select(
                Item.project_id,
                func.count().label("waiting"),
                func.bool_or(Item.urgent).label("urgent"),
            )
            .where(Item.project_id.in_(list(project_ids)), waiting_on(person, reading))
            .group_by(Item.project_id)
        ).all()
        return {row.project_id: Badge(row.waiting, row.urgent) for row in rows}

    def work(self, item_id: uuid.UUID) -> WorkSchema:
        """The work item's status, as its line and head show it.

        Raises:
            RecordNotFoundException: no work item has the id.
        """
        work = work_status(
            self.db,
            [item_id],
            unreachable=self.controller_outage.holds,
            halts=self.usage_halts,
            slots=self.work_slots,
            estimates=self.step_estimates,
            uses=self.session_uses,
        ).get(item_id)
        if work is None:
            raise RecordNotFoundException("Work item", str(item_id))
        return work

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
        works = work_status(
            self.db,
            {item.id for item, _, form in rows if form == WORK} | job_ids,
            unreachable=self.controller_outage.holds,
            halts=self.usage_halts,
            slots=self.work_slots,
            estimates=self.step_estimates,
            uses=self.session_uses,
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

    def _project(self, project_id: uuid.UUID) -> Project:
        project = self.db.get(Project, project_id)
        if project is None:
            raise RecordNotFoundException("Project", str(project_id))
        return project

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
        Pilot's, and on the held blocks of those of `body_ids`, and the
        Cancel each of `document_ids` offers, as `working_on` reads them."""
        doing = pilots_work(working_on, document_ids)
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
        linked = {each.work_id for each in doing.values() if each.work_id} | {
            hold.work_id for hold in reading.held.values()
        }
        linked_documents = (
            {each.asked_in for each in doing.values() if each.asked_in}
            | {hold.asked_in for hold in reading.held.values() if hold.asked_in}
            | {each.document_id for each in taken}
            | {each for documents in closed.values() for each in documents}
        )
        linked_items = linked | linked_documents
        titles = (
            {
                item_id: (title, source_path)
                for item_id, title, source_path in self.db.execute(
                    select(Item.id, Item.title, Document.source_path)
                    .outerjoin(Document, Document.id == Item.id)
                    .where(Item.id.in_(linked_items))
                )
            }
            if linked_items
            else {}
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

        def work(work_id: uuid.UUID) -> WorkLinkSchema:
            title, _ = titles[work_id]
            # A work item is born titled (DB decision 50).
            assert title is not None
            return WorkLinkSchema(id=work_id, title=title)

        def link(item_id: uuid.UUID) -> DocumentLinkSchema:
            title, source_path = titles[item_id]
            if title is None:
                # An untitled document is a registered one, named by its file
                # (F35): `asked_in` names a registered document alone
                # (`working_on`), a Cancel closes registered documents alone
                # (DB 298), and a claim's other document, an item of Pilot's
                # own, is born titled and saved titled (`dsl.validate`).
                assert source_path is not None
                title = PurePosixPath(source_path).name
            return DocumentLinkSchema(id=item_id, title=title)

        def document(item_id: uuid.UUID | None) -> DocumentLinkSchema | None:
            return None if item_id is None else link(item_id)

        def taken_back(each: TakenBack) -> TakenBackSchema:
            block = sections[blocks[each.block_id]]
            return TakenBackSchema(
                document=link(each.document_id),
                block=block.local_id,
                heading=None if block.section is None else block.section.heading,
                kind=BlockKind(block.kind.value),
                research=each.research,
            )

        return _Pilots(
            items={
                item_id: PilotsWorkSchema(
                    doing=each.doing,
                    work=None if each.work_id is None else work(each.work_id),
                    pulse=each.pulse,
                    asked_in=document(each.asked_in),
                )
                for item_id, each in doing.items()
            },
            held={
                blocks[block_id]: HoldSchema(
                    doing=hold.doing,
                    work=work(hold.work_id),
                    pulse=hold.pulse,
                    asked_in=document(hold.asked_in),
                )
                for block_id, hold in reading.held.items()
            },
            undone=frozenset(blocks[block_id] for block_id in reading.undone),
            cancels={
                item_id: CancelSchema(
                    takes_back=[taken_back(each) for each in cancel.takes_back],
                    also_closes=[
                        link(each) for each in closed[cancel.run_id] if each != item_id
                    ],
                )
                for item_id, cancel in offered.items()
            },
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


def _answerers(bodies: Iterable[Iterable[dsl.Prose | dsl.Block]]) -> set[str]:
    """The handles of those who answered a block of `bodies`."""
    return {
        part.by
        for parts in bodies
        for part in parts
        if isinstance(part, dsl.Block) and part.by is not None
    }


def _current_line(line: dict[str, Any] | None) -> CurrentLineSchema | None:
    """The stored current line, whose keys but `state` and `since` are absent
    where they do not apply (design 2 §9.5)."""
    if line is None:
        return None
    return CurrentLineSchema.model_validate(
        {
            "state": line["state"],
            "since": line["since"],
            "step": line.get("step"),
            "agent": line.get("agent"),
            "task": line.get("task"),
            "text": line.get("text"),
        }
    )


def _read_minutes(words: int) -> int:
    """`words` at the reading speed, rounded half up, at least 1."""
    return max(1, (words + _WORDS_A_MINUTE // 2) // _WORDS_A_MINUTE)


def _published(document: Document) -> str:
    # Every document but a registered one is born published: the opening and
    # a project's draft, handbook and journal are.
    assert document.published_text is not None
    return document.published_text
