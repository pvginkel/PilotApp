"""The claim's stop: the upkeep sweep's rule for an environment under Pilot's
claim, the pool's and one started by name (F86.9) (design 2 §13.3; design 6
decision 5; F88.1, F171.1, F171.4; DB 233).

At every round it ends the claim on every overdue environment the claim's stop
may stop (`EnvironmentService.claim_stoppable`): not the store, and no Session
`running` or `starting` there; KubeCoder's exemption from the node's cap keeps
none up. One a held start will take (`environment_free.awaited`) is left, still
overdue, for the first round nothing waits for it. One of Pilot's own, whose
every pod is Pilot's (§13.5), is stopped whatever pod runs there; any other is
stopped while its pod is the claim's, and left running when its pod is gone,
another's or unknown. Neither is stopped while someone is in it now — a window,
an SSH session or a Claude turn, read off the environment afresh — but left,
still overdue, for a later round (F171.4). On one not Pilot's own a claim with
no pod yet is kept while any start of Pilot's waits there, whatever holds it,
since nothing tells whose bring-up runs there; otherwise it ends with no stop.
Then the rule arms every environment the claim's stop may stop that has no
`stop_due_at`, which a restart between a Session's end and its arm leaves. Each
environment's action is a transaction of its own, under the row's lock: a row
another transaction holds is skipped.
"""

import logging
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.controller_environments import ControllerEnvironments
from app.agents.controller_shapes import ControllerEnvironment
from app.agents.environment_free import awaited
from app.agents.environment_service import (
    EnvironmentService,
    busy_there,
    end_claim,
    in_use_now,
    pod_started_at,
    starting_there,
    try_lock_environment,
)
from app.agents.environment_upkeep import EnvironmentUpkeep
from app.agents.models import Environment
from app.services.controller_problems import ControllerProblem, ControllerProblemType

if TYPE_CHECKING:
    from app.services.container import ServiceContainer

logger = logging.getLogger(__name__)

CLAIM_RULE = "claim-stop"


class ClaimStop:
    """Stops the environments under Pilot's claim once their shutdown timer's
    deadline has passed."""

    def __init__(
        self,
        container: "ServiceContainer",
        upkeep: EnvironmentUpkeep,
        environment_service: EnvironmentService,
    ) -> None:
        """Register the rule on the sweep, at every round.

        Args:
            container: Gives the rule the client
            upkeep: The sweep the rule runs in
            environment_service: Arms the deadline, and says whether an
                environment is the claim's stop's to stop
        """
        self._container = container
        self._environments = environment_service
        upkeep.register_rule(CLAIM_RULE, self.run)

    def run(self, db: Session) -> None:
        """The rule's round: the overdue stopped or left, then the unarmed
        armed, each environment a transaction of its own."""
        now = datetime.now(UTC)
        overdue = db.scalars(
            select(Environment.id)
            .where(Environment.stop_due_at <= now)
            .order_by(Environment.stop_due_at, Environment.id)
        ).all()
        for env_id in overdue:
            # Read with no lock first: a start's take passes over a locked row,
            # and so over the environment kept up for it.
            due = db.get_one(Environment, env_id, populate_existing=True)
            if not awaited(db, due):
                self._stop_if_overdue(db, env_id, now)
            db.commit()

        unarmed = db.scalars(
            select(Environment.id)
            .where(
                Environment.stop_due_at.is_(None),
                Environment.server_started_at.is_not(None),
                ~busy_there(Environment.id),
            )
            .order_by(Environment.id)
        ).all()
        for env_id in unarmed:
            row = try_lock_environment(db, env_id)
            if row is not None and row.stop_due_at is None:
                self._environments.arm_locked(db, row)
            db.commit()

    def _stop_if_overdue(self, db: Session, env_id: str, now: datetime) -> None:
        row = try_lock_environment(db, env_id)
        if (
            row is None
            or row.stop_due_at is None
            or row.stop_due_at > now
            or not self._environments.claim_stoppable(db, row)
            or awaited(db, row)
        ):
            return
        due = row.stop_due_at
        if row.server_created_at is None and row.started_pod_at is None:
            if db.scalar(select(starting_there(env_id))):
                return
            logger.info(
                "Environment %s has no pod of Pilot's start: its claim, due "
                "%s, ends with no stop",
                env_id,
                due.isoformat(),
            )
            end_claim(row)
            return
        read_at = datetime.now(UTC)
        environment = self._read(env_id)
        if environment is None:
            logger.info(
                "Environment %s is gone: its shutdown, due %s, is cleared",
                env_id,
                due.isoformat(),
            )
        elif (
            row.server_created_at is None
            and pod_started_at(environment) != row.started_pod_at
        ):
            logger.info(
                "Environment %s no longer runs the pod Pilot's start brought up: "
                "its claim, due %s, ends with no stop",
                env_id,
                due.isoformat(),
            )
        elif in_use_now(environment, read_at):
            logger.debug(
                "Environment %s is in use now: its shutdown, due %s, waits",
                env_id,
                due.isoformat(),
            )
            return
        else:
            self._stop(env_id, due)
        end_claim(row)

    def _read(self, env_id: str) -> ControllerEnvironment | None:
        """The environment read afresh with no wait; None when the controller
        no longer has it."""
        try:
            return self._client().get_environment(env_id)
        except ControllerProblem as problem:
            if problem.problem_type is not ControllerProblemType.NOT_FOUND:
                raise
            return None

    def _stop(self, env_id: str, due: datetime) -> None:
        try:
            self._client().stop_environment(env_id)
        except ControllerProblem as problem:
            if problem.problem_type is not ControllerProblemType.NOT_FOUND:
                raise
            logger.info(
                "Environment %s is gone: its shutdown, due %s, is cleared",
                env_id,
                due.isoformat(),
            )
        else:
            logger.info("Stopped environment %s, due %s", env_id, due.isoformat())

    def _client(self) -> ControllerEnvironments:
        client: ControllerEnvironments = self._container.controller_environments()
        return client
