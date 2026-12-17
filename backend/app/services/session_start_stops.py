"""The session start's stops: a Session's Stop and a take-over, a work item's
close for good, the stops of a usage halt's hard stop, of a project's end and
of the store's update, a pass stopped elsewhere, and a job withdrawn before
its brief (`SessionStartService`)."""

import logging
import uuid
from collections.abc import Collection
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import partial

from sqlalchemy import exists, or_, select
from sqlalchemy.orm import Session

from app.database import scoped_session
from app.engine.record_close import ARCHIVED
from app.engine.record_work_items import close_refusal
from app.exceptions import InvalidOperationException
from app.models import (
    Chat,
    Conversation,
    Item,
    Project,
    User,
    Work,
)
from app.models import Session as AgentSession
from app.models.reference import (
    RecordKind,
    SessionState,
    UserKind,
    WorkTrigger,
)
from app.services.handing import hand_over, sides
from app.services.holds import turn_hold, turn_rest
from app.services.project_uses import project_id_of, standing
from app.services.relay_service import STOPPED_UNSENT
from app.services.session_start_held import START_JOB, _latest_turn
from app.services.session_start_loop import StartLoopLayer
from app.services.start_gate import (
    JOB_KIND,
    WORK_KIND,
)
from app.services.supervisor import LoopHandle
from app.services.working_on import flying
from app.utils.after_commit import after_commit

logger = logging.getLogger(__name__)

HARD_STOP_KEY = "hard-stop"
"""The key of the start job's loop that stops the running work items under a
usage halt's hard stop."""

PASS_STOPPED_KEY = "pass-stopped"
"""The key, with the Session's id, of the start job's loop that places the
debrief's notice a pass stopped elsewhere owes (`_pass_stopped`)."""

PILOTS_OWN = "it is Pilot's own work"
"""Why a person's Stop and Resume do not take a job (F26.3)."""

STOPPABLE = (SessionState.RUNNING, SessionState.STARTING, SessionState.HELD)
"""The states a Stop ends a Session in: a turn in flight, a start under way or
held at the gate."""

UPDATE_STOPS = (SessionState.RUNNING, SessionState.STARTING)
"""The states the store's update stops a Session in the store in: a turn in
flight or a start under way. A held one has not started, and goes on at the
lift (DB 279)."""

_STOP_REFUSALS = {
    SessionState.IDLE: "its turn has ended",
    SessionState.STOPPED: "it is stopped already",
    SessionState.ENDED: "its session has ended",
    SessionState.FAILED: "it has failed",
}

_CHAT_STOP_REFUSALS = {
    SessionState.IDLE: "it is not answering",
    SessionState.STOPPED: "it was stopped already",
    SessionState.ENDED: "its session has ended",
    SessionState.FAILED: "its session failed to start",
}

_CLOSE_REFUSALS = {
    SessionState.HELD: "its start waits at the gate, and its Stop comes first",
    SessionState.STARTING: "it is starting, and its Stop comes first",
    SessionState.RUNNING: "it is running, and its Stop comes first",
    SessionState.IDLE: "its turn has ended",
    SessionState.ENDED: "its session has ended",
}
"""Why an open work item neither `stopped` nor `failed` takes no close for
good (DB 345); Pilot's close meets the last two alone, stopping what a Stop
takes."""

_RESUMABLE = (SessionState.STOPPED, SessionState.FAILED)


@dataclass(frozen=True)
class _PassStopped:
    # `after_commit()` runs a callback equal to one it holds once.
    starts: "StopsLayer"
    session_id: uuid.UUID

    def __call__(self) -> None:
        # On a loop of its own, as `_StartFailed`.
        self.starts._supervisor.start_loop(
            START_JOB,
            partial(self.starts._pass_stopped, self.session_id),
            key=f"{PASS_STOPPED_KEY}:{self.session_id}",
        )


class StopsLayer(StartLoopLayer):
    """Stops a Session where it is, and closes a work item for good."""

    def hard_stop(self) -> None:
        """A usage halt whose setting is the hard stop holds: every running
        work item stopped on a loop of its own (F135.6). A call while that
        loop runs has it run once more."""
        self._supervisor.start_loop(
            START_JOB, self.stop_halted, key=HARD_STOP_KEY, again=True
        )

    def stop_halted(self, handle: LoopHandle) -> None:
        """The hard stop's loop's run: each work item's Session `running`, in
        `created_at` order, stopped by Pilot as a Stop stops one, its nudge
        owed (DB 269, 232) and its Hold for the halt opened, each in a
        transaction of its own, under its lock while it still runs and a
        hard-stop halt still holds."""
        with scoped_session(self._container) as db:
            running = db.scalars(
                select(AgentSession.id)
                .where(
                    AgentSession.kind_code == WORK_KIND,
                    AgentSession.state_code == SessionState.RUNNING,
                )
                .order_by(AgentSession.created_at, AgentSession.id)
            ).all()
        for session_id in running:
            if handle.stopping:
                return
            with scoped_session(self._container) as db:
                self._stop_halted(db, session_id)

    def stoppable_for_update(self, db: Session) -> list[uuid.UUID]:
        """The Sessions the store's update stops (DB 279): every one in the
        store (`EnvironmentStore.in_store`) `running` or `starting`, in
        `created_at` order."""
        return list(
            db.scalars(
                select(AgentSession.id)
                .where(
                    self._stores.in_store(self._uses()),
                    AgentSession.state_code.in_(UPDATE_STOPS),
                )
                .order_by(AgentSession.created_at, AgentSession.id)
            )
        )

    def stop_for_update(self, db: Session, session_id: uuid.UUID) -> None:
        """The store's update's stop of a Session in the store, by Pilot, in
        the caller's transaction, as `_stop` writes a Stop, under its lock
        while it is still `running` or `starting` (DB 279, 280): a turn in
        flight is interrupted once this commits, and a Chat and a
        Conversation stay open, each with its thread. A work item's, which
        runs in an environment of its own, is never stopped so."""
        session = self._records(db).lock_session(session_id)
        if session.state_code not in UPDATE_STOPS or not db.scalar(
            select(
                exists().where(
                    AgentSession.id == session_id,
                    self._stores.in_store(self._uses()),
                )
            )
        ):
            return
        self._stop(db, session, _pilot(db), datetime.now(UTC))

    def stop(self, db: Session, session_id: uuid.UUID, person: User) -> AgentSession:
        """`person`'s Stop of a work item, in the caller's transaction (F67.1):
        its Session `stopped` where it is, as `_stop` writes it; one idle with
        its nudge owed, its run halted or paused at its turn's end, as Stop and
        take over stops it (`_stop_at_rest`), not done (D097). A Block its
        run held is handed to the person at the stop (`hand_over`).

        Returns:
            The Session, `stopped`

        Raises:
            RecordNotFoundException: No Session has the id
            InvalidOperationException: The Session is no work item's, is a
                job's, Pilot's own (F26.3), or it is neither running, starting,
                held at the gate nor idle with its nudge owed
        """
        session = self._records(db).lock_session(session_id)
        operation = f"stop {_work_named(db, session_id)}"
        if db.get(Work, session_id) is None:
            raise InvalidOperationException(operation, "it is no work item")
        if session.kind_code == JOB_KIND:
            raise InvalidOperationException(operation, PILOTS_OWN)
        at = datetime.now(UTC)
        handing = sides(db, project_id_of(session))
        if session.state_code in STOPPABLE:
            self._stop(db, session, person, at)
        elif (
            session.state_code == SessionState.IDLE
            and session.nudge_owed_at is not None
        ):
            self._stop_at_rest(db, session, person, at)
        else:
            raise InvalidOperationException(
                operation, _STOP_REFUSALS[session.state_code]
            )
        hand_over(db, handing, at)
        return session

    def close(
        self,
        db: Session,
        session_id: uuid.UUID,
        user: User,
        *,
        reason: str | None = None,
    ) -> AgentSession:
        """A work item's close for good, in the caller's transaction (DB 345
        to 350): a person's Close, taken while its Session is `stopped`,
        whoever stopped it, or `failed`, or while it waits on its documents,
        done at its turn's end, the latest of its conversation, a document of
        that conversation open (`close_refusal`); or, with `reason`, Pilot's,
        which takes those as they stand and first stops, by Pilot, one its
        Stop takes (`stop`). The item is done `cancelled` by `user`, with
        `reason` its Work's `done_note` (`RecordService.close_work`). The
        Session stays as it stands, `stopped` or `failed`, or `idle` or
        `ended` where its turn had ended, owed its nudge no more, its Hold
        ended, and holds its environment no more (`EnvironmentService`). A
        Block its run held until this close is handed to the person at it
        (`hand_over`), but through the job after its turn while that is to
        come or in flight. The documents an open one registered are read once
        this commits, or once its stopped turn has ended
        (`TurnEndReadService.run_closed`); one whose turn had ended had its
        read, the job after its turn and its debrief's notice from that end,
        and the close makes none of them again (DB 651).

        The project's row is locked exclusively, as an item's close locks it,
        so the close and a Resume, an Archive, or the close of a document of
        its run, which reads whether its conversation goes on, never
        interleave.

        Returns:
            The Session, as it stands

        Raises:
            RecordNotFoundException: No Session has the id
            InvalidOperationException: The Session is no work item's or is a
                job's, Pilot's own (F26.3); its item is done and does not
                wait on its documents: closed for good, done otherwise than
                at its turn's end, its conversation gone on, or no document
                of it open; its project is archived; or its item is open, it
                is neither stopped nor failed, and `reason` is none or its
                Stop would not take it: its turn ended, or its session ended
        """
        operation = f"close {_work_named(db, session_id)}"
        records = self._records(db)
        unlocked = records.require_session(session_id)
        if db.get(Work, session_id) is None:
            raise InvalidOperationException(operation, "it is no work item")
        project = standing(db, project_id_of(unlocked), births=True)
        session = records.lock_session(session_id)
        if session.kind_code == JOB_KIND:
            raise InvalidOperationException(operation, PILOTS_OWN)
        item = db.get_one(Item, session_id, populate_existing=True)
        refusal = close_refusal(db, item)
        if refusal is None and project.archived:
            refusal = ARCHIVED
        if refusal is not None:
            raise InvalidOperationException(operation, refusal)
        waiting = item.done_at is not None
        before = session.state_code
        at = datetime.now(UTC)
        handing = sides(db, project.id)
        if not waiting and before not in _RESUMABLE:
            if reason is not None and before in STOPPABLE:
                self._stop(db, session, user, at)
            elif (
                reason is not None
                and before == SessionState.IDLE
                and session.nudge_owed_at is not None
            ):
                self._stop_at_rest(db, session, user, at)
            else:
                raise InvalidOperationException(operation, _CLOSE_REFUSALS[before])
        self._container.record_service().close_work(
            project, session_id, user, operation, note=reason
        )
        session.nudge_owed_at = None
        turn_hold(db, session, None, at)
        hand_over(db, handing, at)
        if not waiting:
            self._container.turn_end_read_service().run_closed(db, session)
        logger.info(
            "Session %s closed for good by %s, %s%s",
            session_id,
            user.handle,
            before,
            ", waiting on its documents" if waiting else "",
        )
        return session

    def take_over(
        self, db: Session, work_ids: Collection[uuid.UUID], person: User
    ) -> None:
        """`person`'s Stop and take over of the Works `work_ids`, a job's
        among them (F28.9, F26.3), in the caller's transaction, which holds
        their project's row: each under its lock, taken in id order, while
        it is still in flight (DB 294). One running, starting or held is
        stopped as a Stop stops it (`_stop`). One the server would go on with
        from rest, idle or stopped with its nudge owed, or a job the unlifted
        Store Update stopped, is `stopped` by `person` now, its turn as it
        ended; one failed at the quota wall stays `failed`. None is owed its
        nudge afterwards, none has a Hold open, and the lift retries none: it
        retries Pilot's stops alone (DB 280, 281). A pass among them, the job
        after a worker's turn, is at its end, whatever state it was found in:
        the debrief's notice of the run whose turn it took is placed now (DB
        609), under the project's row, which the caller holds exclusively.
        The Blocks the stops leave to a person are handed at them
        (`hand_over`)."""
        records = self._records(db)
        locked = [records.lock_session(work_id) for work_id in sorted(work_ids)]
        at = datetime.now(UTC)
        # The Works are of one project, whose row the caller holds.
        project = db.get_one(Project, locked[0].project_id)
        handing = sides(db, project.id)
        for work_id in sorted(flying(db, work_ids)):
            session = db.get_one(AgentSession, work_id)
            before = session.state_code
            if before in STOPPABLE:
                self._stop(db, session, person, at)
            elif before in (SessionState.IDLE, SessionState.STOPPED):
                self._stop_at_rest(db, session, person, at)
            else:
                self._moved(db, session, state=True)
            session.nudge_owed_at = None
            turn_hold(db, session, None, at)
            self._container.record_service().debrief_notice_after_pass(
                project, db.get_one(Work, work_id)
            )
            logger.info(
                "Session %s taken over by %s, %s", work_id, person.handle, before
            )
        hand_over(db, handing, at)

    def stop_chat(
        self, db: Session, session_id: uuid.UUID, person: User, operation: str
    ) -> AgentSession:
        """`person`'s Stop of Pilot's answer in a chat, whoever sent its
        message, in the caller's transaction (F44): its Session `stopped`
        where it is, as `_stop` writes a work item's Stop. A Conversation's
        turn is stopped so by its caller (`ConversationService`).

        Returns:
            The Session, `stopped`

        Raises:
            InvalidOperationException: The Session is neither running,
                starting nor held at the gate, refused as `operation`
        """
        session = self._records(db).lock_session(session_id)
        if session.state_code not in STOPPABLE:
            raise InvalidOperationException(
                operation, _CHAT_STOP_REFUSALS[session.state_code]
            )
        self._stop(db, session, person, datetime.now(UTC))
        return session

    def stop_project(
        self, db: Session, project: Project, person: User, at: datetime
    ) -> None:
        """Every Session of the project running, starting or held, a Chat's
        and a Conversation's among them, stopped by `person` at `at` as a
        Stop stops a work item: Finish's and Archive's (F5.1, F128.1), and
        Reopen's of a finished project's chat and conversations (F5.5; DB
        334). Each of its Sessions at rest that is owed its nudge has its
        Hold turned to what the project's new standing leaves of it
        (`turn_rest`): a Finish and an Archive end it at `at`. It calls no
        controller in the transaction. The caller holds the project's row;
        the Sessions are locked before any Item, which a turn's end locks
        after its Session.
        The open chat's Session and every open conversation's are locked
        first, whatever their state: a message's send moves one to `running`
        under that lock, which it takes after the project's row shared
        (`ChatService.send`, `ConversationService.send`), so the send either
        commits before the stop reads the states or waits for the
        transition's commit."""
        records = self._records(db)
        chat_id = db.scalar(
            select(Chat.id).where(
                Chat.project_id == project.id, Chat.closed_at.is_(None)
            )
        )
        if chat_id is not None:
            records.lock_session(chat_id)
        for conversation_id in db.scalars(
            select(Conversation.id)
            .where(
                Conversation.project_id == project.id,
                Conversation.closed_at.is_(None),
            )
            .order_by(Conversation.id)
        ).all():
            records.lock_session(conversation_id)
        for session in db.scalars(
            select(AgentSession)
            .where(
                AgentSession.project_id == project.id,
                or_(
                    AgentSession.state_code.in_(STOPPABLE),
                    AgentSession.nudge_owed_at.is_not(None),
                ),
            )
            .order_by(AgentSession.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        ):
            if session.state_code in STOPPABLE:
                self._stop(db, session, person, at)
            else:
                turn_rest(db, session, self._halts, self._uses().of(session), at)

    def _stop(
        self, db: Session, session: AgentSession, person: User, at: datetime
    ) -> None:
        """Under the Session's lock: `stopped` by `person` at `at`, with no
        current line (F67.1, F69.2). A turn in flight stays so, for its relay to
        record to the end the controller's interrupt gives it once this
        commits; a start held or under way has its Turn ended unsent, a
        `stopped-unsent` record its last, and its loop sends nothing more, and
        one held before its first Turn, a job before its brief, has none. Its
        environment is handed to the shutdown timer (`_hand_to_timer`); a
        start held before it had one arms none. A held start's Hold ends. A
        work item's slot opens once this commits."""
        before = session.state_code
        session.state_code = SessionState.STOPPED
        session.stopped_at = at
        session.stopped_by_user_id = person.id
        session.current_line = None
        if before == SessionState.HELD:
            turn_hold(db, session, None, at)
        if before == SessionState.RUNNING:
            self._relays.request_interrupt(session.id)
        elif session.turns:
            turn = _latest_turn(db, session.id)
            turn.ended_at = at
            session.turn_ended_at = at
            self._records(db).append(
                session.id,
                RecordKind.SERVER,
                payload={"type": STOPPED_UNSENT},
                turn_id=turn.id,
            )
        self._hand_to_timer(db, session)
        self._moved(db, session, state=True)
        self._slots.left(session, before, self._uses().of(session).gate(db, session))
        logger.info("Session %s stopped by %s, %s", session.id, person.handle, before)

    def _stop_at_rest(
        self, db: Session, session: AgentSession, person: User, at: datetime
    ) -> None:
        """Under the Session's lock: one at rest, idle or stopped, `stopped` by
        `person` at `at`, its turn as it ended, owed its nudge no more, the
        Hold of its rest ended. It held no slot, and its environment went to
        the shutdown timer at its turn's end or its stop."""
        session.state_code = SessionState.STOPPED
        session.stopped_at = at
        session.stopped_by_user_id = person.id
        session.nudge_owed_at = None
        turn_hold(db, session, None, at)
        self._moved(db, session, state=True)

    def _stop_halted(self, db: Session, session_id: uuid.UUID) -> None:
        """Under its project's row, taken shared before its own: the stop and
        the nudge owed write the Session's row twice, the second write's
        foreign key's check taking the project's row, which a worker's turn
        end, a take-over, or Pilot's stop or Finish holds for update while it
        waits on the Session."""
        records = self._records(db)
        records.lock_ahead(session_id)
        session = records.lock_session(session_id)
        if session.state_code != SessionState.RUNNING or not self._halts.stopping(db):
            return
        now = datetime.now(UTC)
        self._stop(db, session, _pilot(db), now)
        session.nudge_owed_at = now
        turn_rest(db, session, self._halts, self._uses().of(session), now)
        logger.info("Session %s stopped at the usage limit, its nudge owed", session_id)

    def pass_stopped(self, db: Session, session: AgentSession) -> None:
        """The job `session` was stopped under its turn by a stop made
        elsewhere, which nothing of the server's retries, in the caller's
        transaction, which holds its project's row shared or not at all: a
        pass, the job after a worker's turn, has the debrief's notice of the
        run whose turn it took placed once that commits, on a loop of its
        own (`_pass_stopped`). A job of any other trigger has none."""
        trigger = db.scalar(select(Work.trigger_code).where(Work.id == session.id))
        if trigger is WorkTrigger.WORKER_TURN_ENDED:
            after_commit(_PassStopped(self, session.id))

    def _pass_stopped(self, session_id: uuid.UUID, handle: LoopHandle) -> None:
        """The debrief's notice of the run the stopped pass `session_id`
        followed, placed without Pilot's lines unless the pass wrote them
        before its stop (DB 609), under its project's row, held as an Item's
        birth holds it. None in a project finished or archived, and none for
        a run a notice carries already (`debrief_notice_after_pass`)."""
        with scoped_session(self._container) as db:
            work = db.get_one(Work, session_id)
            project = standing(db, work.project_id, births=True)
            self._container.record_service().debrief_notice_after_pass(project, work)

    def withdraw(self, db: Session, session: AgentSession, at: datetime) -> None:
        """A job held before its brief, its Session locked by the caller,
        withdrawn at `at` by its trigger item's Undo or its wait's close:
        `stopped` by no one, with no Turn, as a Stop leaves a job held before
        its brief, so the gate never starts it, its Hold ended. It held no
        slot and no environment; the project's next job goes on once what
        held this one moves."""
        session.state_code = SessionState.STOPPED
        session.stopped_at = at
        session.current_line = None
        turn_hold(db, session, None, at)
        self._moved(db, session, state=True)
        logger.info("Session %s withdrawn before its brief", session.id)


def _pilot(db: Session) -> User:
    """Pilot, the record's agent: who the server's own stops are by."""
    return db.scalars(select(User).where(User.kind_code == UserKind.AGENT)).one()


def _work_named(db: Session, session_id: uuid.UUID) -> str:
    """A work item as a refusal names it: its Item's title, as Finish's
    names the project, else its id."""
    item = db.get(Item, session_id)
    if item is not None and item.title:
        return item.title
    return f"work item {session_id}"
