"""What the open pages are told of the environments: each change of the fleet, as
`fleet_changed`, and the end of a start for a person, as `environment_start_ended`
(F176.3, F177.12, F183.1; F88 as changed). Agents says when, by the two functions that
it is given here."""

from typing import TYPE_CHECKING, Any

from app.agents.calls import FleetEnvironment, PersonStarted
from app.schemas.environments import (
    EnvironmentSchema,
    FleetChangedSchema,
    PersonStartSchema,
)

if TYPE_CHECKING:
    from app.services.container import ServiceContainer

FLEET_CHANGED = "fleet_changed"
"""The SSE event the fleet's changes travel as, `FleetChangedSchema`'s shape."""

START_ENDED = "environment_start_ended"
"""The SSE event a start's end travels as, `PersonStartSchema`'s shape, `running` or
`failed`."""

CHANNEL = "projects/environments"
"""The channel of Core's that both go on."""


class EnvironmentPages:
    """Tells the pages of the environments. Its calls may come from any thread."""

    def __init__(self, container: "ServiceContainer") -> None:
        """Keep the container.

        Args:
            container: Gives each tell its database session
        """
        self._container = container
        self._told_of_the_fleet = False

    def fleet_changed(self, came: list[FleetEnvironment], left: list[str]) -> None:
        """The fleet has changed: `came` are the environments that came or changed,
        whole, and `left` the ids of those that left it. The first call is of its first
        read."""
        self._told_of_the_fleet = True
        self._tell_fleet(
            [EnvironmentSchema.model_validate(environment) for environment in came],
            left,
        )

    def read_again(self) -> None:
        """Have the pages read what they show of an environment beside the fleet once
        more, a chat's among them, which they do at each change of the fleet: this
        change moves nothing of the fleet itself. Before the first read there is no
        fleet to a page yet, and that read is such a change."""
        if self._told_of_the_fleet:
            self._tell_fleet([], [])

    def start_ended(self, start: PersonStarted) -> None:
        """A start of an environment for a person has ended."""
        payload = PersonStartSchema.model_validate(start).model_dump(mode="json")
        self._tell(payload, START_ENDED)

    def _tell_fleet(self, came: list[EnvironmentSchema], left: list[str]) -> None:
        payload = FleetChangedSchema(environments=came, left=left).model_dump(
            mode="json"
        )
        self._tell(payload, FLEET_CHANGED)

    def _tell(self, payload: dict[str, Any], event: str) -> None:
        self._container.core_channels().send(CHANNEL, event, payload)
