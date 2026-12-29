"""The telling of how this app is: a job that says to Core once a minute for how long the
app has been without trouble. By what every app told, those that others follow delete their
old events.

Trouble is whatever the health service knows of. While there is any, and from the moment
that the app begins to stop, nothing is told. A Core that doesn't take it is no trouble of
its own: a lost connection is what the following of Core reports already.
"""

import logging

from pilot_core_client.errors import RefusedError, UnavailableError
from sqlalchemy.orm import Session

from app.services.core_service import CoreService
from app.services.health_service import HealthService
from app.services.supervisor import LoopHandle, Supervisor

logger = logging.getLogger(__name__)

CORE_TELLING = "core-telling"
"""The job."""

EVERY_SECONDS = 60.0


class CoreTelling:
    """Tells Core how this app is, where there is a Core."""

    def __init__(
        self,
        supervisor: Supervisor,
        core_service: CoreService,
        health_service: HealthService,
        every: float = EVERY_SECONDS,
    ) -> None:
        """Register the job, whose reconcile starts its loop.

        Args:
            supervisor: Runs the loop from STARTUP
            core_service: Core
            health_service: Knows of the app's trouble
            every: Seconds from one telling to the next
        """
        self._core = core_service
        self._health_service = health_service
        self._every = every
        if not core_service.there_is_one:
            return
        self._supervisor = supervisor
        supervisor.register_job(
            CORE_TELLING, needs_controller=False, reconcile=self._start
        )

    def tell(self) -> None:
        """Tell for how long the app has been without trouble, and nothing while it has
        any."""
        seconds = self._health_service.seconds_without_trouble()
        if seconds is None:
            return
        try:
            self._core.tell(seconds)
        except (RefusedError, UnavailableError) as error:
            logger.warning("Cannot tell Core how this app is: %s", error)

    def _start(self, db: Session) -> None:
        self._supervisor.start_loop(CORE_TELLING, self._tell_on)

    def _tell_on(self, handle: LoopHandle) -> None:
        while not handle.wait(self._every):
            self.tell()
