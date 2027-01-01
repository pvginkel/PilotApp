"""What Agents says of an environment, in its event and in its answers alike, and how a
start of one, for a person or under a lease, stands or failed."""

import uuid
from typing import Literal, NamedTuple

from pydantic import BaseModel

from app.agents.controller_shapes import EnvironmentStatus
from app.agents.lease_answers import EnvironmentLease
from app.core_exceptions import ExternalServiceException
from app.services.controller_problems import ControllerProblem

ENVIRONMENT_CHANGED = "environment_changed"
"""The event of a change of an environment's name, its repository or its state, and of
the first that Agents hears of one. Its data is `ToldEnvironment`'s."""

GONE = "gone"
"""The state of an environment that KubeCoder no longer has."""

LEAVING = ("deleting", GONE)
"""The states of an environment on its way out, or out: never free."""

UNANSWERED = "the controller does not answer"
DELETED = "It was deleted"
FAILED = "Failed"


class ToldEnvironment(BaseModel):
    """What the apps that follow Agents keep of an environment, whole."""

    id: str
    name: str
    repo: str | None
    state: str | None
    """KubeCoder's word for its status, or `gone`."""


class EnvironmentAnswer(NamedTuple):
    """An environment as it is, by an answer."""

    environment: ToldEnvironment
    as_of: int
    """The number of the newest event when it was read. The environment was read behind
    it, so it has the change of every event up to this number."""
    leases: tuple[EnvironmentLease, ...]
    """What keeps it, the one placed first first. No event tells of these."""


class GivenEnvironment(NamedTuple):
    """The environment of the pool that a lease has, for a start in a tree made afresh."""

    answer: EnvironmentAnswer
    is_fresh: bool
    """Whether its tree was made for this try already, by its create or by a reset, so
    that bringing it up resets nothing."""


class FleetAnswer(NamedTuple):
    """The fleet as KubeCoder's list gave it."""

    environments: dict[str, ToldEnvironment]
    """Each environment that Agents could read there, by its id."""
    unread: frozenset[str]
    """The ids of the others that the list named."""
    as_of: int


class StreamedSession(NamedTuple):
    """A session of KubeCoder's in an environment, as the fleet's stream last said."""

    name: str
    working: bool


class StreamedEnvironment(NamedTuple):
    """What the fleet's stream last said of an environment. Nothing of it while the
    stream is down."""

    status: EnvironmentStatus | None = None
    """None too where the stream has not given the environment, and for a status that
    Pilot does not know."""
    restart_count: int | None = None
    """How often its pod has restarted; None where it has none."""
    sessions: tuple[StreamedSession, ...] | None = None
    """None too where the stream has not given its set."""


PersonStartState = Literal["waiting", "accepted", "running", "failed"]


class PersonStarted(NamedTuple):
    """A start of an environment for a person as it stands, to whoever asked for it and
    at its end."""

    env_id: str
    state: PersonStartState
    """`waiting` while KubeCoder has not accepted it, `accepted` once it has, `running`
    and `failed` at its end."""
    reason: str | None = None
    """Why it failed, in KubeCoder's words; None where it gave none."""
    status: EnvironmentStatus | None = None
    """Where a failed one left the environment, where it came to rest."""
    title: str | None = None
    detail: str | None = None
    """Those of KubeCoder's refusal, where one failed it."""


class PersonStartAnswer(NamedTuple):
    """The answer to who asks for a start for a person."""

    start: PersonStarted
    environment: EnvironmentAnswer | None
    """The environment as it is; None where Agents has none of it, as KubeCoder has
    not."""


class PersonStartFailed(ExternalServiceException):
    """A start for a person failed, its reason the controller's (F183.4)."""

    def __init__(
        self,
        env_id: str,
        reason: str,
        *,
        status: EnvironmentStatus | None = None,
        problem: ControllerProblem | None = None,
    ) -> None:
        """Keep what a screen says of the failure.

        Args:
            env_id: The environment
            reason: The failure's words
            status: The status the environment came to rest in, where it
                did; `stopped` for one stopped meanwhile
            problem: The controller's refusal, where one failed the start;
                its title and detail are a toast's cause (F177.12)
        """
        self.env_id = env_id
        self.reason = reason
        self.status = status
        self.problem = problem
        super().__init__(f"start environment {env_id} for a person", reason)

    @property
    def unanswered(self) -> bool:
        """Whether it failed because the controller did not answer, which a
        start for a person fails on at once and a Session's start is held on
        (F183.2)."""
        return self.reason == UNANSWERED


class EnvironmentStartFailed(ExternalServiceException):
    """The controller refused the start, or the environment settled other than
    `running`: a session start fails on it (F125)."""

    def __init__(self, env_id: str, cause: str, *, words: str = "") -> None:
        """`words` are the controller's alone for it (F183.4): a refusal's
        title, the newest error issue's; empty where it gave none."""
        self.env_id = env_id
        self.words = words
        super().__init__(f"start environment {env_id}", cause)


class EnvironmentClosed(EnvironmentStartFailed):
    """The environment is closed for starts under a lease, in the words of the app that
    closed it."""

    def __init__(self, env_id: str, words: str) -> None:
        super().__init__(env_id, words, words=words)


class LeaseUnknown(ExternalServiceException):
    """Agents has no such lease, or none on that environment: no list has had it yet, or
    a later one left it out."""

    def __init__(self, lease_id: uuid.UUID, *, made: str | None = None) -> None:
        """`made` is the environment that was created for the lease before it was found
        gone, which nobody has; None where none was."""
        self.made = made
        super().__init__("start under a lease", f"Agents has no lease {lease_id}")
