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
"""

from typing import TYPE_CHECKING

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Project, Work
from app.models import Session as AgentSession
from app.schemas.timeline import HeldReason
from app.services.handing import Sides
from app.services.project_uses import (
    lock_project,
    project_paused,
    project_sides,
    timeline_row_moved,
)
from app.services.session_use import Pooled, Scope, SessionUse, kind_surface
from app.services.start_gate import WORK_KIND, WorkSlots
from app.services.work_status import work_moved

if TYPE_CHECKING:
    from app.services.container import ServiceContainer


class WorkItemUse(SessionUse):
    """A work item's run."""

    kind = WORK_KIND
    gate = frozenset(
        {
            HeldReason.WEEK_HALT,
            HeldReason.FIVE_HOUR_HALT,
            HeldReason.PAUSED,
            HeldReason.CONTROLLER_UNREACHABLE,
            HeldReason.SLOT,
            HeldReason.CONVERSATION,
        }
    )
    in_store = False

    def __init__(self, container: "ServiceContainer") -> None:
        """The use of work items' runs, telling the browsers through
        `container`'s bus and views."""
        self._container = container

    def paused(self, db: Session, session: AgentSession) -> bool:
        """Its project's pause (`project_paused`)."""
        return project_paused(db, session)

    def filled(
        self, db: Session, session: AgentSession, slots: WorkSlots
    ) -> int | None:
        """The running work items that leave its project no slot."""
        return slots.filled(db, [session.project_id]).get(session.project_id)

    def pool(self, db: Session, session: AgentSession) -> Pooled | None:
        """Its Work's repository, its environment named after its project's
        slug; None for one placed by name, whose Work keeps no repository
        (DB 344), and for a `work` Session with no Work, the testing routes'
        project session."""
        repo = db.scalar(select(Work.repo).where(Work.id == session.id))
        if repo is None:
            return None
        return Pooled(repo, db.get_one(Project, session.project_id).slug)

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
