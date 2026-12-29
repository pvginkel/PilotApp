"""Core tells how it is itself: once a minute for how long it has been without trouble, as
every app does, but with no call."""

import logging
import threading
from typing import TYPE_CHECKING

from app.app_config import CORE
from app.database import scoped_session
from app.services.health_service import HealthService
from app.utils.lifecycle_coordinator import LifecycleCoordinatorProtocol, LifecycleEvent

if TYPE_CHECKING:
    from app.services.container import ServiceContainer

logger = logging.getLogger(__name__)

EVERY_SECONDS = 60.0


class CoreTelling:
    """Tells on a thread of its own, from `start()` until Core begins to stop."""

    def __init__(
        self,
        container: "ServiceContainer",
        health_service: HealthService,
        lifecycle_coordinator: LifecycleCoordinatorProtocol,
        every: float = EVERY_SECONDS,
    ) -> None:
        self._container = container
        self._health_service = health_service
        self._every = every
        self._stopped = threading.Event()
        self._thread = threading.Thread(
            target=self._run, name="core-telling", daemon=True
        )
        lifecycle_coordinator.register_lifecycle_notification(self._on_lifecycle_event)

    def start(self) -> None:
        self._thread.start()

    def tell(self) -> None:
        """Keep for how long Core has been without trouble, and nothing while it has any."""
        seconds = self._health_service.seconds_without_trouble()
        if seconds is None:
            return
        with scoped_session(self._container):
            self._container.apps_service().keep(CORE, int(seconds))

    def _run(self) -> None:
        while not self._stopped.wait(self._every):
            try:
                self.tell()
            except Exception:
                logger.exception("Cannot keep how Core is, and tries again later")

    def _on_lifecycle_event(self, event: LifecycleEvent) -> None:
        match event:
            case LifecycleEvent.PREPARE_SHUTDOWN:
                self._stopped.set()
            case LifecycleEvent.SHUTDOWN if self._thread.is_alive():
                self._thread.join(timeout=5)
