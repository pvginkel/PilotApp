"""The session start's Resume and nudges: a stopped or failed Session carried
on, by a person's Resume or by its nudge once nothing holds it
(`SessionStartService`)."""

import logging
import uuid
from datetime import UTC, datetime

from sqlalchemy import Select, or_, select
from sqlalchemy.orm import Session

from app.database import scoped_session
from app.engine.record_work_items import done_refusal
from app.exceptions import InvalidOperationException
from app.models import Item, Project, ProjectTransition, Turn, Work
from app.models import Session as AgentSession
from app.models.reference import (
    ProjectState,
    SessionState,
    TransitionKind,
    TurnCause,
    WorkTrigger,
)
from app.services.halt_file_service import halt_file_in
from app.services.halted_line import ended_on, names_limit
from app.services.handing import hand_over, sides
from app.services.holds import turn_hold
from app.services.project_uses import project_id_of, standing
from app.services.quota_wall import Verdict, quota_back, verdict
from app.services.relay_service import CONTINUE
from app.services.session_record_service import stream_position
from app.services.session_start_held import (
    START_JOB,
    _HeldWritten,
    _latest_turn,
    _placed_by_name,
)
from app.services.session_start_stops import (
    _RESUMABLE,
    PILOTS_OWN,
    StopsLayer,
    _work_named,
)
from app.services.start_gate import JOB_KIND, WORK_KIND, Held, setups
from app.services.store_update_service import unlifted
from app.services.supervisor import LoopHandle
from app.utils.after_commit import after_commit

logger = logging.getLogger(__name__)

NUDGE_KEY = "nudges"
"""The key of the start job's loop that sends the nudges owed."""

_RESUME_REFUSALS = {
    SessionState.HELD: "its start waits at the gate",
    SessionState.STARTING: "it is starting",
    SessionState.RUNNING: "it is running",
    SessionState.IDLE: "its turn has ended",
    SessionState.ENDED: "its session has ended",
}

_NUDGED = "This is a nudge to allow you to complete any outstanding work, if any."

NUDGE = f"The subscription quota ran out. {_NUDGED}"
"""The nudge to a work item whose turn ended on a `halted:` line, but for one
its project's pause stopped, and to one dead at the quota wall (F135.3)."""

NUDGE_AFTER_A_STOP = (
    "Pilot stopped this session at the subscription quota's usage limit, and "
    f"there is quota again. {_NUDGED}"
)
"""The nudge to a work item a usage halt's hard stop stopped (F135.6)."""

NUDGE_AFTER_A_PAUSE = f"The project was paused, and it has been resumed. {_NUDGED}"
"""The nudge to a work item whose turn ended on a `halted:` line for its
project's pause (F141.3)."""


class ResumeLayer(StopsLayer):
    """Resumes a Session, and sends the nudges owed."""

    def send_nudges(self) -> None:
        """A nudge may go now: what held one may have lifted — a usage halt,
        at a reading or an overrule, a project's pause, the halt file in its
        environment — or a turn just ended on a `halted:` line with nothing
        holding (D379). The nudges owed are sent on a loop of their own
        (F135.3, F141.3). A call while that loop runs has it run once more."""
        self._supervisor.start_loop(START_JOB, self.nudge, key=NUDGE_KEY, again=True)

    def nudge(self, handle: LoopHandle) -> None:
        """The nudges' loop's run: first each Session at the quota wall that
        a reading decided missed, settled as the failed end it is
        (`_settle_missed`); then each Session whose nudge is owed and that
        nothing holds now, in the order they were owed, carried on by its
        nudge as a Resume carries one on, through the gate, its nudge then no
        longer owed (DB 232); each in a transaction of its own, read again
        under its locks."""
        with scoped_session(self._container) as db:
            missed = _at_the_wall(db, Verdict.MISSED)
        for session_id in missed:
            if handle.stopping:
                return
            with scoped_session(self._container) as db:
                self._settle_missed(db, session_id)
        with scoped_session(self._container) as db:
            owed = db.scalars(
                self._nudgeable(db).order_by(
                    AgentSession.nudge_owed_at, AgentSession.id
                )
            ).all()
        for session_id in owed:
            if handle.stopping:
                return
            with scoped_session(self._container) as db:
                self._nudge_one(db, session_id)

    def run_nudge_timer(self, db: Session) -> None:
        """The nudges' tick (design 2 §8.2): their loop run while a nudge owed
        is held by nothing, one a reading's or a resume's ask missed, a
        project brought back or a stopped turn's end among them, or while a
        wall a reading decided missed is still owed one."""
        if db.scalar(select(self._nudgeable(db).exists())) or _at_the_wall(
            db, Verdict.MISSED
        ):
            self.send_nudges()

    def resume(self, db: Session, session_id: uuid.UUID) -> AgentSession:
        """A work item's Resume, stopped or failed, in the caller's
        transaction (F67.2): carried on by "continue" (`_carry_on`). The item
        stays one item (F26.7). A nudge owed to it, the hard stop's, is owed
        no more: the Resume stands in for it (DB 232), and the Hold of its
        rest ends. A Block its run holds again is Pilot's, with no
        `handed_at` (`hand_over`). A done work item's is
        refused, one closed for good among them, whose Session stays
        `stopped` (DB 347).

        The project's row is read under a share lock, so a Resume and a
        Finish or an Archive never interleave, and the slot is counted under
        its lock before the environment's row is locked (the lock order).

        Returns:
            The Session, `starting`, or `held` while the gate is closed

        Raises:
            RecordNotFoundException: No Session has the id
            InvalidOperationException: No controller is configured; the
                Session is no work item's, is a job's, Pilot's own (F26.3), is
                neither stopped nor failed, or has its stopped turn still in
                flight; its item is done; or the project is finished or
                archived
        """
        operation = f"resume {_work_named(db, session_id)}"
        if not self._controller_configured:
            raise InvalidOperationException(operation, "no controller is configured")
        records = self._records(db)
        unlocked = records.require_session(session_id)
        if db.get(Work, session_id) is None:
            raise InvalidOperationException(operation, "it is no work item")
        project = standing(db, project_id_of(unlocked), births=False)
        session = records.lock_session(session_id)
        if session.kind_code == JOB_KIND:
            raise InvalidOperationException(operation, PILOTS_OWN)
        done = done_refusal(db.get_one(Item, session_id, populate_existing=True))
        if done is not None:
            raise InvalidOperationException(operation, done)
        if session.state_code not in _RESUMABLE:
            raise InvalidOperationException(
                operation, _RESUME_REFUSALS[session.state_code]
            )
        refusal = _closed(project)
        if refusal is not None:
            raise InvalidOperationException(operation, refusal)
        if _latest_turn(db, session_id).ended_at is None:
            raise InvalidOperationException(
                operation, "its stopped turn is still ending"
            )
        handing = sides(db, project.id)
        held = self._carry_on(db, session, CONTINUE, TurnCause.RESUME)
        hand_over(db, handing, datetime.now(UTC))
        logger.info(
            "Session %s resumed%s",
            session_id,
            "" if held is None else f", held: {held.reason}",
        )
        return session

    def _nudgeable(self, db: Session) -> Select[uuid.UUID]:
        """The Sessions whose nudge is owed and that nothing holds now: their
        work item open, their project neither finished, archived nor paused,
        a setup let through the pause as the gate lets its start (F49), a
        work item's with no usage halt holding, one whose turn ended on a
        `halted:` line with the halt file gone from its environment
        (`halt_file_in`; D379), a job's with no Store Update unlifted
        (F144.2), and one at the quota wall with the wall confirmed by a
        reading and quota again (DB 232, 266, 282; `quota_wall`)."""
        walled = _at_the_wall(db, Verdict.CONFIRMED) if quota_back(db) else []
        query = (
            select(AgentSession.id)
            .join(Project, Project.id == AgentSession.project_id)
            .join(Item, Item.id == AgentSession.id)
            .join(Work, Work.id == AgentSession.id)
            .where(
                AgentSession.nudge_owed_at.is_not(None),
                Item.done_at.is_(None),
                Project.state_code != ProjectState.FINISHED,
                Project.archived.is_(False),
                or_(
                    Project.paused.is_(False),
                    Work.trigger_code == WorkTrigger.SETUP,
                ),
                or_(
                    AgentSession.state_code != SessionState.FAILED,
                    AgentSession.id.in_(walled),
                ),
                or_(
                    AgentSession.state_code != SessionState.IDLE,
                    ~halt_file_in(AgentSession.environment_id),
                ),
            )
        )
        if self._halts.halted(db) is not None:
            query = query.where(AgentSession.kind_code != WORK_KIND)
        if unlifted(db) is not None:
            query = query.where(AgentSession.kind_code == WORK_KIND)
        return query

    def _nudge_one(self, db: Session, session_id: uuid.UUID) -> None:
        """The Session's nudge sent, under its project's row and then its
        own, while it is still owed and nothing holds it; one whose stopped
        turn is still ending waits for the next run."""
        unlocked = db.get_one(AgentSession, session_id)
        project = standing(db, project_id_of(unlocked), births=False)
        session = self._records(db).lock_session(session_id)
        if (
            session.nudge_owed_at is None
            or _closed(project) is not None
            or (project.paused and session.id not in setups(db, [session.id]))
            or db.get_one(Item, session_id, populate_existing=True).done_at is not None
            or (session.kind_code == WORK_KIND and self._halts.halted(db) is not None)
            or (session.kind_code != WORK_KIND and unlifted(db) is not None)
            or (
                session.state_code == SessionState.FAILED
                and not _wall_lifted(db, session.nudge_owed_at)
            )
            or (
                session.state_code == SessionState.IDLE
                and db.scalar(select(halt_file_in(session.environment_id)))
            )
            or _latest_turn(db, session_id).ended_at is None
        ):
            return
        held = self._carry_on(
            db, session, self._nudge_words(db, session), TurnCause.NUDGE
        )
        logger.info(
            "Session %s nudged%s",
            session_id,
            "" if held is None else f", held: {held.reason}",
        )

    def _nudge_words(self, db: Session, session: AgentSession) -> str:
        """The nudge the Session is owed (DB 232; decision 53): worded for the
        stop when a usage halt's hard stop stopped it, and for the quota when
        its turn died at the quota wall. One whose turn ended on a `halted:`
        line is worded for the pause where that is what stopped it: its line
        names no usage limit, and its project was paused as the turn ended,
        or during it while no usage halt held at any moment of it. Else it is
        worded for the quota. What held is read as it stood during the turn,
        from the project's transitions, the usage readings and the overrules
        (`UsageHalts.held_during`)."""
        if session.state_code == SessionState.STOPPED:
            return NUDGE_AFTER_A_STOP
        if session.state_code == SessionState.FAILED or names_limit(
            ended_on(db, session.id)
        ):
            return NUDGE
        turn = _latest_turn(db, session.id)
        # `_nudge_one` nudges no Session whose turn is still in flight.
        assert turn.ended_at is not None
        project_id = project_id_of(session)
        if _paused_during(db, project_id, turn.ended_at, turn.ended_at):
            return NUDGE_AFTER_A_PAUSE
        if _paused_during(
            db, project_id, turn.started_at, turn.ended_at
        ) and not self._halts.held_during(db, turn.started_at, turn.ended_at):
            return NUDGE_AFTER_A_PAUSE
        return NUDGE

    def _carry_on(
        self, db: Session, session: AgentSession, message: str, cause: TurnCause
    ) -> Held | None:
        """Under the project's row and the Session's lock, its last Turn
        ended: a server-own Turn sent for `cause`, `message`, or the ended
        Turn's message
        while the Session has no conversation (R15's rule, so a failed
        start's carries its brief, or while no Turn of the Session has gone
        out, so a continuation's carries its message), and the Session
        through the gate (§13.4): `held` while it is closed, a job's behind
        its project's jobs before it among them, else `starting`, its loop
        sending the Turn once this commits. Its `error`
        is cleared, its nudge is owed no more, the Hold of its rest ends,
        a held start's opening as it does where the gate holds the Turn, and
        a write-back the
        controller refused of a document it carries is owed again
        (`RecordService.retry_write_backs`). With no conversation it is a
        fresh start (`_fresh`). Returns why the gate holds it; None while it
        is open."""
        ended = _latest_turn(db, session.id)
        now = datetime.now(UTC)
        turn = Turn(
            session_id=session.id,
            seq=ended.seq + 1,
            message=(
                ended.message
                if session.conversation_id is None or not _went_out(db, session.id)
                else message
            ),
            started_at=now,
            cause_code=cause,
        )
        db.add(turn)
        db.flush()
        session.turns = turn.seq
        session.turn_started_at = now
        session.turn_ended_at = None
        session.error = None
        session.current_line = None
        session.nudge_owed_at = None
        turn_hold(db, session, None, now)
        self._container.record_service().retry_write_backs(session.id)
        # The queue counts a job behind the others while it is held.
        session.state_code = SessionState.HELD
        held = self._held(db, session)
        if session.conversation_id is None:
            self._fresh(db, session)
        if held is None:
            session.state_code = SessionState.STARTING
            self._begin(db, session)
        else:
            session.state_code = SessionState.HELD
            self._turn_held(db, session, held, now)
            after_commit(_HeldWritten(self))
        self._moved(db, session, state=True)
        return held

    def _fresh(self, db: Session, session: AgentSession) -> None:
        """A Resume with no conversation to continue, a fresh start (review
        B1): in a headless session of its own, never one an earlier start
        left there, in its environment taken back, its reset still to make
        (`_retake`). A work item placed in its environment by name keeps it as
        it is, neither taken back nor let go (DB 344)."""
        session.controller_session = None
        if session.environment_id is not None and not _placed_by_name(
            db, self._uses().of(session), session
        ):
            self._retake(db, session, session.environment_id)
        self._run_moved(db, session)

    def _settle_missed(self, db: Session, session_id: uuid.UUID) -> None:
        """A Session at the quota wall that a reading decided missed,
        under its project's row and then its own, while it still is: the
        failed end it is, its nudge owed no more, its Hold ended, a Block it
        leaves to a person handed (`hand_over`), and a
        pass at its end: the debrief's notice of the run it followed placed
        and its questions put to the writer now, unless its project is
        finished or archived, where nothing starts and no notice is placed
        (the ruling on the wall; DB 254, 609; F5.1, F128.1)."""
        unlocked = db.get_one(AgentSession, session_id)
        # Before the Session's lock (the lock order): the notice's and the
        # clarification run's placements are Items' births.
        project = standing(db, project_id_of(unlocked), births=True)
        session = self._records(db).lock_session(session_id)
        if (
            session.nudge_owed_at is None
            or session.state_code != SessionState.FAILED
            or verdict(db, session.nudge_owed_at) is not Verdict.MISSED
        ):
            return
        at = datetime.now(UTC)
        handing = sides(db, project_id_of(session))
        session.nudge_owed_at = None
        turn_hold(db, session, None, at)
        if session.kind_code == JOB_KIND and _closed(project) is None:
            self._container.clarification_service().pass_ended(session)
        hand_over(db, handing, at)
        self._moved(db, session, state=True)
        logger.info(
            "Session %s: no reading confirmed the quota wall its turn ended at, "
            "and it failed",
            session_id,
        )


def _went_out(db: Session, session_id: uuid.UUID) -> bool:
    """Whether a Turn of the Session has gone out: its controller session ran
    it, the relay recording its stream."""
    return stream_position(db, session_id) is not None


def _paused_during(
    db: Session, project_id: uuid.UUID, start: datetime, end: datetime
) -> bool:
    """Whether the project was paused at any moment from `start` through
    `end`, as its Project Transitions stood then."""
    switches = (
        select(ProjectTransition.kind_code)
        .where(
            ProjectTransition.project_id == project_id,
            ProjectTransition.kind_code.in_(
                (TransitionKind.PAUSED, TransitionKind.RESUMED)
            ),
        )
        .order_by(ProjectTransition.at.desc(), ProjectTransition.id.desc())
    )
    before = db.scalar(switches.where(ProjectTransition.at <= start).limit(1))
    return before is TransitionKind.PAUSED or TransitionKind.PAUSED in db.scalars(
        switches.where(ProjectTransition.at > start, ProjectTransition.at <= end)
    )


def _at_the_wall(db: Session, says: Verdict) -> list[uuid.UUID]:
    """The Sessions at the quota wall, `failed` with their nudge owed, of
    whose wall the readings say `says` (`quota_wall`), in the order they were
    owed it."""
    walled = db.execute(
        select(AgentSession.id, AgentSession.nudge_owed_at)
        .where(
            AgentSession.state_code == SessionState.FAILED,
            AgentSession.nudge_owed_at.is_not(None),
        )
        .order_by(AgentSession.nudge_owed_at, AgentSession.id)
    ).all()
    return [
        session_id
        for session_id, owed_at in walled
        if owed_at is not None and verdict(db, owed_at) is says
    ]


def _wall_lifted(db: Session, at: datetime) -> bool:
    """Whether the quota wall a turn ended at `at` holds its nudge no more:
    a reading confirmed it, and there is quota again."""
    return quota_back(db) and verdict(db, at) is Verdict.CONFIRMED


def _closed(project: Project) -> str | None:
    """Why nothing of the project starts: finished or archived (F5.1,
    F128.1); None while it may."""
    if project.archived:
        return "its project is archived"
    if project.state_code is ProjectState.FINISHED:
        return "its project is finished"
    return None
