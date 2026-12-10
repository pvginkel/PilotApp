"""The use of Pilot's own background jobs, Sessions of Session Kind `job`
(design 7 decision 4; F59; DB 229, 254, 282, 609).

Its start is held for its project's pause, but the setup's, a Retry's
included, which runs under the pause Create project writes (D083); for the
store's update; for the controller; and while another job of its project is
before it (`start_gate.queued`), never for a usage halt (F135) or the slot.
It takes the store. It is placed with no Turn: its brief is composed from the
record as it stands when it leaves the queue or the pause (F59), as its first
Turn, its Work's switch the one that brief states (F54.7). Its create is
boxed to its project's folder, with Pilot's store surface, which a finished
project's goes without (F5.5); a job of a trigger of `FIVE_MINUTE_JOBS` runs
on the 5-minute prompt cache (P-191). A move of it hands its project's Blocks
to a person, and its failed start ends its run. A send, a resume and a stop
take its project's row before its Session's, shared, and so does its turn's
end, but a pass's, exclusively. A move of it tells the browsers its work
status (`work_moved`), and one of its run's row its project's timeline's
hash.
"""

import logging
import uuid
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Item, Project, Turn, Work
from app.models import Session as AgentSession
from app.models.reference import TurnCause, WorkTrigger
from app.schemas.timeline import HeldReason
from app.services.handing import Sides, hand_over, sides
from app.services.project_uses import (
    lock_project,
    project_paused,
    project_scope,
    project_sides,
    standing,
    timeline_row_moved,
)
from app.services.session_use import FollowUp, Scope, SessionUse
from app.services.start_gate import JOB_KIND, setups
from app.services.work_status import work_moved

if TYPE_CHECKING:
    from app.services.container import ServiceContainer

logger = logging.getLogger(__name__)

PROMPT_CACHE_VARIABLE = "CLAUDE_CODE_PROMPT_CACHE_TTL"
"""The `env` entry Claude Code takes its main conversation's prompt cache TTL
from, `5m` or `1h`; unset, the hour of a Claude subscription within its usage
limits."""

FIVE_MINUTE_JOBS = frozenset(
    {
        WorkTrigger.SETUP,
        WorkTrigger.WORKER_TURN_ENDED,
        WorkTrigger.ITEM_DONE,
        WorkTrigger.OFFER_TAKEN,
    }
)
"""The triggers of the jobs whose sessions run on the 5-minute prompt cache. A
wait's run, a chat and a work item's run leave Claude Code's own."""


class JobUse(SessionUse):
    """A job of Pilot's own."""

    kind = JOB_KIND
    gate = frozenset(
        {
            HeldReason.PAUSED,
            HeldReason.STORE_UPDATE,
            HeldReason.CONTROLLER_UNREACHABLE,
            HeldReason.QUEUE,
        }
    )
    in_store = True

    def __init__(self, container: "ServiceContainer") -> None:
        """The use of jobs, composing their briefs, ending their runs and
        telling the browsers through `container`'s services, on the caller's
        database session."""
        self._container = container

    def paused(self, db: Session, session: AgentSession) -> bool:
        """Its project's pause (`project_paused`)."""
        return project_paused(db, session)

    def setup(self, db: Session, session: AgentSession) -> bool:
        """Whether the job is a setup, a Retry's included (`setups`)."""
        return session.id in setups(db, [session.id])

    def lock_release(self, db: Session, session: AgentSession) -> None:
        """Its project's row, shared: its brief writes its Session's row a
        second time, whose foreign key's check then takes the project's row,
        which an Item's birth holds exclusively."""
        standing(db, session.project_id, births=False)

    def brief(self, db: Session, session: AgentSession, at: datetime) -> None:
        """A job leaving the queue or the pause with no Turn yet: its brief
        composed from the record as it stands at `at` (F59;
        `BriefService.job`), its trigger's instant its Session's creation, a
        Retry's that of the job its trigger placed first (`_triggered`), sent
        as its first Turn, and its Work's switch the one that brief states,
        which the session keeps (F54.7). The job after an item's close
        consumes the item it is briefed with, which takes Undo from it
        (F14.1): under the Session's lock, which the item's Undo takes before
        it reads the item. A Retry's finds it consumed by the job it retries,
        and consumed is final (DB 56). A wait's run takes its wait's pending
        firings first (`_wait_run`). A job with a Turn is left as it is."""
        if session.turns:
            return
        project = db.get_one(Project, session.project_id)
        work = db.get_one(Work, session.id)
        if work.trigger_code is WorkTrigger.WAIT_FIRED:
            message = self._wait_run(db, project, session, work, at)
            cause = TurnCause.WAIT_RUN
        else:
            work.autopilot = project.autopilot
            message = self._container.brief_service().job(
                project, work, _triggered(db, session), at
            )
            cause = TurnCause.BRIEF
        db.add(
            Turn(
                session_id=session.id,
                seq=1,
                message=message,
                started_at=at,
                cause_code=cause,
            )
        )
        if work.trigger_code is WorkTrigger.ITEM_DONE:
            # The job after an item's close names the item.
            assert work.trigger_item_id is not None
            closed = db.get_one(Item, work.trigger_item_id)
            if closed.consumed_at is None:
                closed.consumed_at = at
                closed.consumed_session_id = session.id
        db.flush()
        session.turns = 1
        session.turn_started_at = at

    def sides(self, db: Session, session: AgentSession) -> Sides:
        """Its project's (`project_sides`)."""
        return project_sides(db, session)

    def start_failed(self, db: Session, session: AgentSession) -> FollowUp:
        """Its run's end (`_run_ended`): its first turn's start failed, or its
        continuation's, its nudge's."""
        return self._run_ended

    def scope(self, db: Session, session: AgentSession) -> Scope:
        """Its project's box (`project_scope`), on the 5-minute prompt cache
        for a trigger of `FIVE_MINUTE_JOBS`."""
        if db.get_one(Work, session.id).trigger_code in FIVE_MINUTE_JOBS:
            return project_scope(db, session, (f"{PROMPT_CACHE_VARIABLE}=5m",))
        return project_scope(db, session)

    def lock(
        self, db: Session, session: AgentSession, *, exclusive: bool = False
    ) -> None:
        """Its project's row (`lock_project`)."""
        lock_project(db, session, exclusive=exclusive)

    def lock_turn_end(self, db: Session, session: AgentSession) -> None:
        """Its project's row, exclusively for a pass, the job after a
        worker's turn, whose end places the run's debrief's notice and its
        clarification run; shared for any other."""
        trigger = db.scalar(select(Work.trigger_code).where(Work.id == session.id))
        lock_project(db, session, exclusive=trigger is WorkTrigger.WORKER_TURN_ENDED)

    def moved(self, db: Session, session: AgentSession, *, state: bool = False) -> None:
        """Its work status (`work_moved`)."""
        work_moved(self._container.engine_bus(), session, state=state)

    def run_moved(self, db: Session, session: AgentSession) -> None:
        """Its project's timeline's hash (`timeline_row_moved`)."""
        timeline_row_moved(self._container, db, session)

    def _wait_run(
        self,
        db: Session,
        project: Project,
        session: AgentSession,
        work: Work,
        at: datetime,
    ) -> str:
        """The first Turn of the wait's run `work`, briefed at `at`, once it
        took its wait's pending firings (`WaitService.take`): within
        `cache_expiration_ttl` of its previous run's turn's end, the
        follow-up alone, on that run's conversation and under the switch
        that run's brief stated, which the conversation keeps (F136.5,
        F54.7); else the full brief, fresh. A resume the controller refuses
        fails the run at its create, as any refused create does (F125)."""
        waits = self._container.wait_service()
        briefs = self._container.brief_service()
        waits.take(project, work)
        resumed = waits.resumed(work, at)
        if resumed is None:
            work.autopilot = project.autopilot
            return briefs.job(project, work, _triggered(db, session), at)
        session.conversation_id = resumed.conversation_id
        work.autopilot = db.get_one(Work, resumed.id).autopilot
        logger.info(
            "Session %s resumes session %s's conversation", session.id, resumed.id
        )
        return briefs.wait_follow_up(work)

    def _run_ended(self, db: Session, session_id: uuid.UUID) -> None:
        """The job's run ended by its failed start: a pass's end, as a failed
        turn's is, the debrief's notice of the run it followed placed (DB 609)
        and its questions put to the writer (DB 254), under its project's row
        and then its own."""
        unlocked = db.get_one(AgentSession, session_id)
        # Before the Session's lock (the lock order): the notice's and the
        # clarification run's placements are Items' births.
        standing(db, unlocked.project_id, births=True)
        session = self._container.session_record_service().lock_session(session_id)
        handing = sides(db, session.project_id)
        self._container.clarification_service().pass_ended(session)
        hand_over(db, handing, datetime.now(UTC))


def _triggered(db: Session, session: AgentSession) -> datetime:
    """The instant of the job's trigger: its Session's creation, or, for a
    Retry's job, that of the first job of the chain its Retries make."""
    first = session
    while (
        earlier := db.scalar(select(Work.id).where(Work.retried_by_id == first.id))
    ) is not None:
        first = db.get_one(AgentSession, earlier)
    return first.created_at
