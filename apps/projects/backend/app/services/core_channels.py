"""The web socket on which this app's events go to Core's channels, and so to every page that
asked for one.

It lives as long as the server does. It opens as the app starts to serve, and ends once
everything else has, so that what the jobs say as they stop goes out too. While it isn't open
the app has the problem `core_channels` in its health, and is ready all the same. How it is held
and opened again is the client package's (`pilot_core_client.channel_sender`).
"""

from typing import Any

from pilot_core_client.channel_sender import FIRST_PAUSE_SECONDS, RETRY_SECONDS

from app.services.core_service import CoreService
from app.services.health_service import HealthService
from app.utils.lifecycle_coordinator import LifecycleCoordinatorProtocol, LifecycleEvent


class CoreChannels:
    """Sends events on Core's channels, where there is a Core."""

    def __init__(
        self,
        core_service: CoreService,
        health_service: HealthService,
        lifecycle_coordinator: LifecycleCoordinatorProtocol,
        retry: float = RETRY_SECONDS,
        first_pause: float = FIRST_PAUSE_SECONDS,
    ) -> None:
        """Have the web socket open at STARTUP, which no command of the CLI's fires.

        Args:
            core_service: Core
            health_service: Is told that the web socket isn't open, and that it is again
            lifecycle_coordinator: Says when the app starts to serve, and when all else of
                it has ended
            retry: Seconds from a try that opened none to the next one
            first_pause: Seconds from the end of one that was open to the next one, twice as
                many each time
        """
        self._core = core_service
        if not core_service.there_is_one:
            return
        self._sender = core_service.channel_sender(
            report_problem=health_service.report_problem,
            end_problem=health_service.end_problem,
            retry=retry,
            first_pause=first_pause,
        )
        lifecycle_coordinator.register_lifecycle_notification(self._on_lifecycle_event)

    def send(self, channel: str, event_name: str, payload: dict[str, Any]) -> bool:
        """Send an event on a channel. It never waits, and drops one that comes while there is
        no web socket: with the next that opens every page reads its data again. The answer is
        False where Core takes no event as large, and True otherwise."""
        return not self._core.there_is_one or self._sender.send(
            channel, event_name, payload
        )

    def _on_lifecycle_event(self, event: LifecycleEvent) -> None:
        match event:
            case LifecycleEvent.STARTUP:
                self._sender.start()
            case LifecycleEvent.AFTER_SHUTDOWN:
                self._sender.stop()
