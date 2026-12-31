"""The Environments popup's acts on an environment and the repositories its
Create offers (F177.6, F177.7, F177.10 to F177.12; F143.1 as changed): Stop,
Kill, Restart, Reset, Delete, Rename and Create, each passed to KubeCoder's
controller at a person's press, on any environment of the fleet, the
operator's and the managed ones alike, and answered as the controller answers
it.

A refusal is answered with the controller's title and detail, the toast's
cause, and Pilot's log writes it as the controller answered it; a call the
controller does not answer fails "the controller does not answer". Restart
waits for nothing, as a Start waits only for KubeCoder to accept it. A Delete
the controller answers with the environment already gone is done (F177.8).
Create makes an environment no client manages. Start and Retry are not here:
they are Pilot's start for a person (`PersonStart`).
"""

import logging
from collections.abc import Callable

from app.agents.controller_environments import ControllerEnvironments
from app.agents.environment_person_start import UNANSWERED
from app.core_exceptions import ExternalServiceException
from app.schemas.environments import (
    EnvironmentActSchema,
    EnvironmentCreatedSchema,
    RepositoriesSchema,
)
from app.services.controller_problems import ControllerProblem, ControllerUnreachable

logger = logging.getLogger(__name__)


class EnvironmentActs:
    """Passes the popup's acts and Create's reads to the controller."""

    def __init__(self, controller_environments: ControllerEnvironments) -> None:
        self._client = controller_environments

    def stop(self, env_id: str) -> EnvironmentActSchema:
        return self._act("stop", env_id, self._client.stop_environment)

    def kill(self, env_id: str) -> EnvironmentActSchema:
        return self._act("kill", env_id, self._client.kill_environment)

    def restart(self, env_id: str) -> EnvironmentActSchema:
        """Restart the running environment onto a new pod, waiting for
        nothing."""
        return self._act("restart", env_id, self._client.schedule_restart)

    def reset(self, env_id: str) -> EnvironmentActSchema:
        return self._act("reset", env_id, self._client.reset_environment)

    def delete(self, env_id: str) -> EnvironmentActSchema:
        """Delete the environment; one already gone is deleted."""
        return self._act("delete", env_id, self._client.delete_environment)

    def rename(self, env_id: str, name: str) -> EnvironmentActSchema:
        """Rename the environment to `name` as typed; a blank one clears its
        name."""
        return self._act(
            "rename",
            env_id,
            lambda env_id: self._client.rename_environment(env_id, name),
        )

    def create(self, repo: str) -> EnvironmentCreatedSchema:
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
            reason, detail = failure_words(error)
            return EnvironmentCreatedSchema(env_id=None, reason=reason, detail=detail)
        logger.info("Created environment %s of %s for a person", created.env_id, repo)
        return EnvironmentCreatedSchema(env_id=created.env_id, reason=None, detail=None)

    def repositories(self, query: str) -> RepositoriesSchema:
        """KubeCoder's recent repositories for an empty `query`, else its
        search's for it; or the read's failure."""
        try:
            if query:
                found = self._client.search_repositories(query)
            else:
                found = self._client.recent_repositories()
        except ExternalServiceException as error:
            reason, detail = failure_words(error)
            return RepositoriesSchema(repositories=None, reason=reason, detail=detail)
        return RepositoriesSchema(repositories=found, reason=None, detail=None)

    def _act(
        self, verb: str, env_id: str, call: Callable[[str], object]
    ) -> EnvironmentActSchema:
        try:
            call(env_id)
        except ExternalServiceException as error:
            logger.info(
                "Could not %s environment %s for a person: %s",
                verb,
                env_id,
                error.cause,
            )
            reason, detail = failure_words(error)
            return EnvironmentActSchema(done=False, reason=reason, detail=detail)
        logger.info(
            "Asked the controller to %s environment %s for a person", verb, env_id
        )
        return EnvironmentActSchema(done=True, reason=None, detail=None)


def failure_words(error: ExternalServiceException) -> tuple[str | None, str | None]:
    """A failed call's reason and detail, the controller's: the title and the
    detail of its answer, "the controller does not answer", or neither where
    it gives none."""
    if isinstance(error, ControllerProblem):
        return error.title, error.detail
    if isinstance(error, ControllerUnreachable):
        return UNANSWERED, None
    return None, None
