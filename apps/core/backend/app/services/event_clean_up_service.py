"""The clean-up of Core's own events, by what each app last told Core. When an event may go
is pilot-platform's rule (`pilot_platform.events.clean_up`)."""

import threading
from datetime import timedelta
from typing import TYPE_CHECKING

from pilot_platform.events.clean_up import CleanUp, Told
from sqlalchemy import Engine

from app.database import scoped_session
from app.models import EVENTS
from app.utils.lifecycle_coordinator import LifecycleCoordinatorProtocol, LifecycleEvent

if TYPE_CHECKING:
    from app.services.container import ServiceContainer


class EventCleanUpService:
    """Cleans up on a thread of its own, from `start()` until Core begins to stop."""

    def __init__(
        self,
        container: "ServiceContainer",
        engine: Engine,
        lifecycle_coordinator: LifecycleCoordinatorProtocol,
    ) -> None:
        self._container = container
        self._clean_up = CleanUp(engine, EVENTS, self._how_the_apps_are)
        self._thread = threading.Thread(
            target=self._clean_up.run, name="event-clean-up", daemon=True
        )
        lifecycle_coordinator.register_lifecycle_notification(self._on_lifecycle_event)

    def start(self) -> None:
        self._thread.start()

    def _how_the_apps_are(self) -> list[Told | None]:
        with scoped_session(self._container):
            apps = self._container.apps_service().apps()
        return [
            None
            if app.told is None
            else Told(app.told.at, timedelta(seconds=app.told.without_trouble_seconds))
            for app in apps
        ]

    def _on_lifecycle_event(self, event: LifecycleEvent) -> None:
        match event:
            case LifecycleEvent.PREPARE_SHUTDOWN:
                self._clean_up.close()
            case LifecycleEvent.SHUTDOWN if self._thread.is_alive():
                self._thread.join(timeout=5)
