"""The environment a call to Pilot's projects surface came from (F150.1): its
name, Pilot's own row's, else the controller's report's; and its row, which
a Conversation opened from it names (DB decision 77)."""

from sqlalchemy.orm import Session

from app.agents.calls import EnvironmentAnswer
from app.core_exceptions import ExternalServiceException
from app.models import Environment
from app.services.environment_copies import EnvironmentCopies

CALLER_ENVIRONMENT_HEADER = "X-Pilot-Environment"
"""The header of a request Pilot's MCP process makes for a call to its
projects surface: the id of the environment the call came from, as the
caller's own header gave it; absent where the caller sent none (F150.1)."""

CALLER_SESSION_HEADER = "X-Pilot-Session"
"""The header beside it: the name of the caller's session in that
environment, shown and never checked; absent where the caller sent none
(F150.1, F150.11)."""


class CallerEnvironmentService:
    def __init__(
        self,
        db: Session,
        controller_configured: bool,
        environment_copies: EnvironmentCopies,
    ) -> None:
        """
        Args:
            controller_configured: False asks Agents nothing
            environment_copies: Asks Agents of the caller's environment, and makes
                the copy of it
        """
        self.db = db
        self._controller_configured = controller_configured
        self._copies = environment_copies

    def name(self, env_id: str) -> str:
        """The name of the environment `env_id`, which a call's header gave:
        its Environment row's, else the one the controller reports, else the
        id itself. The id names an environment neither knows, one of another
        fleet's controller among them, one the controller reports without a
        name, and any while no controller is configured or the controller
        does not answer: a call is never refused for where it came from.

        No row is written: the environment of a call that starts a draft is
        in the brief's words alone (DB decision 77). The caller has written
        nothing yet: where Pilot has no row, its transaction ends before
        Agents is asked (`EnvironmentCopies.asked`).
        """
        row = self.db.get(Environment, env_id)
        if row is not None:
            return row.name
        answer = self._answer(env_id)
        return env_id if answer is None else answer.environment.name

    def reported(self, env_id: str) -> EnvironmentAnswer | None:
        """What Agents says of the environment `env_id` a Conversation
        is opened from, for the row Pilot does not have of it yet (`row`):
        None where Pilot has its row, and for an environment the controller
        does not know, one of another fleet's controller among them, and any
        while no controller is configured or the controller does not answer.
        The opening asks before it writes and before it takes a lock, as
        `name` does."""
        if self.db.get(Environment, env_id) is not None:
            return None
        return self._answer(env_id)

    def row(self, env_id: str, answer: EnvironmentAnswer | None) -> Environment:
        """The Environment row of the environment `env_id` a Conversation is
        opened from, written at the first call from it, in the caller's
        transaction (DB Environment; 331): from `answer` (`reported`), its
        name with it, and with none, named by its id, a call never refused
        for where it came from; Agents' events keep it current as they do
        every row. A row that exists is left as it is. Never one of Pilot's
        own: no start takes it, and the server resets, stops and deletes
        nothing of it."""
        if self.db.get(Environment, env_id) is None:
            if answer is None:
                self._copies.name_by_its_id(self.db, env_id)
            else:
                self._copies.take(self.db, answer)
        return self.db.get_one(Environment, env_id)

    def _answer(self, env_id: str) -> EnvironmentAnswer | None:
        """What Agents says of the environment, KubeCoder asked for it; None for
        one it does not know, while it does not answer and while none is
        configured."""
        if not self._controller_configured:
            return None
        try:
            return self._copies.asked(self.db, env_id)
        except ExternalServiceException:
            return None
