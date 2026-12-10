"""The use of a work item's run, Sessions of Session Kind `work` (design 7
decision 4; design 2 §13.4, §13.5; F135, F143.4; DB 183, 243, 282).

Its start is held for a usage halt, the week's or the five-hour's; for its
project's pause; for the controller; while no slot is free; and while
another Session runs or starts on the conversation it resumes
(`start_gate.carried`), never for the store's update, since it runs
elsewhere and touches the store nowhere, nor for the queue. Its create is
its columns alone, with Pilot's work surface (F84).
"""

from sqlalchemy.orm import Session

from app.models import Session as AgentSession
from app.schemas.timeline import HeldReason
from app.services.session_use import Scope, SessionUse, kind_surface
from app.services.start_gate import WORK_KIND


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

    def scope(self, db: Session, session: AgentSession) -> Scope:
        """No box, and its Session Kind's surface."""
        return Scope(None, kind_surface(db, session))
