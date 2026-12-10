"""The idle stop: the upkeep sweep's rule for any running environment of the
fleet that Pilot does not hold, stopped once nobody has used it for
ENVIRONMENT_IDLE_STOP_AFTER_SECONDS (design 6 decisions 5 and 7; F171.1 to
F171.3; DB 649).

Every few minutes it reads the fleet's list, whose last use is as of the read,
where a stream frame's moves only when use starts or ends. Of each environment
`running` there it stops the one that no other client manages, that KubeCoder
does not exempt, that is neither the store nor the one a `create` replaced
(`EnvironmentStore`), and that Pilot does not hold: no claim of Pilot's on it,
no Session `running`, `starting` or `held` there, read again under its row's
lock where Pilot has a row. Its last use, KubeCoder's, must be the threshold
old or more, never `null`; a live read of its sessions must then find none
working, and a read the controller refuses stops nothing. One managed by Pilot's
own client is in reach once its claim has ended, as when another client
started it again. Each environment is stopped once per round at most, the stop
logged with its last use and counted, and recorded nowhere (649). With no
threshold set the rule is off.
"""

import logging
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

from prometheus_client import Counter
from sqlalchemy import Exists, exists, select
from sqlalchemy.orm import Session

from app.models import Environment
from app.models import Session as AgentSession
from app.models.reference import SessionState
from app.services.controller_client import (
    ControllerClient,
    ControllerProblem,
    ControllerProblemType,
    ReportedEnvironment,
)
from app.services.environment_service import try_lock_environment
from app.services.environment_store import EnvironmentStore
from app.services.environment_upkeep import EnvironmentUpkeep

if TYPE_CHECKING:
    from app.services.container import ServiceContainer

logger = logging.getLogger(__name__)

IDLE_RULE = "idle-stop"

IDLE_ROUND_EVERY = timedelta(minutes=5)
"""How often the rule reads the fleet's list."""

IDLE_STOPS_TOTAL = Counter(
    "pilot_environment_idle_stops_total",
    "Environments the upkeep sweep's idle stop stopped",
)

_HOLDING_STATES = (SessionState.RUNNING, SessionState.STARTING, SessionState.HELD)
"""The states of a Session of Pilot's that holds its environment from the
idle stop (F171.1)."""


class IdleStop:
    """Stops the fleet's idle environments that Pilot does not hold."""

    def __init__(
        self,
        container: "ServiceContainer",
        upkeep: EnvironmentUpkeep,
        environment_store: EnvironmentStore,
        idle_after_seconds: float | None,
    ) -> None:
        """Register the rule on the sweep, every few minutes, unless it is off.

        Args:
            container: Gives the rule the client
            upkeep: The sweep the rule runs in
            environment_store: Names the store, never stopped
            idle_after_seconds: How long an environment stands unused before
                the rule stops it; None for the rule off
        """
        self._container = container
        self._store = environment_store
        if idle_after_seconds is None:
            logger.info(
                "The idle stop is off: ENVIRONMENT_IDLE_STOP_AFTER_SECONDS is unset"
            )
            return
        self._idle_after = timedelta(seconds=idle_after_seconds)
        upkeep.register_rule(IDLE_RULE, self.run, every=IDLE_ROUND_EVERY)

    def run(self, db: Session) -> None:
        """The rule's round: the fleet's list read once, each environment in
        reach stopped once its last use is the threshold old."""
        read_at = datetime.now(UTC)
        listing = self._client().list_environments()
        for environment in listing.items:
            last_use = environment.last_env_activity
            if (
                environment.status != "running"
                or environment.exempt
                or last_use is None
                or read_at - last_use < self._idle_after
                or self._store.is_a_store(db, environment.env_id)
            ):
                continue
            if self._in_reach(db, environment):
                self._stop_if_unworked(environment.env_id, last_use)
            db.commit()

    def _in_reach(self, db: Session, environment: ReportedEnvironment) -> bool:
        """Whether no other client manages it and Pilot does not hold it,
        Pilot's row locked to the end of the transaction where it has one: a
        row another transaction holds is left for a later round."""
        env_id = environment.env_id
        if db.get(Environment, env_id) is None:
            return environment.managed_by is None
        row = try_lock_environment(db, env_id)
        if row is None:
            return False
        if environment.managed_by is not None and row.use_code is None:
            return False
        return row.server_started_at is None and not db.scalar(
            select(_held_by_a_session(env_id))
        )

    def _stop_if_unworked(self, env_id: str, last_use: datetime) -> None:
        client = self._client()
        try:
            sessions = client.list_sessions(env_id)
        except ControllerProblem as problem:
            logger.info(
                "Environment %s idle since %s is left running: its sessions "
                "could not be read: %s",
                env_id,
                last_use.isoformat(),
                problem,
            )
            return
        working = [session.name for session in sessions if session.working]
        if working:
            logger.info(
                "Environment %s idle since %s is left running: %s working",
                env_id,
                last_use.isoformat(),
                ", ".join(working),
            )
            return
        try:
            client.stop_environment(env_id)
        except ControllerProblem as problem:
            if problem.problem_type is not ControllerProblemType.NOT_FOUND:
                raise
            logger.info("Environment %s is gone before its idle stop", env_id)
            return
        IDLE_STOPS_TOTAL.inc()
        logger.info(
            "Stopped idle environment %s, last used %s", env_id, last_use.isoformat()
        )

    def _client(self) -> ControllerClient:
        client: ControllerClient = self._container.controller_client()
        return client


def _held_by_a_session(env_id: str) -> Exists:
    return exists().where(
        AgentSession.environment_id == env_id,
        AgentSession.state_code.in_(_HOLDING_STATES),
    )
