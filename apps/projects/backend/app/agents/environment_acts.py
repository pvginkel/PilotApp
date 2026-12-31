"""The acts of a person on an environment (F177.6, F177.7, F177.10 to F177.12; F143.1
as changed): Stop, Kill, Restart, Reset, Delete, Rename and Create, each passed to
KubeCoder's controller at a person's press, on any environment of the fleet, the
operator's and the managed ones alike.

Each is answered as the controller answers it: its refusal and its silence reach
whoever asked as they are, and Pilot's log writes them as the controller answered.
Restart waits for nothing, as a Start waits only for KubeCoder to accept it. A Delete
the controller answers with the environment already gone is done (F177.8).
Create makes an environment no client manages. Start and Retry are not here:
they are Pilot's start for a person (`PersonStart`).
"""

import logging
from collections.abc import Callable

from app.agents.controller_environments import ControllerEnvironments
from app.agents.controller_shapes import ControllerEnvironment
from app.core_exceptions import ExternalServiceException

logger = logging.getLogger(__name__)


class EnvironmentActs:
    """Passes a person's acts to the controller. Every method raises:

    ControllerProblem: The controller refused it
    ControllerUnreachable: The controller did not answer
    ExternalServiceException: The controller failed otherwise

    and else gives the controller's report of the environment as it took the act.
    """

    def __init__(self, controller_environments: ControllerEnvironments) -> None:
        self._client = controller_environments

    def stop(self, env_id: str) -> ControllerEnvironment:
        return self._act("stop", env_id, self._client.stop_environment)

    def kill(self, env_id: str) -> ControllerEnvironment:
        return self._act("kill", env_id, self._client.kill_environment)

    def restart(self, env_id: str) -> ControllerEnvironment:
        """Restart the running environment onto a new pod, waiting for
        nothing."""
        return self._act("restart", env_id, self._client.schedule_restart)

    def reset(self, env_id: str) -> ControllerEnvironment:
        return self._act("reset", env_id, self._client.reset_environment)

    def delete(self, env_id: str) -> None:
        """Delete the environment; one already gone is deleted. The controller
        gives no report of one that goes."""
        self._act("delete", env_id, self._client.delete_environment)

    def rename(self, env_id: str, name: str) -> ControllerEnvironment:
        """Rename the environment to `name` as typed; a blank one clears its
        name."""
        return self._act(
            "rename",
            env_id,
            lambda env_id: self._client.rename_environment(env_id, name),
        )

    def create(self, repo: str) -> ControllerEnvironment:
        """Create an environment of `repo`, `owner/Name`, that no client
        manages, without a name."""
        try:
            created = self._client.create_environment(repo, managed=False)
        except ExternalServiceException as error:
            logger.info(
                "Could not create an environment of %s for a person: %s",
                repo,
                error.cause,
            )
            raise
        logger.info("Created environment %s of %s for a person", created.env_id, repo)
        return created

    def _act[Answer](
        self, verb: str, env_id: str, call: Callable[[str], Answer]
    ) -> Answer:
        try:
            answer = call(env_id)
        except ExternalServiceException as error:
            logger.info(
                "Could not %s environment %s for a person: %s",
                verb,
                env_id,
                error.cause,
            )
            raise
        logger.info(
            "Asked the controller to %s environment %s for a person", verb, env_id
        )
        return answer
