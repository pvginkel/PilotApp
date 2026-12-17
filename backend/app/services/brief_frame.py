"""The briefs' first layer (design 3 §5.2): the frame every brief shares, the
lines that stand at its head, the switch, the pause and the finish, and the
project's state as the record holds it (`BriefService`)."""

import uuid
from collections.abc import Collection, Sequence
from datetime import datetime

import pilot_dsl as dsl
from sqlalchemy import ColumnElement, func, select
from sqlalchemy.orm import Session, aliased

from app.engine.permalinks import project_link, stage_link
from app.engine.plan import PlanService
from app.engine.views import utc_time
from app.models import (
    Block,
    Document,
    Item,
    PilotNote,
    PlanNote,
    PlanNoteReference,
    PlanTask,
    Project,
    ProjectTransition,
    User,
    Wait,
    WaitFiring,
    Work,
)
from app.models import Session as AgentSession
from app.models.reference import (
    DocumentRole,
    ProjectState,
    TaskStatus,
    TransitionKind,
    UserKind,
)
from app.services.project_uses import project_folder

CHAT_SKILL = "/chat"
CREATE_SKILL = "/create"
PLAN_SKILL = "/plan"
PRE_RULE_SKILL = "/pre-rule"

TASKS_HEADING = (
    "The plan's tasks not done, in its order, as `pilot.py plan task list` prints them:"
)
ITEMS_HEADING = "The open items, as `pilot.py items list --open` prints them:"
NOTES_HEADING = "The open plan notes, whole, as `pilot.py plan note list` prints them:"
HANDBOOK_HEADING = "The project's handbook, handbook.md, whole:"

PROJECT_LINK = "The project's link:"
"""How the line with the project's link opens, in a brief's frame and a
worker's trailer (§5.2, §5.4; F185.4)."""
STAGE_ADDRESS = "The stage's address:"
"""How the line with the stage's address opens in a brief on no project."""

UNATTENDED_PROJECT = (
    "Unattended: Pilot finishes and archives this project itself; nobody is"
    " asked whether to finish it."
)
"""The line after the switch's in every brief that carries the switch, while
the project is unattended (§5.3, the plan skill under the unattended flag;
F151.4, D241)."""

HOMELESS_HEADING = (
    "Deferrals without a home (a note names none of these blocks — write one,"
    " or answer the block anew in a new item):"
)

type Group = Sequence[str | None]
"""Lines of a brief kept together; one that does not hold is None."""


class FrameLayer:
    """Composes a brief's frame, its standing lines and the project's state
    from the record."""

    def __init__(self, db: Session, plan_service: PlanService, base_url: str) -> None:
        """`base_url` is the stage's address, without a trailing slash, the
        base of the link every brief carries."""
        self.db = db
        self.plan_service = plan_service
        self.base_url = base_url

    def _frame(
        self,
        skill: str,
        kind: str,
        project: Project | None,
        at: datetime,
        *groups: Group,
    ) -> str:
        """§5.2's frame: the skill line alone, so that Claude Code loads the
        skill and hands it the rest; the kind, the project, where there is
        one, and the stamp in one line, and under it the project's link, or
        on no project the stage's address (`_address`); then each group that
        holds a line, a blank line between two."""
        named: tuple[str | None, ...] = ()
        if project is not None:
            named = (
                None if project.name is None else f'project "{project.name}"',
                project_folder(project),
            )
        head = " · ".join(
            part
            for part in ("Pilot's brief", kind, *named, utc_time(at))
            if part is not None
        )
        blocks = [skill, f"{head}\n{self._address(project)}"]
        for group in groups:
            lines = [line for line in group if line is not None]
            if lines:
                blocks.append("\n".join(lines))
        return "\n\n".join(blocks)

    def _address(self, project: Project | None) -> str:
        """The line a thing's link is written from (§5.2; F185.4): the
        project's link, `https://<stage>/projects/<folder>/`, its folder
        `draft-<number>` while a draft; on no project the stage's address,
        `https://<stage>/projects/`, before which a link puts its project's
        folder."""
        if project is None:
            return f"{STAGE_ADDRESS} {stage_link(self.base_url)}"
        return f"{PROJECT_LINK} {self._project_link(project)}"

    def _project_link(self, project: Project) -> str:
        return f"{project_link(self.base_url, project)}/"

    def _handbook(self, project: Project) -> str | None:
        """The project's handbook as published; None where it is blank."""
        handbook = self.db.scalar(
            select(Document.published_text).where(
                Document.project_id == project.id,
                Document.role_code == DocumentRole.HANDBOOK,
            )
        )
        return handbook if handbook is not None and handbook.strip() else None

    def _pause(self, project: Project) -> str | None:
        if not project.paused:
            return None
        since = self.db.scalar(
            select(func.max(ProjectTransition.at)).where(
                ProjectTransition.project_id == project.id,
                ProjectTransition.kind_code == TransitionKind.PAUSED,
            )
        )
        # A project is paused by its `paused` transition alone.
        assert since is not None
        return (
            f"The project is paused since {utc_time(since)}: anything you start"
            " is held until it resumes — say so."
        )

    def _create_paused(self, project: Project) -> str | None:
        """The setup's line while Create's pause stands: the project paused,
        its latest pause Pilot's, since Pilot pauses a project at its Create
        alone and a resume ends that pause for good (D083); None otherwise,
        a person's pause included."""
        if not project.paused:
            return None
        by = self.db.scalars(
            select(User.kind_code)
            .join(ProjectTransition, ProjectTransition.by_user_id == User.id)
            .where(
                ProjectTransition.project_id == project.id,
                ProjectTransition.kind_code == TransitionKind.PAUSED,
            )
            .order_by(ProjectTransition.id.desc())
            .limit(1)
        ).one_or_none()
        if by is not UserKind.AGENT:
            return None
        return (
            "Create project paused the project: every work item you add is held"
            " until a person resumes it."
        )

    def _trigger_paused(self, project: Project, triggered: datetime) -> str | None:
        """§5.2's pause line of a job whose trigger at `triggered` came while
        the project was paused: that pause, from its start to the resume that
        let the job go on, and that the record moved on meanwhile (F141.4);
        None for one that came while it was not."""
        paused = self.db.scalars(
            select(ProjectTransition)
            .where(
                ProjectTransition.project_id == project.id,
                ProjectTransition.kind_code == TransitionKind.PAUSED,
                ProjectTransition.at <= triggered,
            )
            .order_by(ProjectTransition.id.desc())
            .limit(1)
        ).one_or_none()
        if paused is None:
            return None
        resumed = self.db.scalars(
            select(ProjectTransition)
            .where(
                ProjectTransition.project_id == project.id,
                ProjectTransition.kind_code == TransitionKind.RESUMED,
                ProjectTransition.id > paused.id,
            )
            .order_by(ProjectTransition.id)
            .limit(1)
        ).one_or_none()
        # The gate briefs no job while its project is paused.
        assert resumed is not None
        if resumed.at <= triggered:
            return None
        return (
            f"Paused {utc_time(paused.at)} to {utc_time(resumed.at)}: this job's"
            " trigger happened while the project was paused; the record moved on"
            " meanwhile."
        )

    def _finish(self, project: Project) -> str:
        finished = self.db.scalar(
            select(func.max(ProjectTransition.at)).where(
                ProjectTransition.project_id == project.id,
                ProjectTransition.kind_code == TransitionKind.FINISHED,
            )
        )
        # A project is finished by its `finished` transition alone.
        assert finished is not None
        return (
            f"This project is finished ({utc_time(finished)}): you read only — no"
            " `pilot-store`, nothing under `/work` you can write. Answer from the"
            " tree, the records and the fleet tools; what you would change, say so"
            " and name who can."
        )

    def _state(
        self,
        project: Project,
        job: Work | None = None,
        returns: Collection[str] | None = None,
    ) -> list[Group]:
        """The project's state as the record holds it when the brief is
        composed, each part as `pilot.py` prints its listing, so that the
        brain meets one shape whichever it reads: a job's seqs (`_seqs`);
        the plan's tasks not done, with their status; the open items; every
        open note whole, then, for a job on the tasks `returns`, the notes it
        returns to, those tasks' and the plan's own (F57.4), and the
        deferrals without a home (F79.3; DB 214), which a finished project's
        leaves out, its sessions reading only (F5.5); then the handbook
        whole."""
        notes = self._open_notes(project)
        noted: list[str | None] = [*self._noted(notes)]
        if returns is not None:
            noted.append(_return_list(notes, returns))
        if project.state_code is not ProjectState.FINISHED:
            noted.extend(self._homeless(project))
        handbook = self._handbook(project)
        return [
            [] if job is None else [self._seqs(job)],
            self._tasks(project, notes),
            self._open_items(project),
            noted,
            [] if handbook is None else [HANDBOOK_HEADING, handbook.rstrip()],
        ]

    def _seqs(self, job: Work) -> str:
        """The job's own seq and that of the item its trigger names: its
        trigger Item, an offer's the item its Pilot Note is on; the setup's
        names none."""
        own = self.db.get_one(Item, job.id).seq
        named = job.trigger_item_id
        if job.trigger_note_id is not None:
            named = self.db.get_one(PilotNote, job.trigger_note_id).item_id
        if named is None:
            return f"This job is seq {own} on the timeline."
        return (
            f"This job is seq {own} on the timeline; the item its trigger names,"
            f" seq {self.db.get_one(Item, named).seq}."
        )

    def _tasks(self, project: Project, notes: Sequence[PlanNote]) -> list[str]:
        """The plan's tasks not done, in its order, each with its status and
        its open notes' ids, as `pilot.py plan task list` prints them."""
        lines = []
        for task in self.db.scalars(
            select(PlanTask)
            .where(
                PlanTask.project_id == project.id,
                PlanTask.removed_at.is_(None),
                PlanTask.status_code != TaskStatus.DONE,
            )
            .order_by(PlanTask.position)
        ):
            line = f"{task.task_id} · {task.status_code.value} · {task.title}"
            ids = [note.note_id for note in notes if note.plan_task_id == task.task_id]
            if ids:
                line += " · notes " + ", ".join(ids)
            lines.append(line)
        return [TASKS_HEADING, *lines] if lines else []

    def _open_items(self, project: Project) -> list[str]:
        """The project's open items, as `pilot.py items list --open` prints
        them (`_item_lines`)."""
        lines = self._item_lines(Item.project_id == project.id, Item.done_at.is_(None))
        return [ITEMS_HEADING, *lines] if lines else []

    def _item_lines(self, *where: ColumnElement[bool]) -> list[str]:
        """The items `where` holds for, in timeline order, each as `pilot.py
        items list` prints it from `timeline.json` (`ViewService.timeline`):
        seq, kind, title, open or its close, an open work item's Session's
        state, its addressee and its step, urgent, a wait's watch and firings,
        a closed wait's or work item's note, its document's path, none before
        its text is read, and its id."""
        closer = aliased(User)
        rows = self.db.execute(
            select(
                Item,
                Document.path,
                Document.published_hash,
                User.handle,
                closer.handle,
                Wait,
                Work.done_note,
                AgentSession.state_code,
            )
            .outerjoin(Document, Document.id == Item.id)
            .outerjoin(User, User.id == Item.for_user_id)
            .outerjoin(closer, closer.id == Item.done_by_user_id)
            .outerjoin(Wait, Wait.id == Item.id)
            .outerjoin(Work, Work.id == Item.id)
            .outerjoin(AgentSession, AgentSession.id == Work.id)
            .where(*where)
            .order_by(Item.seq)
        ).all()
        fired = {
            wait_id: (count, pending)
            for wait_id, count, pending in self.db.execute(
                select(
                    WaitFiring.wait_id,
                    func.count(),
                    func.count().filter(WaitFiring.job_id.is_(None)),
                )
                .where(
                    WaitFiring.wait_id.in_(
                        [row.Wait.id for row in rows if row.Wait is not None]
                    )
                )
                .group_by(WaitFiring.wait_id)
            )
        }
        lines = []
        for item, path, published, handle, done_by, wait, work_note, state in rows:
            parts = [str(item.seq), item.kind_code, item.title or "(no title)"]
            if item.done_at is None:
                parts.append("open")
                if state is not None:
                    parts.append(state.value)
            else:
                by = "" if done_by is None else f" by {done_by}"
                parts.append(
                    f"done {utc_time(item.done_at)} ({item.done_cause_code}{by})"
                )
            if handle is not None:
                parts.append(f"for {handle}")
            if item.plan_task_id is not None:
                parts.append(f"step {item.plan_task_id}")
            if item.urgent:
                parts.append("urgent")
            if wait is not None:
                count, pending = fired.get(wait.id, (0, 0))
                parts.extend(
                    _watched(wait, count, pending if item.done_at is None else 0)
                )
            note = work_note if wait is None else wait.done_note
            if item.done_at is not None and note is not None:
                parts.append(f"note: {' '.join(note.split())}")
            parts.append("no document" if published is None else path)
            parts.append(str(item.id))
            lines.append(" · ".join(parts))
        return lines

    def _open_notes(self, project: Project) -> list[PlanNote]:
        """The project's open plan notes: the tasks' in the plan's order,
        then the plan's own, each in the order made."""
        return list(
            self.db.scalars(
                select(PlanNote)
                .outerjoin(
                    PlanTask,
                    (PlanTask.project_id == PlanNote.project_id)
                    & (PlanTask.task_id == PlanNote.plan_task_id),
                )
                .where(PlanNote.project_id == project.id, PlanNote.deleted_at.is_(None))
                .order_by(
                    PlanNote.plan_task_id.is_(None),
                    PlanTask.position.nulls_last(),
                    PlanNote.id,
                )
            )
        )

    def _noted(self, notes: Sequence[PlanNote]) -> list[str]:
        """The open notes whole, as `pilot.py plan note list` prints them:
        each its id, its task or the plan, and its summary, then its content
        and each block it names, with its item's title and its answer as it
        stands, indented under it."""
        refs: dict[int, list[str]] = {}
        parsed: dict[uuid.UUID, dsl.ParsedDocument] = {}
        for note_id, local_id, item_id, title, text in self.db.execute(
            select(
                PlanNoteReference.plan_note_id,
                Block.local_id,
                Item.id,
                Item.title,
                Document.published_text,
            )
            .join(Block, Block.id == PlanNoteReference.block_id)
            .join(Document, Document.id == Block.document_id)
            .join(Item, Item.id == Document.id)
            .where(PlanNoteReference.plan_note_id.in_([note.id for note in notes]))
            .order_by(Block.id)
        ):
            # A Block is of its Document's published text
            # (`design/database/physical-appendix.md`, Derived caches).
            assert text is not None
            if item_id not in parsed:
                parsed[item_id] = dsl.parse(text)
            document = parsed[item_id]
            block = next(
                block for block in document.blocks if block.local_id == local_id
            )
            refs.setdefault(note_id, []).append(
                f"    {item_id}/{local_id} · {title or document.title or '(no title)'}"
                f" · {_answer_line(block)}"
            )
        lines = []
        for note in notes:
            on = "plan" if note.plan_task_id is None else note.plan_task_id
            lines.append(f"{note.note_id} · {on} · {note.summary}")
            lines.extend(f"    {line}" for line in note.content.splitlines())
            lines.extend(refs.get(note.id, []))
        return [NOTES_HEADING, *lines] if lines else []

    def _homeless(self, project: Project) -> list[str]:
        """The deferrals without a home, as the hook's check prints them
        (F79.3; DB 214)."""
        homeless = self.plan_service.homeless_deferrals(project)
        if not homeless:
            return []
        return [
            HOMELESS_HEADING,
            *(
                f"- {deferral.block} in {deferral.document}"
                f" ({deferral.title or ''}), to: {deferral.to}"
                for deferral in homeless
            ),
        ]


def _given(via: str | None) -> bool:
    """Whether a block's `via` is in its file: the app's is the line's
    absence (FM §4)."""
    return via is not None and via != dsl.AnswerChannel.APP


def _return_list(notes: Sequence[PlanNote], tasks: Collection[str]) -> str | None:
    """The line naming the open notes a job on `tasks` returns to (F57.4):
    those tasks' and the plan's own, in `notes`' order; None for none."""
    returned = [
        note.note_id
        for note in notes
        if note.plan_task_id is None or note.plan_task_id in tasks
    ]
    if not returned:
        return None
    whose = (
        f"the open notes of task {', '.join(tasks)} and the plan's own"
        if tasks
        else "the plan's own open notes"
    )
    return f"Your return list, {whose}: {', '.join(returned)}."


def _answer_line(block: dsl.Block) -> str:
    """A block's answer as it stands, as `pilot.py plan note list` prints
    it: `answer: v4 by ada`, `answer: deferred → t5 by agent`, `done: <at>
    by ada`, its `via` where given, or `no answer`."""
    parts = []
    if block.answer is not None:
        parts.append(
            f"answer: {block.answer}" + ("" if block.to is None else f" → {block.to}")
        )
    if block.done is not None:
        parts.append(f"done: {utc_time(block.done)}")
    if not parts:
        return "no answer"
    line = " · ".join(parts)
    if block.by is not None:
        line += f" by {block.by}"
    if _given(block.via):
        line += f" via {block.via}"
    return line


def _watched(wait: Wait, fired: int, pending: int) -> list[str]:
    """A wait's part of its item's line, as `pilot.py items list` prints
    it: when it is due or what it watches, then its firings counted and the
    `pending` no run has taken yet, a closed wait's line given none."""
    if wait.due_at is not None:
        on = f"due {utc_time(wait.due_at)}"
    else:
        # A card wait has its two lists (DB 186, 187).
        assert wait.cards is not None and wait.states is not None
        on = f"on {', '.join(wait.cards)} for {', '.join(wait.states)}"
    count = f"{fired} firing{'' if fired == 1 else 's'}" if fired else "no firings"
    if pending:
        count += f", {pending} pending"
    return [on, count]


def _unattended(project: Project) -> str | None:
    """`UNATTENDED_PROJECT` while the project is unattended (F151.4)."""
    return UNATTENDED_PROJECT if project.unattended else None


def _switch(project: Project) -> str:
    """The state the session is briefed under, which it keeps (F54.7)."""
    if project.autopilot:
        return (
            "Auto pilot: on — the granted column holds for this session"
            " (rules/grants.md)."
        )
    return (
        "Auto pilot: off — the granted column asks for this session (rules/grants.md)."
    )
