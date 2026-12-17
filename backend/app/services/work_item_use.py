"""The use of a work item's run, Sessions of Session Kind `work` (design 7
decision 4; design 2 §13.4, §13.5; F135, F143.4; DB 183, 243, 282, 344).

Its start is held for a usage halt, the week's or the five-hour's; for its
project's pause; for the controller; while no slot is free, the slot's count
its project's (`WorkSlots.filled`); and while another Session runs or starts
on the conversation it resumes (`start_gate.carried`), never for the store's
update, since it runs elsewhere and touches the store nowhere, nor for the
queue. It starts in the environment its placing named, or in one the pool
takes or creates from its Work's repository, named after its project. Its
create is its columns alone, with Pilot's work surface (F84). A move of it
hands its project's Blocks to a person. A send, a resume and a stop take its
project's row before its Session's, shared, and its turn's end exclusively.
A move of it tells the browsers its work status (`work_moved`), and one of
its run's row its project's timeline's hash.

Its turn that ends neither interrupted nor in error makes it done (decision
44), unless a usage halt whose setting is the cooperative stop holds then,
or its project's pause: the halt file's holders (`HaltFileService`). Such a
run stays open, `idle`, its nudge owed, a clarification run's reply
recorded; the nudge carries it on once nothing holds it
(`SessionStartService.send_nudges`), and it is done at its first normal turn
end with neither holding (F135.3, F135.6, F141.3; DB 232). Its done run has
its documents read, the job after its turn following them
(`TurnEndReadService`). A turn ended in error fails it (F125), its nudge owed
from its end where its stream shows the quota wall; and the turn its
environment's restart left it, ended with no text and no tool call in its
records, fails it too, its documents unread until its Resume's run ends. A
run closed for good under its stopped turn has its documents read once that
turn ends (DB 349). Resumed after its controller session was created anew,
it is carried on by the restart's line and its brief again.
"""

import logging
from typing import TYPE_CHECKING

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Project, Work
from app.models import Session as AgentSession
from app.schemas.timeline_work import HeldReason
from app.services.handing import Sides
from app.services.holds import turn_rest
from app.services.project_turn_ends import came_back_empty, ended_at_wall, let_go
from app.services.project_uses import (
    lock_project,
    project_id_of,
    project_paused,
    project_sides,
    timeline_row_moved,
)
from app.services.session_use import Pooled, Scope, SessionUse, TurnEnd, kind_surface
from app.services.start_gate import WORK_KIND, WorkSlots
from app.services.work_status import work_moved

if TYPE_CHECKING:
    from app.services.container import ServiceContainer

logger = logging.getLogger(__name__)

GATE = frozenset(
    {
        HeldReason.WEEK_HALT,
        HeldReason.FIVE_HOUR_HALT,
        HeldReason.PAUSED,
        HeldReason.CONTROLLER_UNREACHABLE,
        HeldReason.SLOT,
        HeldReason.CONVERSATION,
    }
)
"""The gate's reasons that can hold a work item's start."""


class WorkItemUse(SessionUse):
    """A work item's run."""

    kind = WORK_KIND

    def __init__(self, container: "ServiceContainer") -> None:
        """The use of work items' runs, telling the browsers through
        `container`'s bus and views."""
        self._container = container

    def gate(self, db: Session, session: AgentSession) -> frozenset[HeldReason]:
        """`GATE`."""
        return GATE

    def paused(self, db: Session, session: AgentSession) -> bool:
        """Its project's pause (`project_paused`)."""
        return project_paused(db, session)

    def filled(
        self, db: Session, session: AgentSession, slots: WorkSlots
    ) -> int | None:
        """The running work items that leave its project no slot."""
        project_id = project_id_of(session)
        return slots.filled(db, [project_id]).get(project_id)

    def pool(self, db: Session, session: AgentSession) -> Pooled | None:
        """Its Work's repository, its environment named after its project's
        slug; None for one placed by name, whose Work keeps no repository
        (DB 344), and for a `work` Session with no Work, the testing routes'
        project session."""
        repo = db.scalar(select(Work.repo).where(Work.id == session.id))
        if repo is None:
            return None
        return Pooled(repo, db.get_one(Project, project_id_of(session)).slug)

    def sides(self, db: Session, session: AgentSession) -> Sides:
        """Its project's (`project_sides`)."""
        return project_sides(db, session)

    def scope(self, db: Session, session: AgentSession) -> Scope:
        """No box, and its Session Kind's surface."""
        return Scope(None, kind_surface(db, session))

    def lock(
        self, db: Session, session: AgentSession, *, exclusive: bool = False
    ) -> None:
        """Its project's row (`lock_project`)."""
        lock_project(db, session, exclusive=exclusive)

    def lock_turn_end(self, db: Session, session: AgentSession) -> None:
        """Its project's row, exclusively: its done run places the job after
        its turn."""
        lock_project(db, session, exclusive=True)

    def moved(self, db: Session, session: AgentSession, *, state: bool = False) -> None:
        """Its work status (`work_moved`)."""
        work_moved(self._container.engine_bus(), session, state=state)

    def run_moved(self, db: Session, session: AgentSession) -> None:
        """Its project's timeline's hash (`timeline_row_moved`)."""
        timeline_row_moved(self._container, db, session)

    def let_go(self, db: Session, session: AgentSession) -> tuple[str, ...]:
        """The engine's turn end (`let_go`)."""
        return let_go(self._container, session)

    def ended(self, db: Session, session: AgentSession, end: TurnEnd) -> None:
        """Its run's end, a `work` Session with no Work left as the relay
        wrote it: in error, `failed` (`ended_at_wall`); `failed` too where its
        restart came back empty (`came_back_empty`); ended otherwise than
        interrupted, while the halt file is wanted for it (`_halted`), its
        nudge owed from the turn's end, held from then by what withholds it
        (`turn_rest`), and a clarification run's reply recorded now, as the
        turn's final text (DB 232, 255); else its work item done, the reply
        recorded, and its documents read, or the job after its turn placed
        (`TurnEndReadService.run_ended`)."""
        if end.interrupted or db.get(Work, session.id) is None:
            return
        if end.error:
            ended_at_wall(self._container, db, session, self, end)
            return
        if came_back_empty(db, session, end):
            return
        clarifications = self._container.clarification_service()
        if self._halted(db, session):
            session.nudge_owed_at = end.at
            turn_rest(db, session, self._container.usage_halts(), self, end.at)
            clarifications.replied(session, end.result, end.at)
            logger.info(
                "Session %s ended its turn halted or paused, its nudge owed",
                session.id,
            )
            return
        self._container.record_service().work_done(session.id, end.at)
        clarifications.replied(session, end.result, end.at)
        self._container.turn_end_read_service().run_ended(db, session)

    def stopped_turn_ended(self, db: Session, session: AgentSession) -> None:
        """Its run, closed for good under its stopped turn, has the documents
        it registered read once this commits (`TurnEndReadService.run_closed`;
        DB 349)."""
        self._container.turn_end_read_service().run_closed(db, session)

    def carry_on(self, db: Session, session: AgentSession) -> str | None:
        """The restart's line and its run's brief again
        (`BriefService.restarted`); none for a `work` Session with no Work,
        the testing routes' project session."""
        if db.get(Work, session.id) is None:
            return None
        return self._container.brief_service().restarted(session)

    def _halted(self, db: Session, session: AgentSession) -> bool:
        """Whether the halt file is wanted for its run now: a usage halt
        whose setting is the cooperative stop holds, or its project, whose row
        the turn's end holds, is paused (F135.6, F141.3)."""
        return db.get_one(
            Project, project_id_of(session)
        ).paused or self._container.halt_file_service().halting(db)
