"""The use of Pilot's own background jobs, Sessions of Session Kind `job`
(design 7 decision 4; F59; DB 229, 282).

Its start is held for its project's pause, but the setup's, a Retry's
included, which runs under the pause Create project writes (D083); for the
store's update; for the controller; and while another job of its project is
before it (`start_gate.queued`), never for a usage halt (F135) or the slot.
Its create is boxed to its project's folder, with Pilot's store surface,
which a finished project's goes without (F5.5); a job of a trigger of
`FIVE_MINUTE_JOBS` runs on the 5-minute prompt cache (P-191).
"""

from sqlalchemy.orm import Session

from app.models import Session as AgentSession
from app.models import Work
from app.models.reference import WorkTrigger
from app.schemas.timeline import HeldReason
from app.services.project_uses import project_scope
from app.services.session_use import Scope, SessionUse
from app.services.start_gate import JOB_KIND, setups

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

    def setup(self, db: Session, session: AgentSession) -> bool:
        """Whether the job is a setup, a Retry's included (`setups`)."""
        return session.id in setups(db, [session.id])

    def scope(self, db: Session, session: AgentSession) -> Scope:
        """Its project's box (`project_scope`), on the 5-minute prompt cache
        for a trigger of `FIVE_MINUTE_JOBS`."""
        if db.get_one(Work, session.id).trigger_code in FIVE_MINUTE_JOBS:
            return project_scope(db, session, (f"{PROMPT_CACHE_VARIABLE}=5m",))
        return project_scope(db, session)
