"""Pilot's acts a spec makes through `/api/projects/testing/` (TEST-6, D027): a work
item placed and what its worker registers, attaches, publishes and gives,
with Pilot's lines on its debrief; the brain's waits, their runs and their
close; a pre-ruling pass's questions, notes, alerts and clarification run;
and the brain's acts in a project's chat (`TestDataService`)."""

import hashlib
import uuid
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from datetime import UTC, datetime

from sqlalchemy import exists, func, select

from app.engine.documents import Registration
from app.engine.record_work_items import WORK
from app.engine.views import utc_time
from app.exceptions import InvalidOperationException, RecordNotFoundException
from app.models import (
    Attachment,
    Block,
    Chat,
    ClarificationRun,
    DebriefEntry,
    Item,
    ProgressStep,
    Project,
    Turn,
    User,
    Wait,
    Work,
    WriterQuestion,
)
from app.models import Session as AgentSession
from app.models.reference import SessionState, TurnCause, UserKind, WorkTrigger
from app.schemas.pilot_store import NotableOutcome, StandingOutcome
from app.schemas.pilot_work import DebriefEntryRequestSchema, ProgressStepRequestSchema
from app.schemas.testing_record import (
    InventedWaitCreateSchema,
    InventedWriterQuestionSchema,
)
from app.services.clarification_service import asked, message, title
from app.services.effect_service import EffectLine
from app.services.pilot_server import turn_running
from app.services.pilot_store_brain import JOB, Brain
from app.services.pilot_work_service import Worker
from app.services.project_uses import project_id_of
from app.services.session_scope import STORE_REPO
from app.services.start_gate import WORK_KIND
from app.services.test_data_record import RecordLayer
from app.services.wait_service import CARD_WAIT, WAITS

PASS_BRIEF = "An invented pre-ruling pass, made for a test."
"""The one Turn of the job's Session a spec's pass asks the writer in."""

PASS_TITLE = "Pre-ruling, invented"
"""The line of a spec's pass once its writer has replied."""


class PilotLayer(RecordLayer):
    """Makes what Pilot's work and its brain write."""

    def register_document(
        self, item_id: uuid.UUID, path: str, tool_use_id: str | None
    ) -> Registration:
        """The document the work item's session wrote at `path` in its
        environment, registered as its worker registers it (F85.1, ruling
        D1): the file read through the controller and parsed now, its text
        read at the end of its run; a minted one the call `tool_use_id`'s
        effect while the session's turn is in flight.

        Raises:
            RecordNotFoundException: no work item has the id.
            AuthorizationException: its session has no turn running, as
                `PilotWorkService.register_document` refuses it.
            InvalidOperationException: its start has given its session no
                environment yet, or the file cannot be registered, as
                `PilotWorkService.register_document` refuses it.
            ExternalServiceException: the controller did not answer, or
                refused for a reason of its own.
        """
        worker = self._worker(item_id, f"register document {path}")
        return self.pilot_work_service.register_document(worker, path, tool_use_id)

    def attach_as_worker(
        self,
        item_id: uuid.UUID,
        path: str,
        to: uuid.UUID | None,
        tool_use_id: str | None,
    ) -> list[Attachment]:
        """The file or the folder the work item's session wrote at `path` in
        its environment, attached as its worker attaches it (F85.2): copied
        through the controller now and hung on the item `to` names, else on
        the work item, the call `tool_use_id`'s effect while the session's
        turn is in flight.

        Raises:
            RecordNotFoundException: no work item has the id, or `to` names no
                item of its project.
            InvalidOperationException: its start has given its session no
                environment yet, or a file cannot be copied, as
                `PilotWorkService.attach_file` refuses it.
            ExternalServiceException: the controller did not answer, or
                refused for a reason of its own.
        """
        worker = self._worker(item_id, f"attach {path}")
        return self.pilot_work_service.attach_file(worker, path, to, tool_use_id)

    def set_progress(
        self, item_id: uuid.UUID, steps: Sequence[ProgressStepRequestSchema]
    ) -> list[ProgressStep]:
        """The work item's list of steps replaced by `steps`, in their order,
        as its worker's `set_progress` replaces it (F85.3, F145.1), its status
        moved on every browser once this commits, while the session's turn is
        in flight.

        Returns:
            The list as it stands, in order.

        Raises:
            RecordNotFoundException: no work item has the id.
            AuthorizationException: its session has no turn running, as
                `PilotWorkService.set_progress` refuses it.
            InvalidOperationException: its start has given its session no
                environment yet, or a code is repeated or a step the call
                leaves not done has a duration, as
                `PilotWorkService.set_progress` refuses it.
        """
        worker = self._worker(item_id, f"set the progress of work item {item_id}")
        return self.pilot_work_service.set_progress(worker, steps)

    def register_debrief(
        self,
        item_id: uuid.UUID,
        debrief: str,
        entries: Sequence[DebriefEntryRequestSchema],
        *,
        subject: str | None = None,
        completes: bool = True,
        figures: str | None = None,
    ) -> list[DebriefEntry]:
        """The work item's debrief, `debrief` and its `entries` in their
        order, with the `subject` it names, whether it `completes` it and
        the loop's `figures`, stored once as its worker's `register_debrief`
        stores it (F85.5; DB 323 to 325, 608, 635), while the session's turn
        is in flight; its line shows it once the turn ends (DB 329).

        Returns:
            The entries stored, in order.

        Raises:
            RecordNotFoundException: no work item has the id.
            AuthorizationException: its session has no turn running, as
                `PilotWorkService.register_debrief` refuses it.
            InvalidOperationException: its start has given its session no
                environment yet, or it has its debrief already, as
                `PilotWorkService.register_debrief` refuses it.
        """
        worker = self._worker(item_id, f"register the debrief of work item {item_id}")
        return self.pilot_work_service.register_debrief(
            worker,
            debrief,
            entries,
            subject=subject,
            completes=completes,
            figures=figures,
        )

    def write_notable(self, item_id: uuid.UUID, text: str) -> NotableOutcome:
        """Pilot's lines `text` on the work item's debrief, written as the
        pass's `write_notable` writes them (F52.4; DB 636), with no pass.

        Raises:
            RecordNotFoundException: no work item has the id.
            InvalidOperationException: the work item gave no debrief.
        """
        replaced = self.record_service.write_notable(item_id, text)
        return "replaced" if replaced else "written"

    def work(
        self,
        project_id: uuid.UUID,
        repo: str | None,
        *,
        environment: str | None,
        title: str,
        brief: str,
        cwd: str,
        step: str | None,
        claims: Sequence[str],
        researches: Sequence[str],
    ) -> Work:
        """A work item placed by the repository `repo`, or in the environment
        `environment` by name, exactly one of them given, and its session
        started, as every work item's start is (DB 344), named for the
        claimed actions `claims` and for the blocks `researches` whose facts
        it checks, by their blocks' ids, as a pass's `add_item` names them
        (F21.6, F52.3; DB 261, 293). The environment's row is made on Pilot's
        first touch of it, as `add_item` makes it.

        Raises:
            RecordNotFoundException: no project has the id, its plan has no
                task `step`, a claimed or researched block's item is not of
                the project, its document has no such block, or the
                controller has no environment `environment`.
            InvalidOperationException: the record refuses a claim or a
                research; no controller is configured, the environment is
                the store's, or the project is finished or archived.
            ExternalServiceException: the controller did not answer the read
                of the environment, or failed otherwise.
        """
        project = self.db.get(Project, project_id)
        if project is None:
            raise RecordNotFoundException("Project", str(project_id))
        if environment is not None:
            # Before any lock, and before anything is written.
            answer = self.session_start_service.named_environment(self.db, environment)
            self.environment_copies.take(self.db, answer)
        claimed = self.record_service.claimable(project, claims, "add a work item")
        researched = self.record_service.researchable(
            project, researches, "add a work item"
        )
        if environment is not None:
            work = self.session_start_service.start_work_in(
                self.db,
                project_id,
                environment,
                title=title,
                brief=brief,
                message=brief,
                cwd=cwd,
                plan_task_id=step,
            )
        else:
            # The route's schema let through a work item with one placement.
            assert repo is not None
            work = self.session_start_service.start_work(
                self.db,
                project_id,
                repo,
                title=title,
                brief=brief,
                message=brief,
                cwd=cwd,
                plan_task_id=step,
            )
        self.record_service.give(project, work, claimed)
        self.record_service.research(project, work, researched)
        return work

    def wait(self, project_id: uuid.UUID, spec: InventedWaitCreateSchema) -> Item:
        """A wait the project's session adds as `add_item` adds one (F86.1),
        through `WaitService`, with its refusals, placed at `spec.placed_at`:
        its times moved back to then, as a wait added then reads, so that a
        timed wait's due time is passed with no wait for it.

        Raises:
            RecordNotFoundException: no project has the id.
            InvalidOperationException: the project has no session,
                `placed_at` is ahead or not before the due time, or the add
                refuses the wait.
        """
        project = self.db.get(Project, project_id)
        if project is None:
            raise RecordNotFoundException("Project", str(project_id))
        operation = f"add a {spec.kind} item to project {project.id}"
        session = self._session_of(project, operation)
        now = datetime.now(UTC)
        placed_at = spec.placed_at or now
        if placed_at > now:
            raise InvalidOperationException(operation, "its `placed_at` is ahead")
        if spec.due_at is not None and spec.due_at <= placed_at:
            raise InvalidOperationException(
                operation,
                f"its due time, {utc_time(spec.due_at)}, is not after its"
                f" `placed_at`, {utc_time(placed_at)}",
            )
        if spec.kind == CARD_WAIT:
            # The schema gives a card wait its two lists.
            assert spec.cards is not None and spec.states is not None
            item = self.wait_service.add_card_wait(
                project, session, spec.title, spec.cards, spec.states, None
            )
        else:
            assert spec.due_at is not None
            item = self.wait_service.add_timed_wait(
                project, session, spec.title, spec.due_at + (now - placed_at), None
            )
        if spec.placed_at is not None:
            item.created_at = placed_at
            wait = self.db.get_one(Wait, item.id)
            wait.due_at = spec.due_at
            self.db.flush()
            self.view_service.timeline_moved(project)
        return item

    def wait_run(self, item_id: uuid.UUID) -> Work:
        """The wait's run placed now, as the batcher places it once its oldest
        pending firing is a quiet window old (F136.4), the window passed:
        read under its Project's row and its Wait's (`WaitService.hold_batch`).

        Raises:
            RecordNotFoundException: no wait has the id.
            InvalidOperationException: no run of it is due, it being done, its
                project not open, no firing of it pending, or a run of it in
                flight; or no controller or no store environment is
                configured.
        """
        item = self._wait(item_id)
        held = self.wait_service.hold_batch(item.project_id, item.id, datetime.now(UTC))
        if held is None:
            raise InvalidOperationException(
                f"place the run of wait {item.id}",
                "no run of it is due: it is done, its project is not open, no"
                " firing of it is pending, or a run of it is in flight",
            )
        return self.job_service.wait_fired(*held)

    def close_wait(self, item_id: uuid.UUID, note: str) -> None:
        """Pilot's `done` on the open wait with `note`, as its `mark` closes
        one (F27.4), under its project's row, as `mark` holds it: by the
        wait's latest run briefed, else by the project's session started
        last.

        Raises:
            RecordNotFoundException: no wait has the id.
            InvalidOperationException: it has no run briefed and the project
                no session, or the close refuses it: the project is archived
                or the wait done.
        """
        item = self._wait(item_id)
        project = self.db.scalars(
            select(Project)
            .where(Project.id == item.project_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        ).one()
        run = self.db.scalar(
            select(Work.id)
            .join(Item, Item.id == Work.id)
            .join(AgentSession, AgentSession.id == Work.id)
            .where(
                Work.trigger_code == WorkTrigger.WAIT_FIRED,
                Work.trigger_item_id == item.id,
                AgentSession.turns > 0,
            )
            .order_by(Item.seq.desc())
            .limit(1)
        )
        by = (
            run
            if run is not None
            else self._session_of(project, f"mark item {item.id} done").id
        )
        pilot = self.db.scalars(
            select(User).where(User.kind_code == UserKind.AGENT)
        ).one()
        self.wait_service.close(
            project, self.db.get_one(Wait, item.id), pilot, by, note
        )

    def ask_writer(
        self, item_id: uuid.UUID, questions: Sequence[InventedWriterQuestionSchema]
    ) -> list[str]:
        """The pre-ruling pass's `questions` to the writer of the registered
        document, each about a block of it by its local id, asked as its
        `ask_writer` asks them (F86.8): in the one Turn of a job's Session of
        the item's project placed for the pass, the server's, ended once they
        are asked, the Session idle with nothing started.

        Returns:
            The local ids of the document's blocks its writer is asked about

        Raises:
            RecordNotFoundException: no item has the id, or its document has no
                such block.
            InvalidOperationException: the item is no registered document or
                is done, or a block is answered or was asked about already.
        """
        item = self._existing(item_id)
        asked: list[str] = []
        with self._in_a_pass(item) as brain:
            for asking in questions:
                asked = self.pilot_store_service.ask_writer(
                    brain, f"{item.id}/{asking.block}", asking.question
                )
        return asked

    def note(
        self,
        item_id: uuid.UUID,
        block: str | None,
        *,
        text: str | None,
        suggested_answer: str | None,
        suggested_note: str | None,
        offer: str | None,
    ) -> StandingOutcome:
        """Pilot's note on the block `block`, by its local id, of the open
        prose item, or with none on the item as a whole, written as the
        pre-ruling pass's `note` writes it (F86.10), in the one Turn of a
        job's Session of the item's project placed for the pass, ended once
        it is written, the Session idle with nothing started. None of the
        four takes the standing note off.

        Raises:
            RecordNotFoundException: no item has the id, or its document has no
                such block.
            InvalidOperationException: as `note` refuses the call.
        """
        item = self._existing(item_id)
        with self._in_a_pass(item) as brain:
            return self.pilot_store_service.note(
                brain,
                item.id,
                None if block is None else f"{item.id}/{block}",
                text=text,
                suggested_answer=suggested_answer,
                suggested_note=suggested_note,
                offer=offer,
            )

    def alert(
        self, item_id: uuid.UUID, *, text: str | None, awaits: str | None
    ) -> StandingOutcome:
        """Pilot's alert on the open prose item that the block `awaits`,
        `<item id>/<local id>`, of another open item comes before its Send,
        written as the pre-ruling pass's `alert` writes it (F86.11), in a
        pass's Turn as `note` writes one. Neither takes the standing alert
        off.

        Raises:
            RecordNotFoundException: no item has the id, or the awaited block
                is not of the project.
            InvalidOperationException: as `alert` refuses the call.
        """
        item = self._existing(item_id)
        with self._in_a_pass(item) as brain:
            return self.pilot_store_service.alert(
                brain, item.id, text=text, awaits=awaits
            )

    def _existing(self, item_id: uuid.UUID) -> Item:
        item = self.db.get(Item, item_id)
        if item is None:
            raise RecordNotFoundException("Item", str(item_id))
        return item

    @contextmanager
    def _in_a_pass(self, item: Item) -> Iterator[Brain]:
        """The brain of a job's Session of `item`'s project placed for a
        pre-ruling pass, the server's, its one Turn running while the block
        runs and ended after it, the Session idle with nothing started."""
        now = self.db.scalar(select(func.now()))
        assert now is not None
        session = AgentSession(
            project_id=item.project_id,
            kind_code=JOB,
            cwd=STORE_REPO,
            token_hash=hashlib.sha256(uuid.uuid4().bytes).hexdigest(),
            state_code=SessionState.RUNNING,
            turns=1,
            turn_started_at=now,
        )
        self.db.add(session)
        self.db.flush()
        turn = Turn(
            session_id=session.id,
            seq=1,
            message=PASS_BRIEF,
            started_at=now,
            cause_code=TurnCause.BRIEF,
        )
        self.db.add(turn)
        self.db.flush()
        yield Brain(session.id, project_id_of(session), JOB)
        turn.ended_at = now
        session.state_code = SessionState.IDLE
        session.turn_ended_at = now
        self.db.flush()

    def clarify(self, item_id: uuid.UUID, reply: str | None) -> AgentSession:
        """The clarification run of the pre-ruling pass that asked about the
        registered document's blocks (`ask_writer`), with the writer's
        `reply`, or placed to run with none (F52.2; DB 254, 255). A spec's
        pass, which has no work item, is given one: the job after the turn of
        the run that registered the document, done. The run is placed on that
        run's conversation and in its environment, titled and its first Turn
        written as the pass's end places it. With `reply`, its turn is ended
        with it and its work item done: no controller call is made, and no
        job follows. With none, it is placed as the pass's end places it
        (`SessionStartService.clarify`), through the gate, its start run once
        this commits, its turn's end recording the reply.

        Returns:
            The clarification run's Session

        Raises:
            RecordNotFoundException: no item has the id.
            InvalidOperationException: its writer was asked nothing, or the
                pass that asked has its clarification run already; with no
                `reply`, the project is finished or archived.
        """
        item = self.db.get(Item, item_id)
        if item is None:
            raise RecordNotFoundException("Item", str(item_id))
        operation = f"place the clarification run of item {item_id}"
        pass_id = self.db.scalars(
            select(Turn.session_id)
            .join(WriterQuestion, WriterQuestion.turn_id == Turn.id)
            .join(Block, Block.id == WriterQuestion.block_id)
            .where(Block.document_id == item.id)
            .order_by(WriterQuestion.id)
            .limit(1)
        ).first()
        if pass_id is None:
            raise InvalidOperationException(operation, "its writer was asked nothing")
        if self.db.scalar(select(exists().where(ClarificationRun.pass_id == pass_id))):
            raise InvalidOperationException(
                operation, "the pass that asked has its clarification run already"
            )
        project = self.db.get_one(Project, item.project_id)
        # A registered document is a worker's run's (F85.1).
        assert item.created_by_session_id is not None
        writer = self.db.get_one(AgentSession, item.created_by_session_id)
        now = self.db.scalar(select(func.now()))
        assert now is not None
        if self.db.get(Work, pass_id) is None:
            self.record_service.place_work(
                project,
                self.db.get_one(AgentSession, pass_id),
                PASS_TITLE,
                trigger=WorkTrigger.WORKER_TURN_ENDED,
                trigger_item_id=writer.id,
            )
            self.record_service.work_done(pass_id, now)
        questions = asked(self.db, pass_id)
        if reply is None:
            self.document_service.lock_project(project)
            return self.session_start_service.clarify(
                self.db,
                project,
                pass_id,
                writer.id,
                title(questions),
                message(questions),
            )
        run = AgentSession(
            project_id=project.id,
            environment_id=writer.environment_id,
            kind_code=WORK_KIND,
            conversation_id=writer.conversation_id,
            cwd=writer.cwd,
            agent=writer.agent,
            token_hash=hashlib.sha256(uuid.uuid4().bytes).hexdigest(),
            state_code=SessionState.IDLE,
            turns=1,
            turn_started_at=now,
            turn_ended_at=now,
        )
        self.db.add(run)
        self.db.flush()
        turn = Turn(
            session_id=run.id,
            seq=1,
            message=message(questions),
            started_at=now,
            cause_code=TurnCause.CLARIFICATION,
        )
        turn.ended_at = now
        self.db.add(turn)
        self.record_service.place_work(
            project,
            run,
            title(questions),
            repo=self.db.get_one(Work, writer.id).repo,
        )
        self.db.add(
            ClarificationRun(id=run.id, pass_id=pass_id, reply=reply, replied_at=now)
        )
        self.record_service.work_done(run.id, now)
        self.db.flush()
        return run

    def answer_in_chat(
        self,
        project_id: uuid.UUID,
        block_id: str,
        value: str,
        person: str,
        *,
        note: str | None,
        to: str | None,
        tool_use_id: str | None,
    ) -> EffectLine:
        """The answer `value` of the person whose handle is `person` to the
        block `block_id`, `<item id>/<local id>`, or `project.md/<local id>` in
        a draft's definition chat, recorded through the project's open chat as
        its brain's `answer` records it (F42.1,
        F86.2), with `note` and, for `deferred`, `to`: the call
        `tool_use_id`'s effect in the chat's Turn in flight, the place *In the
        chat* goes to (F42.3).

        Raises:
            RecordNotFoundException: no project has the id, the block is not
                of it, or no person has the handle.
            InvalidOperationException: the project has no chat open, its chat
                has no turn in flight, or the record refuses the answer.
        """
        return self.pilot_store_service.answer(
            self._chats_brain(
                project_id,
                f"answer block {block_id} in the chat of project {project_id}",
            ),
            block_id,
            value,
            person,
            note=note,
            to=to,
            tool_use_id=tool_use_id,
        )

    def cancel_in_chat(
        self,
        project_id: uuid.UUID,
        item_id: uuid.UUID,
        person: str,
        *,
        tool_use_id: str | None,
    ) -> EffectLine:
        """The ask `item_id` called off on the word of the person whose handle
        is `person`, through the project's open chat as its brain's
        `cancel_ask` calls it off (DB 297): the call `tool_use_id`'s effect
        in the chat's Turn in flight.

        Raises:
            RecordNotFoundException: no project has the id, the item is not
                of it, or no person has the handle.
            InvalidOperationException: the project has no chat open, its chat
                has no turn in flight, or the record refuses the cancel.
        """
        return self.pilot_store_service.cancel_ask(
            self._chats_brain(
                project_id,
                f"cancel item {item_id} in the chat of project {project_id}",
            ),
            item_id,
            person,
            tool_use_id,
        )

    def stop_in_chat(
        self,
        project_id: uuid.UUID,
        item_id: uuid.UUID,
        *,
        reason: str | None,
        tool_use_id: str | None,
    ) -> EffectLine:
        """The work item `item_id` stopped by Pilot through the project's open
        chat as its brain's `stop_work` stops it (F86.4) and, with `reason`,
        closes it for good (DB 345): the call `tool_use_id`'s effect in the
        chat's Turn in flight.

        Raises:
            RecordNotFoundException: no project has the id, or the item is
                not of it.
            InvalidOperationException: the project has no chat open, its chat
                has no turn in flight, or the stop or the close is refused.
        """
        return self.pilot_store_service.stop_work(
            self._chats_brain(
                project_id,
                f"stop item {item_id} in the chat of project {project_id}",
            ),
            item_id,
            tool_use_id,
            reason=reason,
        )

    def finish_in_chat(
        self, project_id: uuid.UUID, *, archive: bool, tool_use_id: str | None
    ) -> EffectLine:
        """The project finished through its open chat as its brain's `finish`
        finishes it (F86.5), with `archive` Finish and archive: the call
        `tool_use_id`'s effect in the chat's Turn in flight, whose author the
        archive is recorded under.

        Raises:
            RecordNotFoundException: no project has the id.
            InvalidOperationException: the project has no chat open, its chat
                has no turn in flight, or the project's standing does not
                allow Finish.
        """
        return self.pilot_store_service.finish(
            self._chats_brain(project_id, f"finish project {project_id} in its chat"),
            tool_use_id,
            archive=archive,
        )

    def _chats_brain(self, project_id: uuid.UUID, operation: str) -> Brain:
        """The brain of the project's open chat, its turn in flight, read as
        pilot-store's gate reads it (`turn_running`).

        Raises:
            RecordNotFoundException: no project has the id.
            InvalidOperationException: the project has no chat open, or its
                chat has no turn in flight.
        """
        if self.db.get(Project, project_id) is None:
            raise RecordNotFoundException("Project", str(project_id))
        chat = self.db.scalars(
            select(AgentSession)
            .join(Chat, Chat.id == AgentSession.id)
            .where(Chat.project_id == project_id, Chat.closed_at.is_(None))
        ).one_or_none()
        if chat is None:
            raise InvalidOperationException(operation, "the project has no chat open")
        if not turn_running(self.db, chat, self.session_uses.of(chat)):
            raise InvalidOperationException(operation, "its chat has no turn in flight")
        return Brain(chat.id, project_id, chat.kind_code)

    def _worker(self, item_id: uuid.UUID, operation: str) -> Worker:
        """The work item's Session, as its bearer names it to `pilot-work`."""
        item = self.db.get(Item, item_id)
        if item is None or item.kind_code != WORK:
            raise RecordNotFoundException("Work item", str(item_id))
        session = self.db.get_one(AgentSession, item.id)
        if session.environment_id is None:
            raise InvalidOperationException(
                operation, f"work item {item.id} has no environment yet"
            )
        return Worker(
            session.id, project_id_of(session), session.environment_id, item.id
        )

    def _wait(self, item_id: uuid.UUID) -> Item:
        item = self.db.get(Item, item_id)
        if item is None or item.kind_code not in WAITS:
            raise RecordNotFoundException("Wait", str(item_id))
        return item
