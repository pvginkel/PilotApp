"""What an app does with an environment that it runs itself, one that it has a lease on by
name and never lets go of: it has it created under that lease, reset, restarted, stopped
for another that takes its place, and closed for starts while it works on it (F170.3,
F172.2).

**None of these asks the leases,** nor whether the environment is closed: whoever closed it
goes on with it by them. What meets a closed one is a start under a lease (`LeaseStarts`),
which is refused in the words that its holder gave. A start for a person is not.

**Each can be asked again after an answer that was lost.** One that was created is the
lease's from the commit of its row on, and the lease has that one. What KubeCoder has
created and was never saved, since the app ended in between, is lost, and its name is
taken. One that is closed or open already stays as it is, and the leases that went to
another environment are there already. A reset and a restart are made once more.
"""

import logging
import uuid
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from sqlalchemy.orm import Session

from app.agents.controller_environments import ControllerEnvironments
from app.agents.controller_shapes import ControllerEnvironment
from app.agents.environment_answers import LEAVING, LeaseUnknown
from app.agents.environment_service import (
    ClaimedStart,
    EnvironmentService,
    lock_environment,
)
from app.agents.lease_rows import give, move_leases
from app.agents.models import Environment, Lease
from app.database import scoped_session
from app.services.controller_problems import ControllerProblem, ControllerProblemType

if TYPE_CHECKING:
    from app.services.container import ServiceContainer

logger = logging.getLogger(__name__)


class LeaseActs:
    """Does what the holder of a lease asks for its environment."""

    def __init__(
        self,
        container: "ServiceContainer",
        environment_service: EnvironmentService,
    ) -> None:
        """
        Args:
            container: Gives each transaction its database session, and the client
            environment_service: Creates an environment and brings it up
        """
        self._container = container
        self._environments = environment_service
        self._use = ClaimedStart(environment_service)

    def create(self, lease_id: uuid.UUID, repo: str, name: str) -> str:
        """The environment of the lease, by its id: the one that it has, unless that is
        being deleted or gone, else one that is created from `repo` and named `name`. It
        is Pilot's own and not the pool's, and its bring-up is not waited for. Where the
        lease went meanwhile, the environment is there and has none.

        Raises:
            LeaseUnknown: Agents has no such lease
            ControllerProblem: The controller refused it, a name that the fleet holds
                among others
            ControllerUnreachable: The controller did not answer
            ExternalServiceException: The controller failed otherwise
        """
        with scoped_session(self._container) as db:
            lease = db.get(Lease, lease_id, populate_existing=True)
            if lease is None:
                raise LeaseUnknown(lease_id)
            if lease.environment_id is not None:
                its_own = db.get_one(
                    Environment, lease.environment_id, populate_existing=True
                )
                if its_own.last_state not in LEAVING:
                    return its_own.id
        created = self._environments.create(repo, name, self._use)
        with scoped_session(self._container) as db:
            self._environments.record_created(db, created, repo, pooled=False)
            give(db, lease_id, lock_environment(db, created.env_id))
        return created.env_id

    def wait_until_up(self, env_id: str) -> None:
        """Wait until the environment's bring-up, one that Pilot asked for, has settled.

        Raises:
            EnvironmentStartFailed: It came to rest otherwise than running
            ControllerUnreachable: The controller did not answer
            ExternalServiceException: The wait ran out, or the controller failed otherwise
        """
        self._environments.settle(env_id, self._use)

    def reset(self, env_id: str) -> None:
        """Reset the environment as it stands, stopped first where it runs, and wait until
        it is up again.

        Raises:
            EnvironmentStartFailed: The controller refused the reset, or the environment
                came to rest otherwise than stopped and then running
            ControllerUnreachable: The controller did not answer
            ExternalServiceException: A wait ran out, or the controller failed otherwise
        """
        self._environments.reset(env_id, self._use)

    def restart(self, env_id: str) -> None:
        """Restart the running environment onto a new pod, and wait until that is up.

        Raises:
            ControllerProblem: The controller refused it, one that does not run among
                others
            ControllerUnreachable: The controller did not answer
            ExternalServiceException: The wait ran out, the new pod came to rest otherwise
                than running, or the controller failed otherwise
        """
        self._environments.restart(env_id)

    def stop(self, env_id: str) -> ControllerEnvironment | None:
        """Stop the environment and end Pilot's claim there, so that nothing of Pilot's
        stops it again; what the controller has of it then, or None where it has none.

        Raises:
            ControllerProblem: The controller refused it
            ControllerUnreachable: The controller did not answer
            ExternalServiceException: The controller failed otherwise
        """
        stopped = None
        try:
            stopped = self._client().stop_environment(env_id)
        except ControllerProblem as problem:
            if problem.problem_type is not ControllerProblemType.NOT_FOUND:
                raise
        self._environments.drop_claim(env_id)
        return stopped

    def close(self, env_id: str, words: str) -> None:
        """Have every start under a lease there refused, in `words`, until it is opened.
        One that Agents has none of is left: no lease is on it."""
        with scoped_session(self._container) as db:
            row = _locked(db, env_id)
            if row is None:
                return
            if row.closed_for_starts_at is None:
                row.closed_for_starts_at = datetime.now(UTC)
                logger.info("Closed environment %s for starts: %s", env_id, words)
            row.closed_for_starts_words = words

    def open(self, env_id: str) -> None:
        """Let starts in again."""
        with scoped_session(self._container) as db:
            row = _locked(db, env_id)
            if row is None or row.closed_for_starts_at is None:
                return
            row.closed_for_starts_at = row.closed_for_starts_words = None
            logger.info("Opened environment %s for starts", env_id)

    def move(self, env_id: str, to_env_id: str) -> None:
        """Have every lease on the environment on another one from here on."""
        with scoped_session(self._container) as db:
            move_leases(db, env_id, to_env_id, self._environments.arm)

    def _client(self) -> ControllerEnvironments:
        client: ControllerEnvironments = self._container.controller_environments()
        return client


def _locked(db: Session, env_id: str) -> Environment | None:
    """The environment's row, locked and read afresh; None where Agents has none."""
    return db.get(Environment, env_id, with_for_update=True, populate_existing=True)
