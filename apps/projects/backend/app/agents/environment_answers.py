"""What Agents says of an environment, in its event and in its answers alike."""

from typing import NamedTuple

from pydantic import BaseModel

ENVIRONMENT_CHANGED = "environment_changed"
"""The event of a change of an environment's name, its repository or its state, and of
the first that Agents hears of one. Its data is `ToldEnvironment`'s."""

GONE = "gone"
"""The state of an environment that KubeCoder no longer has."""

LEAVING = ("deleting", GONE)
"""The states of an environment on its way out, or out: never free."""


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


class FleetAnswer(NamedTuple):
    """The fleet as KubeCoder's list gave it."""

    environments: dict[str, ToldEnvironment]
    """Each environment that Agents could read there, by its id."""
    unread: frozenset[str]
    """The ids of the others that the list named."""
    as_of: int
