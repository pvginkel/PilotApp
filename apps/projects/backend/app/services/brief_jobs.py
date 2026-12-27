"""A job's brief by its trigger (design 3 §5.3): the setup's, a wait's run's,
the job after a person's close of an item of Pilot's own and the job a taken
offer places, the job after a worker's turn through the layer below; and a
wait's follow-up (`BriefService`)."""

import uuid
from collections.abc import Sequence
from datetime import datetime

import pilot_dsl as dsl
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engine.documents import OPENING, REVIEW
from app.engine.paths import draft_folder
from app.engine.record_close import ANSWERED
from app.engine.views import utc_time
from app.models import (
    Block,
    CardTransition,
    ClarificationRun,
    Document,
    Item,
    PilotNote,
    Project,
    User,
    Wait,
    WaitFiring,
    Work,
)
from app.models.reference import FiringCause, WorkTrigger
from app.services.brief_frame import PLAN_SKILL, _given, _switch, _unattended
from app.services.brief_worker_turn import WorkerTurnLayer, _block_line, _noted, _said
from app.services.project_uses import project_folder
from app.services.wait_service import CARD_WAIT, REQUESTS

OFFER_TAKEN_KIND = "an offer of yours was taken"
"""The kind line of the job an offer's taking places (§5.2), which the store's
map reads its skill's passage from."""


class JobsLayer(WorkerTurnLayer):
    """Composes a job's first Turn by its trigger, and a wait's follow-up."""

    def job(
        self, project: Project, work: Work, triggered: datetime, at: datetime
    ) -> str:
        """A job's first Turn (§5.3), composed at `at` as it leaves the queue
        or the pause, from the record as it then stands (F59), its trigger at
        `triggered`: the switch, the pause its trigger came in if it did
        (F141.4, `_trigger_paused`), and the pause that stands, for a job it
        lets through (`_pause`), then its trigger's payload, the project's
        state with the job's seqs and the notes it returns to, and the
        handbook (`_state`)."""
        if work.trigger_code is WorkTrigger.WORKER_TURN_ENDED:
            # The job after a worker's turn names its run.
            assert work.trigger_item_id is not None
            clarification = self.db.get(ClarificationRun, work.trigger_item_id)
            if clarification is not None:
                return self._writer_answered(
                    project, work, clarification, triggered, at
                )
            return self._worker_turn_ended(
                project, work, work.trigger_item_id, triggered, at
            )
        if work.trigger_code is WorkTrigger.ITEM_DONE:
            # The job after an item's close names the item.
            assert work.trigger_item_id is not None
            return self._item_done(project, work, work.trigger_item_id, triggered, at)
        if work.trigger_code is WorkTrigger.WAIT_FIRED:
            return self._wait_fired(project, work, triggered, at)
        if work.trigger_code is WorkTrigger.OFFER_TAKEN:
            # An offer's job names its Pilot Note (DB 630).
            assert work.trigger_note_id is not None
            return self._offer_taken(project, work, work.trigger_note_id, triggered, at)
        assert work.trigger_code is WorkTrigger.SETUP
        return self._setup(project, work, triggered, at)

    def wait_follow_up(self, work: Work) -> str:
        """The first Turn of the wait's run `work` that resumes its previous
        run's conversation (§5.3; F136.5): no frame, the follow-up alone,
        naming the wait and the firings the run took, oldest first."""
        item, wait = self._wait(work)
        return "\n".join(
            [
                f'Another firing of "{item.title}" since your last run:',
                *self._firings(wait, [work.id]),
            ]
        )

    def _wait_fired(
        self, project: Project, work: Work, triggered: datetime, at: datetime
    ) -> str:
        """A wait's run, fresh (§5.3, *A wait's firings*): `/plan`, then the
        wait's line and the firings the run took at its brief, oldest first,
        a Retry's with those the runs it retries took, which stay theirs (DB
        191); then the project's state, its return list the notes of the
        wait's task and the plan's own, and the handbook."""
        item, wait = self._wait(work)
        lines = [_wait_line(item, wait)]
        firings = self._firings(wait, _retried(self.db, work))
        if firings:
            lines.extend(["Firings pending, oldest first:", *firings])
        return self._frame(
            PLAN_SKILL,
            "a wait fired",
            project,
            at,
            [
                _switch(project),
                _unattended(project),
                self._trigger_paused(project, triggered),
            ],
            lines,
            *self._state(project, work, _task_of(item)),
        )

    def _wait(self, work: Work) -> tuple[Item, Wait]:
        # A wait's run names its wait (DB 195).
        assert work.trigger_item_id is not None
        return (
            self.db.get_one(Item, work.trigger_item_id),
            self.db.get_one(Wait, work.trigger_item_id),
        )

    def _firings(self, wait: Wait, jobs: Sequence[uuid.UUID]) -> list[str]:
        """The wait's firings the runs `jobs` took, oldest first, each its
        time and its cause: the transition, the due time, or a person's
        request by its button's name."""
        return [
            f"- {utc_time(firing.fired_at)} · {_fired(wait, firing, transition, by)}"
            for firing, transition, by in self.db.execute(
                select(WaitFiring, CardTransition, User.handle)
                .outerjoin(
                    CardTransition, CardTransition.id == WaitFiring.transition_id
                )
                .outerjoin(User, User.id == WaitFiring.requested_by_user_id)
                .where(WaitFiring.wait_id == wait.id, WaitFiring.job_id.in_(jobs))
                .order_by(WaitFiring.seq)
            )
        ]

    def _setup(
        self, project: Project, work: Work, triggered: datetime, at: datetime
    ) -> str:
        """The setup's (F49), triggered at Create project's instant, which
        opened the project and took its slug: `/plan`, then the draft's folder
        and the project's, the draft, the opening that holds the words that
        started it, and the plan, empty; then the project's state and the
        handbook, its plan holding no task and no note. The pause holds no
        setup (`pause_lets_through`), so no pause line; but while Create's
        pause stands (D083) the setup is told of it, since every work item it
        adds is held (`_create_paused`)."""
        opening = self.db.scalars(
            select(Item.id).where(
                Item.project_id == project.id, Item.kind_code == OPENING
            )
        ).one()
        return self._frame(
            PLAN_SKILL,
            "the setup",
            project,
            at,
            [_switch(project), _unattended(project), self._create_paused(project)],
            [
                f"The project was created {utc_time(triggered)} from"
                f" {draft_folder(project)}; its folder is now"
                f" {project_folder(project)}.",
                f"The draft: project.md (the opening item {opening} holds the"
                " words that started it; the draft's copy and what the chat"
                " attached hang on it).",
                "The plan: plan.json, empty.",
            ],
            *self._state(project, work),
        )

    def _item_done(
        self,
        project: Project,
        work: Work,
        item_id: uuid.UUID,
        triggered: datetime,
        at: datetime,
    ) -> str:
        """The job after a person's close of the item of Pilot's own
        `item_id` (DB decision 45): `/plan`, then the item and what was done
        to it, as the record holds it (`_closed`); then the project's state,
        its return list the open notes of the task the item names and the
        plan's own, the plan's alone where it names none (F57.4), and the
        handbook."""
        item = self.db.get_one(Item, item_id)
        return self._frame(
            PLAN_SKILL,
            "an item of yours is done",
            project,
            at,
            [
                _switch(project),
                _unattended(project),
                self._trigger_paused(project, triggered),
            ],
            [self._closed(item)],
            *self._state(project, work, _task_of(item)),
        )

    def _offer_taken(
        self,
        project: Project,
        work: Work,
        note_id: int,
        triggered: datetime,
        at: datetime,
    ) -> str:
        """The job a member's press of the offer of the Pilot Note `note_id`
        placed (F168.7; DB 629, 630): `/plan`, then the note and its taking
        (`_taken`); then, as the job after an item's close, the project's
        state, its return list the open notes of the task the note's item
        names and the plan's own, the plan's alone where it names none
        (F57.4), and the handbook."""
        note = self.db.get_one(PilotNote, note_id)
        item = self.db.get_one(Item, note.item_id)
        return self._frame(
            PLAN_SKILL,
            OFFER_TAKEN_KIND,
            project,
            at,
            [
                _switch(project),
                _unattended(project),
                self._trigger_paused(project, triggered),
            ],
            self._taken(note, item),
            *self._state(project, work, _task_of(item)),
        )

    def _taken(self, note: PilotNote, item: Item) -> list[str | None]:
        """The taken offer's lines: the action's place, its path, item and
        task, and its own section's words, quoted; then each of the note's
        fields that it holds, and who took the offer and when."""
        document = self.db.get_one(Document, item.id)
        # An offer stands on an action of a published text (DB 626, 627),
        # and its taking sets both of its facts (DB 629).
        assert note.block_id is not None and document.published_text is not None
        assert note.offer is not None and note.offer_taken_at is not None
        assert note.offer_taken_by_user_id is not None
        local_id = self.db.get_one(Block, note.block_id).local_id
        head = (
            f"The offer, on action {local_id} of {document.path} ({item.id}),"
            f' {item.kind_code} "{item.title}"'
        )
        if item.plan_task_id is not None:
            head += f", task {item.plan_task_id}"
        words = "\n\n".join(
            part.markdown
            for part in dsl.body(document.published_text)
            if isinstance(part, dsl.Prose) and part.section == local_id
        )
        taker = self.db.get_one(User, note.offer_taken_by_user_id).handle
        return [
            f"{head}:",
            *(f"> {line}" if line else ">" for line in words.splitlines()),
            None if note.text is None else f'Your note: "{note.text}"',
            (
                None
                if note.suggested_answer is None
                else f'Your suggested answer: "{note.suggested_answer}"'
            ),
            (
                None
                if note.suggested_note is None
                else f'Your suggested note: "{note.suggested_note}"'
            ),
            f'Your offer: "{note.offer}"',
            f"Taken by {taker} at {utc_time(note.offer_taken_at)}.",
        ]

    def _closed(self, item: Item) -> str:
        """The closed item's line: its path, id, kind, title and task, then
        its close, by the person whose close placed the job and when — a
        one-ask item's block as answered or done; a document's Done, one line
        per block as the closed block reads; a review's Reviewed."""
        document = self.db.get_one(Document, item.id)
        # A person's close starts the job; Pilot's own text is born published.
        assert item.done_at is not None and item.done_by_user_id is not None
        assert document.published_text is not None
        closer = self.db.get_one(User, item.done_by_user_id).handle
        when = utc_time(item.done_at)
        head = f'The item: {document.path} ({item.id}), {item.kind_code} "{item.title}"'
        if item.plan_task_id is not None:
            head += f", task {item.plan_task_id}"
        blocks = dsl.parse(document.published_text).blocks
        if item.done_cause_code == ANSWERED:
            # The one block a person answered closed the one-ask item.
            block = next(
                block
                for block in blocks
                if block.by is not None and block.by != dsl.AGENT
            )
            return f"{head} — {_answered(block, when)}."
        if item.kind_code == REVIEW:
            return f"{head} — Reviewed by {closer} at {when}."
        if not blocks:
            return f"{head} — Done by {closer} at {when}."
        return "\n".join(
            [
                f"{head} — Done by {closer} at {when}; its blocks:",
                *(f"- {_block_line(block, closer)}" for block in blocks),
            ]
        )


def _answered(block: dsl.Block, when: str) -> str:
    """A one-ask item's block as its close reads: its answer or its Done, by
    whom and when, then its `via` and its note as given, a confirmation's No
    its reason, an action's Done what was pasted back."""
    if block.done is not None:
        line = f"{block.local_id} done by {block.by} at {when}"
    elif block.confirmation:
        line = f"answered {_said(block)} by {block.by} at {when}"
    else:
        line = f"{block.local_id} answered {_said(block)} by {block.by} at {when}"
    if _given(block.via):
        line += f" (via {block.via})"
    return line + _noted(block)


def _wait_line(item: Item, wait: Wait) -> str:
    """The wait's line: its title and id, what it waits on, since when, and
    the plan's task it serves."""
    if wait.kind_code == CARD_WAIT:
        # A card wait has its two lists (DB 186, 187).
        assert wait.cards is not None and wait.states is not None
        on = f"a card wait on {', '.join(wait.cards)} for {', '.join(wait.states)}"
    else:
        # A timed wait has its due time (`ck_waits_halves`).
        assert wait.due_at is not None
        on = f"a timed wait due {utc_time(wait.due_at)}"
    line = (
        f'The wait: "{item.title}" ({item.id}), {on};'
        f" waiting since {utc_time(item.created_at)}"
    )
    if item.plan_task_id is not None:
        line += f"; task {item.plan_task_id}"
    return f"{line}."


def _task_of(item: Item) -> list[str]:
    """The tasks whose notes a job on `item` returns to beside the plan's
    own: the one the item names, none where it names none (F57.4)."""
    return [] if item.plan_task_id is None else [item.plan_task_id]


def _fired(
    wait: Wait,
    firing: WaitFiring,
    transition: CardTransition | None,
    by: str | None,
) -> str:
    """What fired the wait: the card's transition, by whom where the tracker
    names someone; its due time; or a person's request, by its button's name
    (DB 193)."""
    # A firing's cause has its own (`ck_wait_firings_cause`, DB 193).
    if firing.cause_code is FiringCause.TRANSITION:
        assert transition is not None
        moved = (
            f"{transition.card} → {transition.to_state}"
            if transition.from_state is None
            else f"{transition.card}: {transition.from_state} → {transition.to_state}"
        )
        return moved if transition.by is None else f"{moved}, by {transition.by}"
    if firing.cause_code is FiringCause.DUE:
        assert wait.due_at is not None
        return f"due {utc_time(wait.due_at)} — fired at its due time"
    assert by is not None
    return f"the operator's request ({REQUESTS[wait.kind_code]}), by {by}"


def _retried(db: Session, work: Work) -> list[uuid.UUID]:
    """The job and every job its Retries retry, in their chain."""
    chain = [work.id]
    while (
        earlier := db.scalar(select(Work.id).where(Work.retried_by_id == chain[-1]))
    ) is not None:
        chain.append(earlier)
    return chain
