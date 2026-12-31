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
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal

import pilot_dsl as dsl
from sqlalchemy import select

from app.agents.calls import EnvironmentAnswer
from app.engine.attachments import MAX_CALL_FILES, MAX_CALL_SIZE, Copy
from app.engine.documents import listed
from app.exceptions import InvalidOperationException, RecordNotFoundException
from app.models import Attachment, Document, Item, ItemKind, PlanTask, Project, Work
from app.models import Session as AgentSession
from app.models.reference import EffectKind, SessionState
from app.schemas.pilot_store import AddItemRequestSchema, source_parts
from app.services.brief_service import (
    GRANTS_SECTION,
    SWITCH_LABELS,
    switch_grants,
    topic_branch,
)
from app.services.controller_problems import ControllerProblem, ControllerProblemType
from app.services.effect_service import Change, EffectLine
from app.services.handing import hand_over, sides
from app.services.pilot_store_asks import ADDED
from app.services.pilot_store_brain import JOB, Brain
from app.services.pilot_store_notes import NotesLayer
from app.services.pilot_work_service import ATTACHED, attached_label, material
from app.services.project_uses import project_folder
from app.services.session_scope import GRANTS_FILE
from app.services.session_start_stops import PILOTS_OWN
from app.services.start_gate import Held
from app.services.wait_service import CARD_WAIT, TIMED_WAIT, WAITS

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
    first_told: EnvironmentAnswer | None
    """What Agents says of the environment where this touches it for the first time,
    for its copy."""


class PilotStoreService(NotesLayer):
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
        # What Agents is asked, it is asked before anything is written and before the
        # project's lock, each ask between two transactions. The copies are made by
        # the answers in the one that writes.
        told: list[EnvironmentAnswer] = []
        if item.environment is not None:
            told.append(
                self.session_start_service.named_environment(self.db, item.environment)
            )
        # The store's grants are the controller's to read.
        grants = self._grants(operation) if item.kind == WORK else None
        carried = self._carried(brain, item.attachments, operation)
        told += [
            carrying.first_told
            for carrying in carried
            if isinstance(carrying, _Outside) and carrying.first_told is not None
        ]
        for answer in told:
            self.environment_copies.take(self.db, answer)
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
        if outside.first_told is not None:
            self.environment_copies.take(self.db, outside.first_told)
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
        """The material at `source`, read through Agents from its environment. On
        Pilot's first touch of that, Agents is asked of it first, for which the
        transaction ends (`EnvironmentCopies.first_told`): the caller has written
        nothing yet, and makes the copy by the answer."""
        environment_id, path = source_parts(source)
        try:
            first_told = self.environment_copies.first_told(self.db, environment_id)
        except ControllerProblem as problem:
            if problem.problem_type is not ControllerProblemType.NOT_FOUND:
                raise
            raise RecordNotFoundException("Environment", environment_id) from problem
        return _Outside(
            environment_id,
            path,
            material(self.agents, environment_id, path, operation),
            first_told,
        )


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
