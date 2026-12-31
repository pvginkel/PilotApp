"""An environment stopped or gone under a Session with no Turn in flight
(design 7 decision 2; DB 675; F183.9).

The relay meets an environment stopped under a turn in flight and tells the
Session's use so as it ends that turn (`RelayService`); this is the other
half, for a Session between its turns, which nothing relays. It goes by the
copy of the environment (`EnvironmentCopies`), as Agents last told of it. Once
one says `stopping`, `stopped`, `deleting` or `gone`, behind the commit that
has it say so, the loop `environment-stopped:<id>` runs, once more for a
change that comes while it runs. At each start of the app the loop
`environment-stopped` runs over every environment whose copy reads so, so that
none is missed where the app ended behind such a commit. Each Session there
that its use has the report reach (`SessionUse.stop_reaches`), with no Turn in
flight, is handed to its use (`SessionUse.environment_stopped`), each in a
transaction of its own, under the rows its use locks before its Session's and
its Session's, where the environment and the Session are read again. A restart
reads `provisioning` or `starting`, never stopped, and reaches nothing.
"""

import logging
import uuid
from datetime import UTC, datetime
from functools import partial
from typing import TYPE_CHECKING

from sqlalchemy import ColumnElement, and_, exists, false, or_, select
from sqlalchemy.orm import Session

from app.agents.calls import GONE
from app.database import scoped_session
from app.models import Environment, Turn
from app.models import Session as AgentSession
from app.schemas.timeline_work import StopCause
from app.services.session_record_service import SessionRecordService
from app.services.session_use import SessionUses
from app.services.supervisor import LoopHandle, Supervisor

if TYPE_CHECKING:
    from app.services.container import ServiceContainer

logger = logging.getLogger(__name__)

STOPS_JOB = "environment-stopped"

CAUSES = {
    "stopping": StopCause.ENVIRONMENT_STOPPED,
    "stopped": StopCause.ENVIRONMENT_STOPPED,
    "deleting": StopCause.ENVIRONMENT_DELETING,
    GONE: StopCause.ENVIRONMENT_GONE,
}
"""The `last_state` of an environment stopped or gone, and its stop's cause."""


class EnvironmentStops:
    """Hands each Session between its turns whose environment stopped or went
    to its use."""

    def __init__(self, container: "ServiceContainer", supervisor: Supervisor) -> None:
        """Register the job, whose reconcile looks at every environment.

        Args:
            container: Gives each run its database session and the lookup
            supervisor: Runs the loops
        """
        self._container = container
        self._supervisor = supervisor
        supervisor.register_job(
            STOPS_JOB, needs_controller=True, reconcile=self._reconcile
        )

    def _reconcile(self, db: Session) -> None:
        self._supervisor.start_loop(STOPS_JOB, partial(self.run, None))

    def stopped(self, env_id: str) -> None:
        """The environment's copy has come to say that it stopped or went, its
        commit done."""
        self._supervisor.start_loop(
            STOPS_JOB, partial(self.run, env_id), key=env_id, again=True
        )

    def run(self, env_id: str | None, handle: LoopHandle) -> None:
        """The loop's run: every Session the stop reaches in the
        environment `env_id`, or in every environment with None, handed to
        its use, in `created_at` order."""
        with scoped_session(self._container) as db:
            found = select(AgentSession.id).where(self._reached())
            if env_id is not None:
                found = found.where(AgentSession.environment_id == env_id)
            reached = db.scalars(
                found.order_by(AgentSession.created_at, AgentSession.id)
            ).all()
        for session_id in reached:
            if handle.stopping:
                return
            with scoped_session(self._container) as db:
                self._reach(db, session_id)

    def _reach(self, db: Session, session_id: uuid.UUID) -> None:
        """The Session handed to its use under its locks, where the report
        still reaches it."""
        uses = self._uses()
        records = SessionRecordService(
            db, self._container.session_stream_service(), uses
        )
        records.lock_ahead(session_id)
        session = records.lock_session(session_id)
        state = db.scalar(
            select(Environment.last_state).where(
                AgentSession.id == session_id, self._reached()
            )
        )
        if state is None:
            return
        cause = CAUSES[state]
        uses.of(session).environment_stopped(
            db, session, cause, datetime.now(UTC), None
        )
        logger.info(
            "Session %s met environment %s %s between its turns",
            session_id,
            session.environment_id,
            state,
        )

    def _reached(self) -> ColumnElement[bool]:
        """Whether a Session is one its use has the report of its environment
        stopped or gone reach, with no Turn in flight, its environment's row
        reading so."""
        reaches = [
            and_(AgentSession.kind_code == use.kind, condition)
            for use in self._uses()
            if (condition := use.stop_reaches()) is not None
        ]
        return and_(
            or_(false(), *reaches),
            Environment.id == AgentSession.environment_id,
            Environment.last_state.in_(CAUSES),
            ~exists().where(
                Turn.session_id == AgentSession.id, Turn.ended_at.is_(None)
            ),
        )

    def _uses(self) -> SessionUses:
        uses: SessionUses = self._container.session_uses()
        return uses
