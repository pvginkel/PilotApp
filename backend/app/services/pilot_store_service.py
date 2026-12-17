"""`pilot-store`, the brain's tools (TD §4.5, F86): the bearer its Session was
created with resolved to the Session, a chat's or a job's, admitted only while
its turn runs (the planning ruling) and acting on its project alone. Each tool
writes as the record's own writes do, Pilot the actor where it acts for itself
and the person `for` names where it acts on their behalf. Each call that
changed the record writes its Effect (F41); `ask_writer` writes its Writer
Question in place of one (DB decision 59), `note` and `alert` their Pilot
Note and Send Alert (DB decision 84), `write_notable` Pilot's lines on a
debrief (DB decision 85), and `add_researches` its Research Assignments (DB
decision 90).

Every write locks the Project's row first and the Session's for its effect
after, the order Finish takes, which locks the project's Sessions before their
Documents. `finish` writes its effect before the transition that stops its own
Session. Outside material and the store's grants are read through the
controller before the Project's row is locked, so no controller call is made
while it is held.
"""

import uuid
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import PurePosixPath
from typing import Literal

import pilot_dsl as dsl
from prometheus_client import Counter
from sqlalchemy import exists, literal, select
from sqlalchemy.orm import Session

from app.engine import researches
from app.engine.attachments import (
    MAX_CALL_FILES,
    MAX_CALL_SIZE,
    AttachService,
    Copy,
)
from app.engine.documents import DocumentService, listed
from app.engine.ingest import IngestService
from app.engine.paths import DRAFT
from app.engine.record import RecordService
from app.engine.views import ViewService
from app.exceptions import (
    AuthorizationException,
    InvalidOperationException,
    RecordNotFoundException,
)
from app.models import (
    Attachment,
    Block,
    BlockOption,
    Chat,
    ClarificationRun,
    Document,
    Item,
    ItemKind,
    PilotNote,
    PlanTask,
    Project,
    SendAlert,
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
    ChatKind,
    DocumentRole,
    EffectKind,
    ProjectState,
    SessionState,
    Surface,
    TransitionKind,
    UserKind,
    WorkTrigger,
)
from app.schemas.pilot_store import (
    AddItemRequestSchema,
    Mark,
    NotableOutcome,
    StandingOutcome,
    source_parts,
)
from app.services.brief_service import (
    GRANTS_SECTION,
    SWITCH_LABELS,
    BriefService,
    switch_grants,
    topic_branch,
)
from app.services.controller_client import ControllerClient
from app.services.controller_shapes import ControllerProblem, ControllerProblemType
from app.services.effect_service import Change, EffectLine, EffectService
from app.services.environment_service import EnvironmentService
from app.services.handing import hand_over, sides
from app.services.pilot_server import bearer_session, no_turn, turn_running
from app.services.pilot_work_service import ATTACHED, attached_label, material
from app.services.project_service import ProjectService, project_name
from app.services.project_uses import project_folder, project_id_of
from app.services.session_scope import GRANTS_FILE
from app.services.session_start_service import SessionStartService
from app.services.session_start_stops import PILOTS_OWN
from app.services.session_use import SessionUses
from app.services.start_gate import Held
from app.services.timeline_service import writer_asked
from app.services.wait_service import CARD_WAIT, TIMED_WAIT, WAITS, WaitService
from app.services.working_on import Reading, in_flight, run_of

JOB = "job"
"""The Session Kind of the server's jobs, the pre-ruling pass among them."""

WORK = "work"

PROSE_FIELDS = ("markdown", "urgent", "for", "summary")
PLACEMENTS = ("repo", "environment")
"""The two fields a work item is placed by, of which it names exactly one
(DB 344)."""

WORK_FIELDS = (
    *PLACEMENTS,
    "cwd",
    "brief",
    "agent",
    "model",
    "reasoning_effort",
    "claims",
    "researches",
    "replaces",
    "reason",
)
INHERITED = ("cwd", *PLACEMENTS, "model", "reasoning_effort")
"""The fields a work item that names `replaces` takes from the work item it
replaces where it leaves them out, the placement as one (P-543): `cwd`, which
it needs otherwise, and `repo` or `environment`, one of which it names
otherwise, among them."""
WAIT_FIELDS = {CARD_WAIT: ("cards", "states"), TIMED_WAIT: ("due_at",)}
NEEDED = {
    WORK: ("title", "cwd", "brief"),
    CARD_WAIT: ("title", "cards", "states"),
    TIMED_WAIT: ("title", "due_at"),
}
FORMS_FIELDS = (
    *PROSE_FIELDS,
    *WORK_FIELDS,
    *(field for fields in WAIT_FIELDS.values() for field in fields),
)
"""The fields of `add_item`'s item that one kind or form takes alone, by their
names on the wire, and those a work item and a wait need, a work item's
placement apart."""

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

PASS_QUESTIONS_TOTAL = Counter(
    "pilot_pass_questions_total",
    "Questions the pre-ruling pass put to a registered document's writer, by project",
    ["project"],
)


@dataclass(frozen=True)
class Added:
    """The item `add_item` added, and its effect line."""

    item: Item
    path: str | None
    """A prose item's file, absolute; none for a work item."""
    state: Literal["starting", "held"] | None
    """A work item's Session as the gate left it."""
    held: Held | None
    """Why the gate holds a held work item's start."""
    line: EffectLine


@dataclass(frozen=True)
class Attached:
    """The attachments `attach_file` copied in, and its effect line."""

    attachments: list[Attachment]
    line: EffectLine


@dataclass(frozen=True)
class _Outside:
    """Outside material read for a call: the environment it was copied from,
    its path there, and its files."""

    environment_id: str
    path: str
    copies: list[Copy]


@dataclass(frozen=True)
class Brain:
    """The Session a bearer names (F84), a chat's or a job's, and its
    project."""

    session_id: uuid.UUID
    project_id: uuid.UUID
    kind_code: str


class PilotStoreService:
    def __init__(
        self,
        db: Session,
        record_service: RecordService,
        document_service: DocumentService,
        view_service: ViewService,
        project_service: ProjectService,
        session_start_service: SessionStartService,
        effect_service: EffectService,
        ingest_service: IngestService,
        attach_service: AttachService,
        brief_service: BriefService,
        environment_service: EnvironmentService,
        wait_service: WaitService,
        controller_client: Callable[[], ControllerClient],
        session_uses: SessionUses,
    ) -> None:
        self.db = db
        self.record_service = record_service
        self.document_service = document_service
        self.view_service = view_service
        self.project_service = project_service
        self.session_start_service = session_start_service
        self.effect_service = effect_service
        self.ingest_service = ingest_service
        self.attach_service = attach_service
        self.brief_service = brief_service
        self.environment_service = environment_service
        self.wait_service = wait_service
        self.controller_client = controller_client
        self.session_uses = session_uses

    def admit(self, authorization: str | None) -> Brain:
        """The chat's or the job's Session whose bearer `authorization`
        carries, while its turn runs: a call made before the send of its turn
        commits is read once it has (`turn_running`).

        Raises:
            AuthenticationException: no bearer, or one no Session has.
            AuthorizationException: the bearer's Session is a work item's,
                whose surface is `pilot-work`, or has no turn running.
        """
        session, surface = bearer_session(self.db, authorization, Surface.STORE)
        if surface is not Surface.STORE:
            raise AuthorizationException(
                f"Cannot call pilot-store because session {session.id} is a"
                f" {session.kind_code} session, not a chat's or a job's"
            )
        if not turn_running(self.db, session, self.session_uses.of(session)):
            raise AuthorizationException(no_turn(Surface.STORE, session.id))
        return Brain(session.id, project_id_of(session), session.kind_code)

    def add_item(
        self, brain: Brain, item: AddItemRequestSchema, tool_use_id: str | None
    ) -> Added:
        """`item` added to the brain's project, with the attachments it
        carries hung on it in their order (F86.1, F36.5): one already made by
        its id, outside material copied in as `attach_file` copies it, a batch
        per source, every source's files under the caps of one call. The call `tool_use_id`'s effect is "Added · <kind> · <title>",
        its Effects the item's and one per attachment hung.

        A prose item is minted with its file, born with its title and its
        facts — `step`, `urgent`, `for`, `summary` — in the front matter
        where its Markdown gives none of its own, empty without Markdown
        (F29.2, F86.6). A work item is started on add by its repository, as
        every work item's start is, its brief, kept as given for its file in
        the project's folder (DB 652), followed by the server's trailer
        (F66, §5.4), which carries the grants text the project's switch
        selects, read from the store's checkout at the add, the work's topic
        branch written in (`BriefService.work_item`), on the brain's
        placement (F61.1), or in the environment
        it names in place of one, there from its birth, which Pilot never
        makes, takes, names or resets, and starts when it is stopped (F86.9;
        DB 344), its row made on Pilot's first touch of it; its Session `held`
        or `starting`, as the gate leaves it (F141.4); named for the claimed
        actions its `claims` give, each an open action of a registered
        document of the project or of an item of Pilot's own of it (F21.6; DB
        261, widened by D224), and for the blocks its
        `researches` give, whose facts it checks, each unanswered in an open
        registered document of the project (F52.3; DB 293). A work item that
        `replaces` another takes from it each of its `cwd`, its placement, as
        one, its `model` and its `reasoning_effort` that it leaves out
        (`_inherited`, P-543), an environment so taken checked as one given
        is, and closes it for good first, in the same transaction, as Pilot's
        close with the call's `reason` closes it, so the new one's start
        finds its slot free; the call's Effects then name the item replaced,
        `stopped`, beside the one added (DB 650, 350). A wait is
        recorded with its title, a card wait's `cards` and `states`, a timed
        wait's `due_at`, fixed from then on (F27.6), the server firing it
        (F86.1).

        Raises:
            RecordNotFoundException: an attachment, the plan's task, the item
                a work item replaces or a claimed or researched block's item
                is not of the brain's project, its document has no such
                block, or an outside
                source's environment or the one a work item names is not the
                controller's.
            InvalidOperationException: a field the item's kind does not take,
                or one it needs, missing, a work item's `cwd` and placement
                needed but with `replaces`; a work item that names both a
                repository and an environment, or the store's environment;
                a work item whose grants text the store's grants file does
                not hold, its section or the block of the project's switch
                missing, or whose title, serving no task, holds no letter or
                digit; no controller configured; a prose text that holds
                faults, each
                with its line; a wait's list empty or naming one twice, a card
                no ticket id, or a due time not ahead;
                material that cannot be copied or over the caps of one call,
                nothing attached; a claim or a research the record refuses
                (`RecordService.claimable`, `RecordService.researchable`);
                `replaces` without `reason` or `reason` without it, an item
                replaced that is no work item or a job, or its close refused
                (`SessionStartService.close`); the start a work item takes
                refused.
            ExternalServiceException: the controller did not answer, or
                refused for a reason of its own, the read of the store's
                grants file included.
        """
        operation = f"add a {item.kind} item"
        given = set(item.model_dump(by_alias=True, exclude_defaults=True))
        refusal = _shape_refusal(item.kind, given)
        if refusal is not None:
            raise InvalidOperationException(operation, refusal)
        replaced: Item | None = None
        if item.replaces is not None:
            # Before the environment's check, so that an environment taken
            # from the item replaced is checked as one given is.
            replaced = self._replaced(brain, item.replaces)
            item = self._inherited(item, replaced, operation)
        if item.environment is not None:
            # Before the project's lock: it asks the controller.
            self.session_start_service.named_environment(self.db, item.environment)
        # Before the project's lock too: the store's grants are the controller's
        # to read.
        grants = self._grants(operation) if item.kind == WORK else None
        carried = self._carried(brain, item.attachments, operation)
        project = self._project(brain)
        session = self.db.get_one(AgentSession, brain.session_id)
        path: str | None = None
        state: Literal["starting", "held"] | None = None
        held: Held | None = None
        if item.kind == WORK:
            if replaced is not None:
                self._close_replaced(replaced, item.reason)
            claimed = self.record_service.claimable(project, item.claims, operation)
            researched = self.record_service.researchable(
                project, item.researches, operation
            )
            handing = sides(self.db, project.id) if claimed or researched else None
            # A work item's grants were read above.
            assert grants is not None
            added = self._work(project, item, grants, operation)
            work = self.db.get_one(Work, added.id)
            self.record_service.give(project, work, claimed)
            self.record_service.research(project, work, researched)
            if handing is not None:
                hand_over(self.db, handing, datetime.now(UTC))
            started = self.db.get_one(AgentSession, added.id)
            # The gate leaves a work item's start `held` or `starting`.
            state = "held" if started.state_code is SessionState.HELD else "starting"
            held = self.session_start_service.held(self.db, started)
        elif item.kind in WAITS:
            added = self._wait(project, session, item)
        else:
            added = self._prose(project, session, item, operation)
            path = (
                f"{project_folder(project)}/{self.db.get_one(Document, added.id).path}"
            )
        hung: list[Attachment] = []
        for carrying in carried:
            if isinstance(carrying, Attachment):
                self.attach_service.hang(added, [carrying])
                hung.append(carrying)
            else:
                hung.extend(
                    self.attach_service.attach(
                        added,
                        session,
                        carrying.copies,
                        environment_id=carrying.environment_id,
                    )
                )
        kind = self.db.get_one(ItemKind, added.kind_code)
        line = EffectLine(
            ADDED, f"{kind.name} · {self._title(added)}", item_id=added.id
        )
        self.effect_service.record(
            brain.session_id,
            tool_use_id,
            line,
            [
                Change(EffectKind.ADDED, item_id=added.id),
                *(
                    []
                    if replaced is None
                    else [Change(EffectKind.STOPPED, item_id=replaced.id)]
                ),
                *(
                    Change(EffectKind.ATTACHED, attachment_id=attachment.id)
                    for attachment in hung
                ),
            ],
        )
        return Added(added, path, state, held, line)

    def attach_file(
        self,
        brain: Brain,
        source: str,
        to: uuid.UUID | None,
        tool_use_id: str | None,
    ) -> Attached:
        """Outside material at `source`, `<environment>:<path>`, a file or a
        folder, copied into the record now as one batch with its source and
        hung on the item `to` names, or, with no `to` in a draft's definition
        chat, on nothing until Create project hangs it on the opening (F86.7,
        F36.6), as the worker's copy is made, its caps included. The call
        `tool_use_id`'s effect is one line for its files, "Attached · <title>",
        or "Attached · <folder>, <n> files".

        Raises:
            RecordNotFoundException: `to` names no item of the brain's
                project, or the source's environment is not the controller's.
            InvalidOperationException: no `to` outside a draft's definition
                chat; a file cannot be copied, nothing attached.
            ExternalServiceException: the controller did not answer, or
                refused for a reason of its own.
        """
        operation = f"attach {source}"
        item: Item | None = None
        if to is not None:
            item = self._item(brain, to)
        elif not self._in_definition_chat(brain):
            raise InvalidOperationException(
                operation, "it names no item to hang on: give `to`"
            )
        outside = self._outside(source, operation)
        self._project(brain)
        attachments = self.attach_service.attach(
            item,
            self.db.get_one(AgentSession, brain.session_id),
            outside.copies,
            environment_id=outside.environment_id,
        )
        line = EffectLine(
            ATTACHED,
            attached_label(outside.path, attachments),
            item_id=None if item is None else item.id,
        )
        self.effect_service.record(
            brain.session_id,
            tool_use_id,
            line,
            [
                Change(EffectKind.ATTACHED, attachment_id=attachment.id)
                for attachment in attachments
            ],
        )
        return Attached(attachments, line)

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
        if block_id.startswith(DRAFT_BLOCK):
            local_id = block_id.removeprefix(DRAFT_BLOCK)
            if not self._in_definition_chat(brain):
                raise InvalidOperationException(
                    f"answer block {block_id}",
                    f"`{DRAFT}` takes answers in its draft's definition chat alone",
                )
            document = self.db.scalars(
                select(Document).where(
                    Document.project_id == project.id,
                    Document.role_code == DocumentRole.DRAFT,
                )
            ).one()
            # The record's refusal names the block by the draft's row id,
            # which the brain does not hold.
            if not self.db.scalar(
                select(
                    exists().where(
                        Block.document_id == document.id, Block.local_id == local_id
                    )
                )
            ):
                raise RecordNotFoundException("Block", block_id)
            item_id, title = None, project.name or DRAFT
        else:
            item_uuid, local_id = _parts(block_id)
            item = self._item(brain, item_uuid)
            found = self.db.get(Document, item.id)
            if found is None:
                raise RecordNotFoundException("Block", block_id)
            document, item_id, title = found, item.id, self._title(item)
            block_id = f"{item.id}/{local_id}"
        self.record_service.answer(
            document,
            local_id,
            self._person(person),
            value,
            via=AnswerChannel.CHAT,
            note=note,
            to=to,
            session_id=brain.session_id,
        )
        block = self.db.scalars(
            select(Block).where(
                Block.document_id == document.id, Block.local_id == local_id
            )
        ).one()
        line = EffectLine(
            ANSWERED, f"{local_id} · {title}", item_id=item_id, block_id=block_id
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
        item_id: uuid.UUID,
        mark: Mark,
        person: str | None,
        tool_use_id: str | None,
        *,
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
        "Marked <mark> · <title>".

        Raises:
            RecordNotFoundException: the item is not of the brain's project,
                or no person has the handle.
            InvalidOperationException: Read or Reviewed without a person; a
                wait's mark with a person, or without a note, or a note on
                any other item; the record refuses the mark.
        """
        project = self._project(brain)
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

    def _prose(
        self,
        project: Project,
        session: AgentSession,
        item: AddItemRequestSchema,
        operation: str,
    ) -> Item:
        text = dsl.with_facts(
            item.markdown or "",
            step=item.step,
            urgent=item.urgent,
            addressee=item.for_,
            summary=item.summary,
        )
        if item.title is not None:
            text = dsl.with_title(text, item.title)
        faults = self.ingest_service.born_faults(project, text)
        if faults:
            raise InvalidOperationException(
                operation, f"its text holds faults: {listed(faults)}"
            )
        title = item.title if item.title is not None else dsl.parse(text).title
        # A text the title rule passes has a title (F29.2).
        assert title is not None
        return self.document_service.bear_item(project, item.kind, title, session, text)

    def _grants(self, operation: str) -> Mapping[bool, str]:
        """A worker's grants text by the switch's position, as the store's
        checkout holds it now (`switch_grants`), read through the controller."""
        grants = switch_grants(self.session_start_service.store_grants(self.db))
        if grants is None:
            raise InvalidOperationException(
                operation,
                f"the store's {GRANTS_FILE} holds no section `{GRANTS_SECTION}`,"
                " where a work item's grants text is read from",
            )
        return grants

    def _work(
        self,
        project: Project,
        item: AddItemRequestSchema,
        grants: Mapping[bool, str],
        operation: str,
    ) -> Item:
        # The shape check let no work item through without these.
        assert item.title is not None
        assert item.cwd is not None
        assert item.brief is not None
        task = None if item.step is None else self._task(project, item.step)
        granted = grants.get(project.autopilot)
        if granted is None:
            raise InvalidOperationException(
                operation,
                f"the section `{GRANTS_SECTION}` of the store's {GRANTS_FILE} holds"
                f" no text block under `{SWITCH_LABELS[project.autopilot]}`, the"
                " grants text the project's switch selects",
            )
        branch = topic_branch(project, task, item.title)
        if branch is None:
            raise InvalidOperationException(
                operation,
                "its title holds no letter or digit to name its topic branch by,"
                " and it serves no task: give it a title in words, or its `step`",
            )
        message = self.brief_service.work_item(
            project, item.brief, task, granted, branch
        )
        if item.environment is not None:
            work = self.session_start_service.start_work_in(
                self.db,
                project.id,
                item.environment,
                title=item.title,
                brief=item.brief,
                message=message,
                cwd=item.cwd,
                plan_task_id=item.step,
                agent=item.agent,
                model=item.model,
                reasoning_effort=item.reasoning_effort,
            )
        else:
            # The shape check let through a work item with one placement.
            assert item.repo is not None
            work = self.session_start_service.start_work(
                self.db,
                project.id,
                item.repo,
                title=item.title,
                brief=item.brief,
                message=message,
                cwd=item.cwd,
                plan_task_id=item.step,
                agent=item.agent,
                model=item.model,
                reasoning_effort=item.reasoning_effort,
            )
        return self.db.get_one(Item, work.id)

    def _replaced(self, brain: Brain, item_id: uuid.UUID) -> Item:
        """The work item `add_item`'s `replaces` names, of the brain's
        project and a worker's run, read before the project's lock: a job,
        Pilot's own, takes no close, as `SessionStartService.close` refuses
        it."""
        replaced = self._item(brain, item_id)
        work = self.db.get(Work, replaced.id)
        if work is None:
            raise InvalidOperationException(
                f"close {self._title(replaced)}", "it is no work item"
            )
        if work.session_kind_code == JOB:
            raise InvalidOperationException(
                f"close {self._title(replaced)}", PILOTS_OWN
            )
        return replaced

    def _inherited(
        self, item: AddItemRequestSchema, replaced: Item, operation: str
    ) -> AddItemRequestSchema:
        """`item` with each of `INHERITED` it leaves out taken from the work
        item it replaces, as that one's run holds it (P-543): its `cwd`, its
        `model` and its `reasoning_effort`, none where its placement named
        none, and its placement as one, taken only where `item` names neither
        `repo` nor `environment`: the repository it was placed by, never the
        environment such a run holds once started, else the environment it
        was placed in by name (DB 344). Its `agent` is the item's own.

        Raises:
            InvalidOperationException: neither is given and the run replaced
                holds neither.
        """
        run = self.db.get_one(AgentSession, replaced.id)
        taken: dict[str, str | None] = {}
        if item.cwd is None:
            taken["cwd"] = run.cwd
        if item.model is None:
            taken["model"] = run.model
        if item.reasoning_effort is None:
            taken["reasoning_effort"] = run.reasoning_effort
        if item.repo is None and item.environment is None:
            repo = self.db.get_one(Work, replaced.id).repo
            if repo is not None:
                taken["repo"] = repo
            elif run.environment_id is not None:
                taken["environment"] = run.environment_id
            else:
                raise InvalidOperationException(
                    operation,
                    f"a {item.kind} item names exactly one of `repo` and `environment`",
                )
        return item.model_copy(update=taken)

    def _close_replaced(self, replaced: Item, reason: str | None) -> None:
        """The work item `add_item`'s `replaces` names (`_replaced`), closed
        for good by Pilot with the call's `reason`, as `stop_work` with a
        reason closes it, before the new one's start (DB 650)."""
        # The shape check let no `replaces` through without its reason.
        assert reason is not None
        self.session_start_service.close(
            self.db, replaced.id, self._pilot(), reason=reason
        )

    def _wait(
        self, project: Project, session: AgentSession, item: AddItemRequestSchema
    ) -> Item:
        # The shape check let no wait through without its title and fields.
        assert item.title is not None
        task = None if item.step is None else self._task(project, item.step).task_id
        if item.kind == CARD_WAIT:
            assert item.cards is not None
            assert item.states is not None
            return self.wait_service.add_card_wait(
                project, session, item.title, item.cards, item.states, task
            )
        assert item.due_at is not None
        return self.wait_service.add_timed_wait(
            project, session, item.title, item.due_at, task
        )

    def _task(self, project: Project, task_id: str) -> PlanTask:
        """The project's plan task `task_id`, not removed."""
        task = self.db.scalars(
            select(PlanTask).where(
                PlanTask.project_id == project.id,
                PlanTask.task_id == task_id,
                PlanTask.removed_at.is_(None),
            )
        ).one_or_none()
        if task is None:
            raise RecordNotFoundException("Plan task", f"{project.id}/{task_id}")
        return task

    def _carried(
        self, brain: Brain, refs: Sequence[str], operation: str
    ) -> list[Attachment | _Outside]:
        """What `add_item` hangs on its item, in the call's order: each
        attachment made, and each source's material read, its sources' files
        under the caps of one call together, as one attach call's are."""
        carried: list[Attachment | _Outside] = []
        files = size = 0
        for ref in refs:
            if _is_id(ref):
                carried.append(self._attachment(brain, ref))
                continue
            outside = self._outside(ref, operation)
            files += len(outside.copies)
            size += sum(len(copy.content) for copy in outside.copies)
            if files > MAX_CALL_FILES:
                raise InvalidOperationException(
                    operation,
                    f"its material is {files} files, over the {MAX_CALL_FILES}"
                    "-file cap of one call",
                )
            if size > MAX_CALL_SIZE:
                raise InvalidOperationException(
                    operation,
                    f"its material is over the {MAX_CALL_SIZE}-byte cap of one call",
                )
            carried.append(outside)
        return carried

    def _attachment(self, brain: Brain, attachment_id: str) -> Attachment:
        attachment = self.db.get(Attachment, uuid.UUID(attachment_id))
        if attachment is None or attachment.project_id != brain.project_id:
            raise RecordNotFoundException("Attachment", attachment_id)
        return attachment

    def _outside(self, source: str, operation: str) -> _Outside:
        """The material at `source`, read through the controller from its
        environment, whose row is made on Pilot's first touch of it."""
        environment_id, path = source_parts(source)
        try:
            self.environment_service.ensure_environment(self.db, environment_id)
        except ControllerProblem as problem:
            if problem.problem_type is not ControllerProblemType.NOT_FOUND:
                raise
            raise RecordNotFoundException("Environment", environment_id) from problem
        return _Outside(
            environment_id,
            path,
            material(self.controller_client(), environment_id, path, operation),
        )

    def _project(self, brain: Brain) -> Project:
        """The brain's project, its row locked until the transaction ends,
        then its Session's, before any Document's: a store save of the
        brain's takes its Session's row before its Document's
        (`IngestService`)."""
        project = self.db.scalars(
            select(Project)
            .where(Project.id == brain.project_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        ).one()
        self.db.execute(
            select(AgentSession.id)
            .where(AgentSession.id == brain.session_id)
            .with_for_update()
        )
        return project

    def _in_definition_chat(self, brain: Brain) -> bool:
        """Whether the brain is its draft's definition chat, the one session
        that answers the draft's asks and attaches on nothing (F47.4,
        F36.6)."""
        return (
            self.db.scalar(
                select(Chat.id)
                .join(Project, Project.id == Chat.project_id)
                .where(
                    Chat.id == brain.session_id,
                    Chat.kind_code == ChatKind.DEFINITION,
                    Project.state_code == ProjectState.DRAFT,
                )
            )
            is not None
        )

    def _item(self, brain: Brain, item_id: uuid.UUID) -> Item:
        item = self.db.get(Item, item_id)
        if item is None or item.project_id != brain.project_id:
            raise RecordNotFoundException("Item", str(item_id))
        return item

    def _person(self, handle: str) -> User:
        person = self.db.scalars(
            select(User).where(User.handle == handle, User.kind_code == UserKind.PERSON)
        ).one_or_none()
        if person is None:
            raise RecordNotFoundException("Person", handle)
        return person

    def _pilot(self) -> User:
        return self.db.scalars(
            select(User).where(User.kind_code == UserKind.AGENT)
        ).one()

    def _title(self, item: Item) -> str:
        """The item as its effect line names it: its title, else a registered
        document's file name, which its line shows (F35)."""
        if item.title is not None:
            return item.title
        document = self.db.get_one(Document, item.id)
        # Every item but a registered document is born titled (DB decision 50).
        assert document.source_path is not None
        return PurePosixPath(document.source_path).name

    def _turn_in_flight(self, brain: Brain) -> int:
        """The brain's Turn in flight; the gate's refusal once it has ended."""
        turn_id = self.db.scalar(
            select(Turn.id)
            .where(Turn.session_id == brain.session_id, Turn.ended_at.is_(None))
            .order_by(Turn.seq.desc())
            .limit(1)
        )
        if turn_id is None:
            raise AuthorizationException(no_turn(Surface.STORE, brain.session_id))
        return turn_id


def _shape_refusal(kind: str, given: set[str]) -> str | None:
    """Why `add_item` refuses an item of `kind` given the fields `given`, by
    their names on the wire; None for one it takes. A work item that names
    `replaces` needs neither `cwd` nor a placement, which it takes from the
    one it replaces where it leaves them out."""
    if kind not in NEEDED and "title" not in given and "markdown" not in given:
        return "it has no title: give `title`, or `markdown` that gives one"
    own = WORK_FIELDS if kind == WORK else WAIT_FIELDS.get(kind, PROSE_FIELDS)
    taken = [field for field in FORMS_FIELDS if field in given and field not in own]
    if taken:
        return f"a {kind} item takes no {_fields(taken)}"
    # A work item that names `replaces` takes what it leaves out of these
    # from the one it replaces (`_inherited`).
    inherits = INHERITED if kind == WORK and "replaces" in given else ()
    missing = [
        field
        for field in NEEDED.get(kind, ())
        if field not in given and field not in inherits
    ]
    if missing:
        return f"a {kind} item needs {_fields(missing)}"
    placements = len(given.intersection(PLACEMENTS))
    if kind == WORK and (placements > 1 or (placements == 0 and not inherits)):
        return f"a {kind} item names exactly one of `repo` and `environment`"
    if "replaces" in given and "reason" not in given:
        return (
            f"a {kind} item that names `replaces` needs `reason`, why the item it"
            " replaces is closed for good"
        )
    if "reason" in given and "replaces" not in given:
        return f"a {kind} item takes `reason` only with `replaces`"
    return None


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


def _fields(names: Sequence[str]) -> str:
    return ", ".join(f"`{name}`" for name in names)


def _is_id(ref: str) -> bool:
    """Whether an attachment `add_item` names is one already made, by its id,
    rather than a source."""
    try:
        uuid.UUID(ref)
    except ValueError:
        return False
    return True


def _parts(block_id: str) -> tuple[uuid.UUID, str]:
    """A block's id, `<item id>/<local id>` (TD §4.9), as its two parts."""
    item, _, local = block_id.partition("/")
    return uuid.UUID(item), local
