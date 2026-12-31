"""What the environment picker and the Environments popup ask of an environment, each
passed to Agents and answered in KubeCoder's words: a start for a person (F183.1), an
environment's folders (F176.6), the popup's acts (F177.6, F177.7, F177.10 to F177.12;
F143.1 as changed) and Create's repositories.

A refusal is answered with the controller's title and detail, the toast's cause, and a
call that got no answer fails "the controller does not answer".

What an answer of Agents' says of the environment is in Pilot's copy of it at once. A
person's start is a touch of Pilot's, so it makes the copy; an act on an environment is
none, and brings a copy up to date where there is one (`EnvironmentCopies`)."""

from collections.abc import Callable

from sqlalchemy.orm import Session

from app.agents.calls import UNANSWERED, Agents, EnvironmentAnswer
from app.core_exceptions import ExternalServiceException
from app.schemas.environments import (
    EnvironmentActSchema,
    EnvironmentCreatedSchema,
    LaunchFoldersSchema,
    PersonStartSchema,
    RepositoriesSchema,
)
from app.services.controller_problems import ControllerProblem, ControllerUnreachable
from app.services.environment_copies import EnvironmentCopies


class EnvironmentPopup:
    """Asks Agents for the person at the screen. The caller of each method has no
    transaction open."""

    def __init__(
        self, db: Session, agents: Agents, environment_copies: EnvironmentCopies
    ) -> None:
        """
        Args:
            db: The request's session, whose transaction begins behind the call
            agents: Does what is asked
            environment_copies: Keeps the copy of the environment
        """
        self.db = db
        self._agents = agents
        self._copies = environment_copies

    def start(self, env_id: str) -> PersonStartSchema:
        """Pilot's start of the environment for a person, or the one under way
        joined, as it stands once KubeCoder has accepted it."""
        try:
            answer = self._agents.start_for_person(env_id)
        except ControllerUnreachable:
            return PersonStartSchema(
                env_id=env_id,
                state="failed",
                reason=UNANSWERED,
                status=None,
                title=None,
                detail=None,
            )
        if answer.environment is not None:
            self._copies.take(self.db, answer.environment)
        return PersonStartSchema.model_validate(answer.start)

    def folders(self, env_id: str) -> LaunchFoldersSchema:
        """The folders a session of the environment may launch in, or why the read
        failed."""
        try:
            folders = self._agents.folders(env_id)
        except ExternalServiceException as error:
            reason, detail = failure_words(error)
            return LaunchFoldersSchema(folders=None, reason=reason, detail=detail)
        return LaunchFoldersSchema(folders=folders, reason=None, detail=None)

    def stop(self, env_id: str) -> EnvironmentActSchema:
        return self._act(lambda: self._agents.stop_environment(env_id))

    def kill(self, env_id: str) -> EnvironmentActSchema:
        return self._act(lambda: self._agents.kill_environment(env_id))

    def restart(self, env_id: str) -> EnvironmentActSchema:
        return self._act(lambda: self._agents.restart_environment(env_id))

    def reset(self, env_id: str) -> EnvironmentActSchema:
        return self._act(lambda: self._agents.reset_environment(env_id))

    def delete(self, env_id: str) -> EnvironmentActSchema:
        return self._act(lambda: self._agents.delete_environment(env_id))

    def rename(self, env_id: str, name: str) -> EnvironmentActSchema:
        """Rename the environment to `name` as typed; a blank one clears its
        name."""
        return self._act(lambda: self._agents.rename_environment(env_id, name))

    def create(self, repo: str) -> EnvironmentCreatedSchema:
        """Create an environment of `repo`, `owner/Name`, that no client manages,
        without a name."""
        try:
            created = self._agents.create_environment(repo).environment
        except ExternalServiceException as error:
            reason, detail = failure_words(error)
            return EnvironmentCreatedSchema(env_id=None, reason=reason, detail=detail)
        return EnvironmentCreatedSchema(env_id=created.id, reason=None, detail=None)

    def repositories(self, query: str) -> RepositoriesSchema:
        """KubeCoder's recent repositories for an empty `query`, else its
        search's for it; or the read's failure."""
        try:
            if query:
                found = self._agents.search_repositories(query)
            else:
                found = self._agents.recent_repositories()
        except ExternalServiceException as error:
            reason, detail = failure_words(error)
            return RepositoriesSchema(repositories=None, reason=reason, detail=detail)
        return RepositoriesSchema(repositories=found, reason=None, detail=None)

    def _act(self, act: Callable[[], EnvironmentAnswer | None]) -> EnvironmentActSchema:
        try:
            answer = act()
        except ExternalServiceException as error:
            reason, detail = failure_words(error)
            return EnvironmentActSchema(done=False, reason=reason, detail=detail)
        if answer is not None:
            self._copies.heard(self.db, answer)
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
