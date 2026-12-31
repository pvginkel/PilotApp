"""The session start: a work item's Session brought up end to end, from its
rows to its brief's send (design 2 §13.2, §13.4, §13.5, §7.1; F88.1, F125,
F141.5, F143.1; decision 38), and a brain session's, a chat's, in the store
(design 3 §12; F50, F81).

`start_work` places a work item by repository, `owner/Name`, in the caller's
transaction: its Item, its Work, which keeps the repository, its Session, with
no Environment until its start provides one (DB 107), and its first Turn, the
brief. The gate (§13.4) decides the Session's state: `held` while it is
closed, with nothing run for it, else `starting`. A `starting` Session's start
loop, `start:<id>`, runs once that commits: it takes a free environment of
the pool made from the repository, the take committed before any controller
call and the environment then renamed after the Project and reset, or creates
one, whose row commits before its bring-up is waited on; then it creates the
headless session, Pilot's MCP server handed to it with a token minted for it
(`PilotServer`), and sends the brief, whose `202` starts the relay.
`start_work_in` places one in an environment by name instead, its Session
there from its birth (DB 344): its loop starts that environment and goes on
from the headless create. A Session of a use that brings the environment it
was placed in up for a person (`SessionUse.for_person`), a chat's run, has it
started by Pilot's start for a person (`Agents.bring_up_for_person`), which takes no claim,
rather than under the server's claim, the outage there holding it as any
call the controller does not answer. The token's
hash is the Session's from the commit that makes the create's controller
session its own, before any Turn goes to that session. Each phase the
start enters is a `server` record in no Turn (DB assertion 220), and each such
record rebuilds the current line in its transaction.

A brain session's start, its rows written by its caller (`start_brain`), passes
the gate as a work item's does, taking no slot; a chat's is never held for the
pause, nor is a job's that the pause lets through, the setup's or Pilot's read
of a document (`start_gate.pause_lets_through`), and a job's waits while
another job of its project is before it (F59.2). So does a Session on no
project, whose use answers the same: which reasons hold it, and whether it
takes the store, are asked of each Session (`SessionUse.gate`,
`SessionUse.in_store`); one that takes none is refused for no store. A job is
placed with no Turn: its brief is composed from the record as it stands when
the gate lets it go on (F59), as its first Turn, its Work's switch the one that
brief states (F54.7).
Its environment is the store as it stands when its start takes one
(`EnvironmentStore`): its row made on Pilot's first touch, then started
(`EnvironmentService.start`); no timer of Pilot's stops the store. Its create
is boxed (`scoped_create`), and a `422` while its project's folder is not yet
on disk is made again for a bounded time (`FOLDER_WAIT_SECONDS`), then fails
the start with the controller's title (TD §4.2; F125).

A start that meets a call the controller does not answer goes back to `held`
with its rows as they stand, the outage on (DB 230). Every other failure of the
controller during the start leaves the Session `failed` with its `error` and a
`server` record saying so, its brief no longer in flight, and nothing is
retried (F125).

When the gate may have moved — a usage halt on or off, at a reading or a
stale window's minute (`UsageWatcher`); the outage on or off, off at the
probe's success or the fleet stream's reconnect; a work item's start, which takes its
slot (`WorkSlots.took`); a work item's end, its turn's `result`, its Stop, its
failure or a stop made elsewhere, which frees its slot (`WorkSlots.left`) —
the held Sessions it opens for move to `starting` in `created_at` order, each
under its lock while it is still `held`, a work item whose Project has no
slot passed over, and a job behind another of its project; each loop resumes
its start where the rows left it. A job's end, its last turn's, its failure or
its stop, opens the gate for its project's next job (`WorkSlots.left`). A
work item it still holds has its line told again, its reason read anew. The
probe, the controller's readiness call, runs on the scheduler's tick while the
outage holds.

Each period a Session's start is `held` is a Hold, of the kind of the gate's
reason (`holds`; DB 360 to 362): opened in the transaction that writes the
Session `held`, turned where the release reads another reason for it, and
ended as it leaves `held`, let go, stopped or withdrawn. The environment a
held start will take is kept up for it, its own or a free one of its
repository, but under a pause or a usage halt, when it goes by the shutdown
timer (`environment_free`; F171.1). A project's pause
and a Store Update's start ask for the release too, which moves no Session
on and turns the Holds of those it reads.

The lock order (P-45). A start, a Resume and the release take their locks in
one order: the Project's row, then the Session's, then the slot's
(`WorkSlots.lock`), then an Environment's, the release taking a job's
Project's row shared. A start that places a work item
locks its Project's row as `next_seq` does, so its Item's birth takes no lock
stronger than one it holds. The start loop's transactions lock no Project
row: no controller call is made while one is locked.

At STARTUP the job's reconcile runs the start loop of every Session still
`starting`, which resumes where its rows left it, and opens the gate for the
held ones (§8.2). Each write the run makes is conditional on the rows it read,
under the Session's lock, so it writes nothing over a Stop made meanwhile, and
a second process running the same start (§8.1) changes nothing the first has
written.

A work item's Stop ends its Session where it is (F67.1): a turn in flight is
interrupted after the commit, and a start held or under way ends, nothing of it
sent afterwards. Finish and Archive stop every Session of the project so (F5.1,
F128.1), and Reopen a finished project's chat (F5.5); a usage halt's hard stop
every running work item, by Pilot, its nudge owed (F135.6; DB 269); and the
store's update every job, Chat and Conversation running or starting, by Pilot
(F144.3; DB 279, 280). A person stops a job only by Stop and take over on a document that
is Pilot's (F28.9, F26.3), which also stops, by them, what the server would
go on with from rest: a nudge owed, the lift's retry. Its Resume
writes a server-own Turn, "continue", or the ended Turn's
message while the Session has no conversation (R15's rule), and passes the gate
as a start does (F67.2): `held`, or `starting`, its loop sending the Turn to
its controller session, or to one created anew, its environment started again,
when that one is gone or its environment is not running (§9.6), never reset. A
Resume with no conversation to continue is a fresh start (review B1): in a
headless session of its own, in its environment reset, or in one taken or
created when it has none or that one is gone or deleting. A work item placed
in an environment by name runs there from its birth (F86.9; DB 344): its
start, a fresh Resume's included, takes, makes, names and resets no
environment, and starts the one named when it is stopped.

A nudge (F135.3, F141.3; DB 232) carries a work item on as a Resume does, its
Turn the nudge's words: owed to one the hard stop stopped, and to one whose
turn ended on a `halted:` line (`WorkItemUse`; D379, D380), it goes once
nothing holds it — every usage halt lifted, the project neither paused,
finished nor archived, the item open, and after a `halted:` line the halt file
gone from its environment and, where the line names a usage limit no halt
covers, its time come by the clock (`nudge_clock`; D381) — on a loop of its
own, `start:nudges`. A halt's turn (`UsageWatcher`), a project's resume, the
end of a turn on that line and the halt file's delete (`HaltFileService`) ask
for that loop; so do the job's reconcile, and the nudges' timer on every tick
while one owed is held by nothing. A person's Resume clears the nudge owed: one
continuation, never two.

The nudge is owed too to a work item or a job whose turn died at the quota
wall (`quota_wall`), `failed` from its turn's end: it goes once a reading
confirmed the wall and there is quota again, a work item's with every usage
halt lifted as well, a job's under a pause that lets its start through too,
and it is a job's one continuation, its queue read as its start's is. Before
any nudge, the loop settles each wall a reading decided missed: its nudge owed
no more, it is the failed end it is, and a pass's questions go to the writer
then (DB 254). A job's continuation whose start fails puts them to the writer
once its failure commits.

The close that leaves no document of a work item's ended run open continues its
conversation (`continue_run`; decision 44, F26.7): a new work item placed in the
close's transaction, its Session in the run's environment from then on, never
reset, through the gate as any start. Before its environment is brought up,
its start writes back what the documents it carries still owe (F65.1), and a
write-back the controller refused fails it with the controller's reason
(F125), one refused for a reason of the controller's own once its wait has
passed (`WriteBackService`); its Resume owes those again, and sends the
continuation's message, not
"continue", while no Turn of its Session has gone out.
"""

import logging
import uuid
from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.agents.calls import EnvironmentAnswer
from app.exceptions import InvalidOperationException, RecordNotFoundException
from app.models import (
    ClarificationRun,
    Item,
    Project,
    Turn,
    Work,
)
from app.models import Session as AgentSession
from app.models.reference import (
    SessionState,
    TurnCause,
)
from app.services.controller_problems import ControllerProblem, ControllerProblemType
from app.services.environment_store import NO_STORE
from app.services.holds import turn_hold
from app.services.pilot_server import unheld_token_hash
from app.services.project_uses import standing
from app.services.session_scope import GRANTS_FILE
from app.services.session_start_held import _HeldWritten
from app.services.session_start_resume import ResumeLayer, _closed
from app.services.session_start_stops import _work_named
from app.services.start_gate import (
    WORK_KIND,
)
from app.services.working_on import handed_back_in
from app.services.working_on_reading import Reading
from app.utils.after_commit import after_commit

logger = logging.getLogger(__name__)

THE_STORE = "it is the store's environment, where no work item runs"
"""Why a work item is not placed by name in the store, or in the one a
`create` replaced, which the server never starts again (DB 344, 647)."""

HANDED_BACK = "Handed back to the operator, so leave these to them: {blocks}."
"""The continuation's line naming the blocks of its run's claims and
researches the reading handed back to the person (`working_on`)."""


class SessionStartService(ResumeLayer):
    """Brings Sessions up through the gate: writes each `held` or `starting`,
    runs the start loop of each `starting` one, and moves the held ones on
    when the gate opens."""

    def start_work(
        self,
        db: Session,
        project_id: uuid.UUID,
        repo: str,
        *,
        title: str,
        brief: str,
        message: str,
        cwd: str,
        plan_task_id: str | None = None,
        agent: str | None = None,
        model: str | None = None,
        reasoning_effort: str | None = None,
    ) -> Work:
        """Place a work item titled `title` on the project's timeline, by the
        repository `repo`, on the plan's task `plan_task_id` when given, and
        write its `work` Session's start, in the caller's transaction: its
        Item, its Work, which keeps `repo` and `brief`, the brain's text (DB
        652), and its Session one id (DB Work, decision 3), its first Turn
        `message`, the brief with the server's trailer. The repository,
        `cwd`, and the agent, model and effort where given are taken as the
        placement gives them (F61.1). The Session has no
        Environment until its start provides one (DB 107), and the hash of a
        token no one holds until its create mints the one its controller
        session carries (`run`). It passes the gate (§13.4): `held` while
        the gate is closed for it, with nothing run, its slot counted under
        the slot's lock; else `starting`, its start run once this commits. No
        controller call is made.

        Nothing of a finished or an archived project starts (F5.1, F128.1):
        the project's row is read under the lock its Item's birth takes
        (`next_seq`), so a start and a Finish or an Archive never interleave,
        and two starts of the project take it one after the other.

        Returns:
            The Work

        Raises:
            InvalidOperationException: No controller is configured, or the
                project is finished or archived
            RecordNotFoundException: No Project has the id, or its plan has
                no task `plan_task_id`
        """
        return self._place(
            db,
            project_id,
            f"place a work item of {repo}",
            repo=repo,
            environment_id=None,
            title=title,
            brief=brief,
            message=message,
            cwd=cwd,
            plan_task_id=plan_task_id,
            agent=agent,
            model=model,
            reasoning_effort=reasoning_effort,
        )

    def named_environment(self, db: Session, environment_id: str) -> EnvironmentAnswer:
        """The environment a work item is to be placed in by name
        (`start_work_in`), asked of Agents before the placing writes and takes a
        lock: the caller's transaction ends before that (`EnvironmentCopies.asked`),
        and the answer is for its next one, which has a copy of the environment by
        it. The
        controller is asked whether Pilot has a copy or not: a
        Conversation's caller has one the controller may not know
        (`CallerEnvironmentService.row`), and the work must start there.

        Raises:
            InvalidOperationException: No controller is configured
            RecordNotFoundException: The controller has no such environment
            ControllerUnreachable: The controller did not answer
            ExternalServiceException: The controller failed otherwise
        """
        if not self._controller_configured:
            raise InvalidOperationException(
                f"place a work item in {environment_id}", "no controller is configured"
            )
        try:
            return self._copies.asked(db, environment_id)
        except ControllerProblem as problem:
            if problem.problem_type is not ControllerProblemType.NOT_FOUND:
                raise
            raise RecordNotFoundException("Environment", environment_id) from problem

    def store_grants(self, db: Session) -> str:
        """The store's grants file, `GRANTS_FILE`, as its checkout holds it now,
        read off the store's share before a work item's placing takes a lock:
        its brief takes its grants text from it.

        Raises:
            InvalidOperationException: No controller is configured, or there
                is no store
            ControllerUnreachable: The controller did not answer
            ExternalServiceException: The controller failed otherwise, or has
                no such file
        """
        if not self._controller_configured:
            raise InvalidOperationException(
                "place a work item", "no controller is configured"
            )
        store = self._stores.store_id(db)
        if store is None:
            raise InvalidOperationException("place a work item", NO_STORE)
        return self._container.agents().read_file(store, GRANTS_FILE).data.decode()

    def start_work_in(
        self,
        db: Session,
        project_id: uuid.UUID,
        environment_id: str,
        *,
        title: str,
        brief: str,
        message: str,
        cwd: str,
        plan_task_id: str | None = None,
        agent: str | None = None,
        model: str | None = None,
        reasoning_effort: str | None = None,
    ) -> Work:
        """Place a work item titled `title` on the project's timeline in the
        environment `environment_id`, by name, and write its `work` Session's
        start, in the caller's transaction, as `start_work` writes one placed
        by repository, but for its placement (DB 344; F86.9): its Work keeps
        no `repo`, and its Session is in the environment from its birth, held
        or not. Its start takes, makes, names and resets no environment, its
        Resume on a new conversation included: it starts the one named when
        it is stopped, under the server's claim (F88.1), and runs there
        beside whatever else runs there. The environment's row is the
        caller's to make first, by the answer it asked for (`named_environment`).
        No controller call is made.

        Returns:
            The Work

        Raises:
            InvalidOperationException: No controller is configured, the
                environment is the store, or the project is finished or
                archived
            RecordNotFoundException: No Project has the id, or its plan has
                no task `plan_task_id`
        """
        return self._place(
            db,
            project_id,
            f"place a work item in {environment_id}",
            repo=None,
            environment_id=environment_id,
            title=title,
            brief=brief,
            message=message,
            cwd=cwd,
            plan_task_id=plan_task_id,
            agent=agent,
            model=model,
            reasoning_effort=reasoning_effort,
        )

    def _place(
        self,
        db: Session,
        project_id: uuid.UUID,
        operation: str,
        *,
        repo: str | None,
        environment_id: str | None,
        title: str,
        brief: str,
        message: str,
        cwd: str,
        plan_task_id: str | None,
        agent: str | None,
        model: str | None,
        reasoning_effort: str | None,
    ) -> Work:
        """A work item placed by exactly one of the repository `repo` and
        the environment `environment_id`, its Session written through the
        gate (`start_work`, `start_work_in`)."""
        if not self._controller_configured:
            raise InvalidOperationException(operation, "no controller is configured")
        if environment_id is not None and self._stores.is_a_store(db, environment_id):
            raise InvalidOperationException(operation, THE_STORE)
        project = standing(db, project_id, births=True)
        refusal = _closed(project)
        if refusal is not None:
            raise InvalidOperationException(operation, refusal)
        session = AgentSession(
            project_id=project_id,
            environment_id=environment_id,
            kind_code=WORK_KIND,
            cwd=cwd,
            agent=agent,
            model=model,
            reasoning_effort=reasoning_effort,
            token_hash=unheld_token_hash(),
            turns=1,
        )
        # The gate is read before the row is written: the slot's lock comes
        # before an Environment's, whose key the insert of a row naming it
        # takes (the lock order).
        held = self._held(db, session)
        now = datetime.now(UTC)
        session.state_code = (
            SessionState.STARTING if held is None else SessionState.HELD
        )
        session.turn_started_at = now
        db.add(session)
        db.flush()
        db.add(
            Turn(
                session_id=session.id,
                seq=1,
                message=message,
                started_at=now,
                cause_code=TurnCause.BRIEF,
            )
        )
        db.flush()
        work = self._container.record_service().place_work(
            project, session, title, plan_task_id, repo=repo, brief=brief
        )
        if held is None:
            self._begin(db, session)
        else:
            turn_hold(db, session, held, now)
            after_commit(_HeldWritten(self))
            logger.info("Session %s is held at its start: %s", session.id, held.reason)
        return work

    def start_brain(self, db: Session, session: AgentSession, operation: str) -> None:
        """A brain Session's start through the gate (§13.4), in the caller's
        transaction, which holds what its use locks before the Session's row:
        `held` while the gate is closed for it, of the reasons its use's gate
        takes (`SessionUse.gate`), else `starting`, its start run once this
        commits. Its Turn to send is its caller's, or its use's brief
        (`SessionUse.brief`), composed as the record stands at its Session's
        `created_at`, the instant its caller placed it. No controller call is
        made.

        Raises:
            InvalidOperationException: No controller is configured, or there
                is no store for a start that takes it (`SessionUse.in_store`)
        """
        if not self._controller_configured:
            raise InvalidOperationException(operation, "no controller is configured")
        if (
            self._uses().of(session).in_store(db, session)
            and self._stores.store_id(db) is None
        ):
            raise InvalidOperationException(operation, NO_STORE)
        held = self._held(db, session)
        if held is None:
            session.state_code = SessionState.STARTING
            self._uses().of(session).brief(db, session, session.created_at)
            self._begin(db, session)
        else:
            session.state_code = SessionState.HELD
            turn_hold(db, session, held, datetime.now(UTC))
            after_commit(_HeldWritten(self))
        self._moved(db, session, state=True)
        logger.info(
            "Session %s starts%s",
            session.id,
            "" if held is None else f", held: {held.reason}",
        )

    def continue_run(
        self,
        db: Session,
        project: Project,
        run_id: uuid.UUID,
        released: Item,
        message: str,
    ) -> AgentSession:
        """The conversation of the work item `run_id`, its run ended and every
        document it registered closed, continued as a new work item (decision
        44, F26.7), in the caller's transaction, which holds the project's row
        exclusively: titled as the run, its trigger the Item `released` whose
        close released it, as `_resume_conversation` places it, its first
        Turn `message` and a line naming each block of the run's claims and
        researches the reading handed back to the person, which it leaves to
        them (`working_on.handed_back_in`).

        Returns:
            The continuation's Session

        Raises:
            InvalidOperationException: The project is archived
        """
        title = db.get_one(Item, run_id).title
        # A work item is titled at its placement.
        assert title is not None
        handed_back = handed_back_in(Reading(db), run_id)
        if handed_back:
            blocks = ", ".join(
                f"{local_id} of {path} ({document_id})"
                for document_id, path, local_id in handed_back
            )
            message = f"{message}\n{HANDED_BACK.format(blocks=blocks)}"
        session = self._resume_conversation(
            db,
            project,
            run_id,
            title,
            message,
            TurnCause.CONTINUATION,
            released.id,
            f"continue {_work_named(db, run_id)}",
        )
        logger.info("Session %s continues session %s", session.id, run_id)
        return session

    def clarify(
        self,
        db: Session,
        project: Project,
        pass_id: uuid.UUID,
        run_id: uuid.UUID,
        title: str,
        message: str,
    ) -> AgentSession:
        """The conversation of the work item `run_id` resumed by its
        clarification run (DB decision 63, 254), which puts the questions the
        job `pass_id` asked about its documents to their writer, in the
        caller's transaction, which holds the project's row exclusively:
        titled `title`, with no trigger Item, the pass its role's, as
        `_resume_conversation` places it.

        Returns:
            The clarification run's Session

        Raises:
            InvalidOperationException: The project is finished or archived
        """
        session = self._resume_conversation(
            db,
            project,
            run_id,
            title,
            message,
            TurnCause.CLARIFICATION,
            None,
            f"place {title}",
        )
        db.add(ClarificationRun(id=session.id, pass_id=pass_id))
        db.flush()
        logger.info(
            "Session %s clarifies session %s on session %s's conversation",
            session.id,
            pass_id,
            run_id,
        )
        return session

    def _resume_conversation(
        self,
        db: Session,
        project: Project,
        run_id: uuid.UUID,
        title: str,
        message: str,
        cause: TurnCause,
        trigger_item_id: uuid.UUID | None,
        operation: str,
    ) -> AgentSession:
        """A new work item `title` on the conversation of the work item
        `run_id`, its trigger Item `trigger_item_id`, and no Work Trigger, in
        the caller's transaction, which holds the project's row exclusively:
        at the project's next place, on the run's plan task while the plan
        still has it, none once it was removed. Its Session is in the run's
        environment from its placement on, held or not, so the environment is
        never free between the two (DB 240, §13.5), and continues the run's
        conversation, never reset (DB 241), on the run's cwd, agent, model and
        effort, its first Turn `message`, sent for `cause`; its Work keeps the
        run's repository.
        It passes the gate as `start_work`'s does, and waits while another
        Session runs or starts on the conversation (DB 183): `held` while the
        gate is closed for it, else `starting`, its start run once this
        commits. No controller call is made.

        Raises:
            InvalidOperationException: The project is finished or archived,
                refused as `operation`
        """
        refusal = _closed(project)
        if refusal is not None:
            raise InvalidOperationException(operation, refusal)
        run = db.get_one(AgentSession, run_id)
        record = self._container.record_service()
        task = db.get_one(Item, run_id).plan_task_id
        if task is not None and not record.in_the_plan(project, task):
            task = None
        now = datetime.now(UTC)
        session = AgentSession(
            project_id=project.id,
            environment_id=run.environment_id,
            kind_code=WORK_KIND,
            conversation_id=run.conversation_id,
            cwd=run.cwd,
            agent=run.agent,
            model=run.model,
            reasoning_effort=run.reasoning_effort,
            token_hash=unheld_token_hash(),
            state_code=SessionState.HELD,
            turns=1,
            turn_started_at=now,
        )
        db.add(session)
        db.flush()
        db.add(
            Turn(
                session_id=session.id,
                seq=1,
                message=message,
                started_at=now,
                cause_code=cause,
            )
        )
        db.flush()
        held = self._held(db, session)
        if held is None:
            session.state_code = SessionState.STARTING
        record.place_work(
            project,
            session,
            title,
            task,
            repo=db.get_one(Work, run_id).repo,
            trigger_item_id=trigger_item_id,
        )
        if held is None:
            self._begin(db, session)
        else:
            turn_hold(db, session, held, now)
            after_commit(_HeldWritten(self))
            logger.info("Session %s is held at its start: %s", session.id, held.reason)
        return session
