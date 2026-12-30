"""What holds all work, as Core is told it, which gives it to any page of Pilot: the conditions
as a whole list, in finished words (`condition_words.py`).

The list goes to Core as the app starts to serve, whenever today's page is told of the
conditions, and every few minutes. The app never waits for it: how it is sent, and sent again
once Core is back, is the client package's (`pilot_core_client.list_sender`).
"""

from pilot_core_client.list_sender import EVERY_SECONDS, RETRY_SECONDS
from pilot_core_client.lists import ConditionSchema

from app.services.condition_service import ConditionService
from app.services.condition_words import condition_at_core
from app.services.core_service import CoreService
from app.utils.lifecycle_coordinator import LifecycleCoordinatorProtocol, LifecycleEvent

SOURCE = "projects/holding"
"""What the list is called at Core."""


class CoreConditions:
    """Sends Core the conditions that hold now, where there is a Core."""

    def __init__(
        self,
        core_service: CoreService,
        condition_service: ConditionService,
        lifecycle_coordinator: LifecycleCoordinatorProtocol,
        every: float = EVERY_SECONDS,
        retry: float = RETRY_SECONDS,
    ) -> None:
        """Have the list sent from STARTUP on, which no command of the CLI's fires.

        Args:
            core_service: Core
            condition_service: Says which conditions hold, and tells of each turn
            lifecycle_coordinator: Says when the app starts to serve, and when it ends
            every: Seconds from a list to the next one, where nothing has changed
            retry: Seconds from a list that couldn't be read, or that Core didn't answer
                to, to the next one
        """
        if not core_service.there_is_one:
            return
        self._conditions = condition_service
        self._sender = core_service.conditions_sender(
            SOURCE, self._held, every=every, retry=retry
        )
        condition_service.subscribe(self._sender.changed)
        lifecycle_coordinator.register_lifecycle_notification(self._on_lifecycle_event)

    def _held(self) -> list[ConditionSchema]:
        held = self._conditions.conditions().conditions
        return [condition_at_core(condition) for condition in held]

    def _on_lifecycle_event(self, event: LifecycleEvent) -> None:
        match event:
            case LifecycleEvent.STARTUP:
                self._sender.start()
            case LifecycleEvent.SHUTDOWN:
                self._sender.stop()
