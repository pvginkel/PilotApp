"""The brief of the job after a worker's turn, and of the job after a
clarification run's (design 3 §5.3): the run's line, what it registered or its
final text, the files attached, the debrief its session gave, and the claimed
actions and the researched blocks it was given (`BriefService`)."""

import uuid
from collections.abc import Sequence
from datetime import datetime

import pilot_dsl as dsl
from sqlalchemy import Select, func, select
from sqlalchemy.orm import aliased

from app.engine import claims, researches
from app.engine.debriefs import of_notice, stage_times
from app.engine.paths import JOURNAL
from app.engine.views import utc_time
from app.models import (
    Block,
    ClaimAssignment,
    ClarificationRun,
    DebriefEntry,
    Document,
    Item,
    ItemAttachment,
    PlanTask,
    Project,
    ResearchAssignment,
    Work,
)
from app.models import Session as AgentSession
from app.models.reference import DocumentRole, RecordKind
from app.services.brief_frame import (
    PLAN_SKILL,
    PRE_RULE_SKILL,
    FrameLayer,
    _given,
    _switch,
    _unattended,
)
from app.services.clarification_service import Clarification, of_pass
from app.services.session_record_service import read_records
from app.services.turn_end_read_service import READ_FAILED
from app.services.working_on import holds
from app.services.working_on_reading import Reading

DEBRIEF_HEADING = "The stage session's debrief, as given:"
ENTRIES_HEADING = (
    "The debrief's entries, each whole and as given, in the order given, under its"
    " section, round, role and time:"
)
FIGURES_HEADING = "The loop's figures, as given:"
STAGE_TIMES_HEADING = (
    "The work items the debrief's notice carries, each with the time its stage"
    " took, its turns summed:"
)
JOURNAL_HEADING = f"The project's journal, {JOURNAL}, whole:"
JOURNAL_EMPTY = f"The project's journal: {JOURNAL}, empty."

HANDED_BACK = "handed back to the operator: leave it to them"
"""How a claimed or researched block's line in a job's brief ends once the
reading handed it back to the person (`working_on`)."""

ASKS_NOTHING = (
    "This pass asks nothing: what is still unclear is the operator's, the"
    " clarification beside the ask."
)
"""The last line of the writer-answered brief (design 3 §5.3; DB 256)."""


class WorkerTurnLayer(FrameLayer):
    """Composes the briefs of the jobs after a worker's turn, and their lines
    on the run."""

    def _worker_turn_ended(
        self,
        project: Project,
        work: Work,
        run_id: uuid.UUID,
        triggered: datetime,
        at: datetime,
    ) -> str:
        """The job after the turn of the worker's run `run_id` (design 3 D2):
        `/pre-rule` where the run left the pass something, a document it
        registered, a debrief or a block it researched, else `/plan`, under
        the same kind line; then the switch, the pause that stands, which
        lets the read of a document go on (`pause_lets_through`), and the one
        its trigger came in (`_trigger_paused`); then the work item's line,
        the documents the run registered in the order registered, each
        published or its read failed with the reason the read recorded, else
        that it registered nothing and the whole text its turn ended with,
        which the line then leaves out (P-291), the files attached on the
        work item, the stage's full debrief with the project's journal
        (`_debriefed`), and the claimed actions it was given (`_given`) and
        the blocks it researched (`_researched`); then the project's state,
        whose every open note the pass takes (F57.4), or `/plan` where the job
        opens on it, and the handbook."""
        registered = self._registered(run_id)
        debriefed = self._debriefed(project, run_id)
        researched = self._researched(run_id)
        lines: list[str | None] = [self._run_line(run_id, last_line=bool(registered))]
        if registered:
            lines.extend(registered)
        else:
            lines.extend(self._registered_nothing(run_id))
        lines.append(self._attached(run_id))
        lines.extend(debriefed)
        lines.extend(self._given(run_id))
        lines.extend(researched)
        return self._frame(
            PRE_RULE_SKILL if registered or debriefed or researched else PLAN_SKILL,
            "a worker's turn ended",
            project,
            at,
            [
                _switch(project),
                _unattended(project),
                self._pause(project),
                self._trigger_paused(project, triggered),
            ],
            lines,
            *self._state(project, work),
        )

    def _writer_answered(
        self,
        project: Project,
        work: Work,
        run: ClarificationRun,
        triggered: datetime,
        at: datetime,
    ) -> str:
        """The job after the turn of the clarification run `run` (design 3
        §5.3, *The writer answered*; DB 256): `/pre-rule`, then the run's
        line, naming the work item whose conversation it resumed, and per
        document its pass asked about, in timeline order, the questions as
        asked and the writer's answer as the document records it
        (`_clarified`); then the files attached on the run and what it
        registered, as any run's, and that this pass asks nothing, and the
        full debrief its session gave, with the project's journal
        (`_debriefed`); then the project's state and the handbook."""
        item = self.db.get_one(Item, run.id)
        worker_id = self.db.get_one(Work, run.pass_id).trigger_item_id
        # A clarification run's pass is the job after a worker's turn (DB 254),
        # and the run is done at its turn's end when its job is placed.
        assert worker_id is not None and item.done_at is not None
        worker = self.db.get_one(Item, worker_id)
        head = (
            f'The clarification run: "{item.title}" ({item.id}), of the work item'
            f' "{worker.title}" ({worker.id})'
        )
        if worker.plan_task_id is not None:
            head += f", task {worker.plan_task_id}"
        lines: list[str | None] = [f"{head}; its turn ended {utc_time(item.done_at)}."]
        for clarification in of_pass(self.db, run.pass_id):
            lines.extend(self._clarified(clarification))
        lines.append(self._attached(run.id))
        registered = self._registered(run.id)
        if registered:
            lines.extend([*registered, ASKS_NOTHING])
        else:
            lines.append(f"Registered this run: nothing. {ASKS_NOTHING}")
        lines.extend(self._debriefed(project, run.id))
        return self._frame(
            PRE_RULE_SKILL,
            "the writer answered",
            project,
            at,
            [
                _switch(project),
                _unattended(project),
                self._pause(project),
                self._trigger_paused(project, triggered),
            ],
            lines,
            *self._state(project, work),
        )

    def _clarified(self, clarification: Clarification) -> list[str]:
        """A document's clarification as the writer-answered brief gives it:
        when it was first asked and the document, each question with its
        block's local id and its section's heading, then the writer's answer
        as recorded on the document (DB 257): per block where the reply kept
        the asked headings, else whole, quoted; none where the run's turn
        ended with no text."""
        document = self.db.get_one(Document, clarification.item_id)
        # A Writer Question is asked about a Block of a published text.
        assert document.published_text is not None
        sections = {
            block.local_id: block.section.heading
            for block in dsl.parse(document.published_text).blocks
            if block.section is not None
        }
        lines = [
            f"Asked {utc_time(clarification.asked_at)} on {document.path}"
            f" ({document.id}):"
        ]
        for each in clarification.questions:
            section = sections.get(each.local_id)
            named = each.local_id if section is None else f'{each.local_id} "{section}"'
            lines.append(f"- {named}: {each.question}")
        if clarification.reply is None:
            lines.append(
                "The writer's answer: none — the run's turn ended with no text."
            )
        elif clarification.split:
            lines.append("The writer's answer, as recorded on the document:")
            lines.extend(
                f"- {each.local_id}: "
                + clarification.parts[each.block_id].replace("\n", "\n  ")
                for each in clarification.questions
            )
        else:
            lines.append(
                "The writer's answer, as recorded on the document, whole — the reply"
                " did not keep the asked headings:"
            )
            lines.extend(
                f"> {line}" if line else ">"
                for line in clarification.reply.splitlines()
            )
        return lines

    def _registered(self, run_id: uuid.UUID) -> list[str]:
        """The documents the run registered, in the order registered, each
        published or its read failed with the reason the read recorded;
        none where it registered none."""
        registered = self.db.execute(
            select(Item.id, Document.path, Document.read_failed_at)
            .join(Document, Document.id == Item.id)
            .where(
                Item.created_by_session_id == run_id,
                Document.source_path.is_not(None),
            )
            .order_by(Item.seq)
        ).all()
        if not registered:
            return []
        failures = self._read_failures(run_id, len(registered))
        return [
            "Registered this run, in the order registered:",
            *(
                f"- {path} ({item_id}) — "
                + (
                    "published"
                    if failed is None
                    else f"read failed: {failures[str(item_id)]}"
                )
                for item_id, path, failed in registered
            ),
        ]

    def _debriefed(self, project: Project, run_id: uuid.UUID) -> list[str]:
        """The full debrief the run's session gave (F52.4; design 3 §5.3; DB
        328), none where it gave none: the stage session's own words, whole
        and as given, under their heading, the space they end in left off so
        that the next line follows them; every entry in the order given
        (`_entry`); the loop's figures as given, where it gave them; each
        work item the debrief's notice carries, or takes when it is placed
        (`of_notice`), with the time its stage took (`stage_times`); and the
        project's journal whole, or that it is empty (F169.3; DB 634)."""
        work = self.db.get_one(Work, run_id)
        if work.debrief is None:
            return []
        lines = [DEBRIEF_HEADING, work.debrief.rstrip()]
        entries = self.db.scalars(
            select(DebriefEntry)
            .where(DebriefEntry.work_id == run_id)
            .order_by(DebriefEntry.position)
        ).all()
        if entries:
            lines.append(ENTRIES_HEADING)
            lines.extend(_entry(entry) for entry in entries)
        if work.debrief_figures is not None:
            lines.extend([FIGURES_HEADING, work.debrief_figures.rstrip()])
        carried = of_notice(self.db, work)
        times = stage_times(self.db, [item.id for item in carried])
        lines.append(STAGE_TIMES_HEADING)
        lines.extend(
            f'- "{item.title}" ({item.id}) — {_took(times[item.id])}'
            for item in carried
        )
        journal = self.db.scalar(
            select(Document.published_text).where(
                Document.project_id == project.id,
                Document.role_code == DocumentRole.JOURNAL,
            )
        )
        if journal is not None and journal.strip():
            lines.extend([JOURNAL_HEADING, journal.rstrip()])
        else:
            lines.append(JOURNAL_EMPTY)
        return lines

    def _attached(self, run_id: uuid.UUID) -> str | None:
        """The files attached on the work item, counted; None for none."""
        attached = self.db.scalar(
            select(func.count())
            .select_from(ItemAttachment)
            .where(ItemAttachment.item_id == run_id)
        )
        if not attached:
            return None
        return f"Attached on the work item: {_files(attached)}."

    def _given(self, run_id: uuid.UUID) -> list[str]:
        """The claimed actions whose standing Claim Assignment names the run
        `run_id` or a work item on its conversation (DB 260), so that a
        continuation's names those of the run it continues (D100), for their
        `done` (design 3 §6.5), in timeline order, each as its block reads
        now: open while still claimed, and handed back to the person once the
        reading no longer holds it (`working_on`), else as its close reads, a
        person's Done meanwhile among them; none where the run was given
        none."""
        named = self._named(run_id, ClaimAssignment, claims.standing())
        if not named:
            return []
        held = self._held(named)
        lines = ["The claimed actions given to this work item, as they stand:"]
        for document_id, path, block_id, block in named:
            if block.claimed and block_id not in held:
                said = f"{block.local_id} open, claimed, {HANDED_BACK}"
            elif block.claimed:
                said = f"{block.local_id} open, claimed"
            elif not block.answered:
                said = f"{block.local_id} open, its claim gone"
            else:
                said = _block_line(block, dsl.AGENT)
            lines.append(f"- {path} ({document_id}) {said}")
        return lines

    def _researched(self, run_id: uuid.UUID) -> list[str]:
        """The blocks whose standing Research Assignment names the run
        `run_id` or a work item on its conversation (DB 292), as a claim's
        are given (`_given`), for the pass to route on what the run found
        (F52.3), in timeline order, each as its block reads now: open while
        unanswered, and handed back to the person once the reading no longer
        holds it (`working_on`), a claim since among them, else as its close
        reads; none where the run researched none."""
        named = self._named(run_id, ResearchAssignment, researches.standing())
        if not named:
            return []
        held = self._held(named)
        lines = ["The blocks this work item researched, as they stand:"]
        for document_id, path, block_id, block in named:
            if block.claimed:
                said = f"{block.local_id} open, claimed"
            elif not block.answered and block_id not in held:
                said = f"{block.local_id} open, {HANDED_BACK}"
            elif not block.answered:
                said = f"{block.local_id} open"
            else:
                said = _block_line(block, dsl.AGENT)
            lines.append(f"- {path} ({document_id}) {said}")
        return lines

    def _named(
        self,
        run_id: uuid.UUID,
        assignment: type[ClaimAssignment | ResearchAssignment],
        standing: Select[int, uuid.UUID],
    ) -> list[tuple[uuid.UUID, str, int, dsl.Block]]:
        """The Blocks of `assignment` whose standing naming, of `standing`,
        names the run `run_id` or a work item on its conversation, in
        timeline order, each with its document's id and path and its own
        id, as its published text reads it now."""
        conversation = self.db.get_one(AgentSession, run_id).conversation_id
        runs = (
            [run_id]
            if conversation is None
            else select(AgentSession.id).where(
                AgentSession.conversation_id == conversation
            )
        )
        latest = standing.where(
            assignment.block_id.in_(
                select(assignment.block_id).where(assignment.work_id.in_(runs))
            )
        ).subquery()
        document_item = aliased(Item)
        rows = self.db.execute(
            select(
                Document.id,
                Document.path,
                Document.published_text,
                Block.id,
                Block.local_id,
            )
            .join(Block, Block.document_id == Document.id)
            .join(latest, latest.c.block_id == Block.id)
            .join(document_item, document_item.id == Document.id)
            .where(latest.c.work_id.in_(runs))
            .order_by(document_item.seq, Block.position)
        ).all()
        named = []
        for document_id, path, text, block_id, local_id in rows:
            # A named block is of a registered document read, or of an item of
            # Pilot's own, born published.
            assert text is not None
            block = next(
                block for block in dsl.parse(text).blocks if block.local_id == local_id
            )
            named.append((document_id, path, block_id, block))
        return named

    def _held(self, named: Sequence[tuple[uuid.UUID, str, int, dsl.Block]]) -> set[int]:
        """The ids of the `named` Blocks the reading holds: the others it
        handed back to the person (`working_on.holds`)."""
        return set(
            holds(Reading(self.db), {document_id for document_id, *_ in named}).held
        )

    def _run_line(self, run_id: uuid.UUID, *, last_line: bool) -> str:
        """The work item's line: its title and id, the plan's task it serves,
        its repository, environment and controller session, each that it
        has, its turn's end and, where `last_line`, its last line, the text
        its turn ended with."""
        item = self.db.get_one(Item, run_id)
        session = self.db.get_one(AgentSession, run_id)
        repo = self.db.get_one(Work, run_id).repo
        # A worker's run whose job is placed is done at its turn's end.
        assert item.done_at is not None
        task = (
            None
            if item.plan_task_id is None
            else self.db.scalar(
                select(PlanTask.title).where(
                    PlanTask.project_id == item.project_id,
                    PlanTask.task_id == item.plan_task_id,
                )
            )
        )
        facts = [
            f'The work item: "{item.title}" ({item.id})',
            None if item.plan_task_id is None else f'task {item.plan_task_id} "{task}"',
            None if repo is None else f"repository {repo}",
            None
            if session.environment_id is None
            else f"environment {session.environment_id}",
            None
            if session.controller_session is None
            else f"session {session.controller_session}",
        ]
        line = ", ".join(fact for fact in facts if fact is not None)
        line += f"; its turn ended {utc_time(item.done_at)}"
        last = self._last_line(run_id) if last_line else None
        if last is not None:
            line += f' — the item\'s last line: "{last}"'
        return f"{line}."

    def _registered_nothing(self, run_id: uuid.UUID) -> list[str]:
        """That the run registered nothing, and where its turn ended with
        text, the whole of it, quoted: a finding the worker stated only there
        is all the pass, or `/plan` where the job opens on it, has to go on
        (P-291)."""
        lines = [line.rstrip() for line in self._final_text(run_id).splitlines()]
        while lines and not lines[0]:
            lines.pop(0)
        while lines and not lines[-1]:
            lines.pop()
        if not lines:
            return ["Registered nothing this run."]
        return [
            "Registered nothing this run. Its final message, whole:",
            *(f"> {line}" if line else ">" for line in lines),
        ]

    def _final_text(self, run_id: uuid.UUID) -> str:
        """The text the run's turn ended with, its `result` record's; empty
        when it ended with none."""
        # A run done at its turn's end has its `result` record.
        (result,) = read_records(
            self.db, run_id, kind=RecordKind.RESULT, limit=1, newest_first=True
        )
        text = result.record.payload.get("result")
        return text if isinstance(text, str) else ""

    def _last_line(self, run_id: uuid.UUID) -> str | None:
        """The last line of the text the run's turn ended with; None when it
        ended with none."""
        lines = [
            line.strip()
            for line in self._final_text(run_id).splitlines()
            if line.strip()
        ]
        return lines[-1] if lines else None

    def _read_failures(self, run_id: uuid.UUID, registered: int) -> dict[str, str]:
        """Why each turn-end read of the run's `registered` documents that
        failed did, by the document's id, as its `server` record gives it: one
        per document at most."""
        return {
            stored.record.payload["item"]: stored.record.payload["reason"]
            for stored in read_records(
                self.db,
                run_id,
                kind=RecordKind.SERVER,
                payload_type=READ_FAILED,
                limit=registered,
            )
        }


def _entry(entry: DebriefEntry) -> str:
    """A debrief's entry as the brief of the pass gives it (F85.5; DB 326):
    one line with its section, its round, its role and its time, as given,
    and its pass or fail where it has one in place of words; then, set in
    under it, the why of the round it opens and its words, whole."""
    head = " · ".join(
        part
        for part in (
            entry.section,
            f"round {entry.round}",
            entry.role,
            _took(entry.duration),
            None if entry.passed is None else "passed" if entry.passed else "failed",
        )
        if part is not None
    )
    under = [
        None if entry.why is None else f"Why this round was needed: {entry.why}",
        None if entry.words is None else entry.words.rstrip(),
    ]
    return "\n  ".join(
        [f"- {head}", *(part.replace("\n", "\n  ") for part in under if part)]
    )


def _took(seconds: int) -> str:
    """A time in whole seconds as the full debrief shows it (F26.10): "<1m",
    "17m", "1h 40m"."""
    if seconds < 60:
        return "<1m"
    minutes = (seconds + 30) // 60
    if minutes < 60:
        return f"{minutes}m"
    return f"{minutes // 60}h {minutes % 60:02d}m"


def _block_line(block: dsl.Block, closer: str) -> str:
    """A closed document's block as it reads: its answer or its Done, then
    who gave it where that is not `closer`, the Done's person, and its `via`
    as given, and its note."""
    said = "done" if block.done is not None else _said(block)
    facts = [
        None if block.by in (None, closer) else f"by {block.by}",
        f"via {block.via}" if _given(block.via) else None,
    ]
    given = ", ".join(fact for fact in facts if fact is not None)
    line = f"{block.local_id} {said}" + (f" ({given})" if given else "")
    return line + _noted(block)


def _said(block: dsl.Block) -> str:
    """A block's answer as the file holds it: `deferred` with its `to`; a
    question's words quoted; an option's label, a confirmation's Yes or No
    and a proposal's Agree as they are; any other words quoted, as Other's
    (F17.2)."""
    answer = block.answer
    # A closed block that is not done is answered.
    assert answer is not None
    if answer == dsl.DEFERRED:
        return f"deferred to {block.to}"
    if block.kind is dsl.BlockKind.QUESTION:
        return f'"{answer}"'
    if (
        block.confirmation
        or answer in {option.label for option in block.options}
        or (not block.options and answer == dsl.recommendation(block))
    ):
        return answer
    return f'"{answer}" (Other)'


def _noted(block: dsl.Block) -> str:
    """A block's note as given: a confirmation's No's reason, an action's
    Done's paste-back, else its note."""
    if block.note is None:
        return ""
    if block.done is not None:
        return f', pasted back: "{block.note}"'
    if block.confirmation:
        return f', its reason: "{block.note}"'
    return f', note: "{block.note}"'


def _files(count: int) -> str:
    """The attachments a draft's brief counts, which `timeline.json` lists."""
    if count == 0:
        return "none"
    if count == 1:
        return "1 file (timeline.json lists it)"
    return f"{count} files (timeline.json lists them)"
