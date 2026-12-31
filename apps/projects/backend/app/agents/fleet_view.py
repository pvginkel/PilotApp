"""The fleet's environments as the browser sees them (F176.3, F177.12; F88 as
changed): the environment picker and the Environments popup read them once,
then follow each change on the SSE stream, every person signed in alike.

The view hears the fleet consumer's lists and frames. It keeps each
environment in a status Pilot knows, in the browser's shape, and tells every
person's connections what changed, one `fleet_changed` for each list or frame
that changed it: a frame that moves only what the browser is not shown, as
KubeCoder's last use or the editor's address, tells nothing. While the stream
is down it keeps the environments as Pilot last read them, and the next
connect's list replaces them, telling what changed meanwhile and what left. An
environment carrying a value Pilot does not know, as an issue's severity, is
left out of it and logged, as the consumer leaves out a status it does not know.
"""

import logging
import threading
from typing import TYPE_CHECKING

from pydantic import ValidationError

from app.agents.controller_shapes import ControllerEnvironment
from app.agents.fleet_consumer import FleetConsumer
from app.schemas.environments import (
    EnvironmentSchema,
    FleetChangedSchema,
    FleetSchema,
)
from app.services.every_person import tell_every_person

if TYPE_CHECKING:
    from app.services.container import ServiceContainer

logger = logging.getLogger(__name__)

EVENT_NAME = "fleet_changed"
"""The SSE event the fleet's changes travel as, `FleetChangedSchema`'s shape."""

CHANNEL = "projects/environments"
"""The channel of Core's that they go on, and the end of a start for a person."""


class FleetView:
    """The fleet as the browser reads it, kept from the fleet consumer's
    lists and frames; a listener of the consumer from its construction on."""

    def __init__(
        self,
        container: "ServiceContainer",
        fleet_consumer: FleetConsumer,
    ) -> None:
        """Hear the fleet consumer.

        Args:
            container: Gives each tell its database session
            fleet_consumer: Tells of each list and each environment's frame
        """
        self._container = container
        self._lock = threading.Lock()
        self._read = False
        self._environments: dict[str, EnvironmentSchema] = {}
        fleet_consumer.subscribe(self)

    def fleet(self) -> FleetSchema:
        """The fleet as Pilot last read it."""
        with self._lock:
            return FleetSchema(
                read=self._read,
                environments=[
                    self._environments[env_id] for env_id in sorted(self._environments)
                ],
            )

    def listed(self, environments: list[ControllerEnvironment]) -> None:
        views = {
            environment.env_id: view
            for environment in environments
            if (view := _view(environment)) is not None
        }
        with self._lock:
            came = [
                views[env_id]
                for env_id in sorted(views)
                if self._environments.get(env_id) != views[env_id]
            ]
            left = sorted(self._environments.keys() - views.keys())
            first = not self._read
            self._read = True
            self._environments = views
        if came or left or first:
            self._send(came, left)

    def changed(self, env_id: str, environment: ControllerEnvironment | None) -> None:
        view = None if environment is None else _view(environment)
        with self._lock:
            if self._environments.get(env_id) == view:
                return
            if view is None:
                del self._environments[env_id]
            else:
                self._environments[env_id] = view
        if view is None:
            self._send([], [env_id])
        else:
            self._send([view], [])

    def read_again(self) -> None:
        """Have the pages read what they show of an environment beside the fleet once
        more, a chat's among them, which they do at each change of the fleet: this
        change moves nothing of the fleet itself. Before the first read there is no
        fleet to a page yet, and that read is such a change."""
        with self._lock:
            if not self._read:
                return
        self._send([], [])

    def _send(self, came: list[EnvironmentSchema], left: list[str]) -> None:
        payload = FleetChangedSchema(environments=came, left=left).model_dump(
            mode="json"
        )
        tell_every_person(
            self._container, payload, EVENT_NAME, "fleet", channel=CHANNEL
        )


def _view(environment: ControllerEnvironment) -> EnvironmentSchema | None:
    """The environment in the browser's shape; None for one carrying a value
    Pilot does not know."""
    try:
        return EnvironmentSchema.model_validate(environment)
    except ValidationError as error:
        logger.warning(
            "Environment %s carries what Pilot does not know, and the browser's "
            "fleet leaves it out: %s",
            environment.env_id,
            error,
        )
        return None
