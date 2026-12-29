"""The stream of Core's events, for the apps that follow it."""

from pilot_platform.events.stream import EventStream
from sqlalchemy import Engine
from werkzeug import Response

from app.models import EVENTS
from app.utils.lifecycle_coordinator import (
    LifecycleCoordinatorProtocol,
    LifecycleEvent,
)


class EventStreamService:
    """Gives Core's events out, and ends each stream as soon as Core begins to stop."""

    def __init__(
        self, engine: Engine, lifecycle_coordinator: LifecycleCoordinatorProtocol
    ) -> None:
        self._stream = EventStream(engine, EVENTS)
        lifecycle_coordinator.register_lifecycle_notification(self._on_lifecycle_event)

    def answer(self, after: int) -> Response:
        """The stream from behind an event's number on, or the refusal of a number that
        Core never gave out."""
        return self._stream.answer(after)

    def _on_lifecycle_event(self, event: LifecycleEvent) -> None:
        if event == LifecycleEvent.PREPARE_SHUTDOWN:
            self._stream.end()
