"""The fleet's environments as a page shows them (F176.3, F177.12; F88 as
changed): the environment picker and the Environments popup read them once,
then follow each change, every person signed in alike.

The view hears the fleet consumer's lists and frames. It keeps each
environment in a status Pilot knows, in the shape for a page (`fleet_shapes`),
and tells whom it was given of what changed, once for each list or frame
that changed it: a frame that moves only what a page is not shown, as
KubeCoder's last use or the editor's address, tells nothing. While the stream
is down it keeps the environments as Pilot last read them, and the next
connect's list replaces them, telling what changed meanwhile and what left. An
environment carrying a value Pilot does not know, as an issue's severity, is
left out of it and logged, as the consumer leaves out a status it does not know.
"""

import logging
import threading
from collections.abc import Callable

from pydantic import ValidationError

from app.agents.controller_shapes import ControllerEnvironment
from app.agents.fleet_consumer import FleetConsumer
from app.agents.fleet_shapes import Fleet, FleetEnvironment

logger = logging.getLogger(__name__)


class FleetView:
    """The fleet as a page shows it, kept from the fleet consumer's
    lists and frames; a listener of the consumer from its construction on."""

    def __init__(
        self,
        fleet_consumer: FleetConsumer,
        tell: Callable[[list[FleetEnvironment], list[str]], None],
    ) -> None:
        """Hear the fleet consumer.

        Args:
            fleet_consumer: Tells of each list and each environment's frame
            tell: Takes the environments that came or changed since it was told
                before, each whole and by its id, and the ids of those that left;
                the first read of the fleet too, whatever it gave
        """
        self._tell = tell
        self._lock = threading.Lock()
        self._read = False
        self._environments: dict[str, FleetEnvironment] = {}
        fleet_consumer.subscribe(self)

    def fleet(self) -> Fleet:
        """The fleet as Pilot last read it."""
        with self._lock:
            return Fleet(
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
            self._tell(came, left)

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
            self._tell([], [env_id])
        else:
            self._tell([view], [])


def _view(environment: ControllerEnvironment) -> FleetEnvironment | None:
    """The environment in the shape for a page; None for one carrying a value
    Pilot does not know."""
    try:
        return FleetEnvironment.model_validate(environment)
    except ValidationError as error:
        logger.warning(
            "Environment %s carries what Pilot does not know, and the browser's "
            "fleet leaves it out: %s",
            environment.env_id,
            error,
        )
        return None
