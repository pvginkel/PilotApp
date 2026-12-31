"""What Agents does with its events beside saving them: it gives them out, to the apps
that follow it, and cleans the old ones up."""

from collections.abc import Callable
from datetime import timedelta

from pilot_core_client.apps import AppSchema
from pilot_platform.events.clean_up import CleanUp, Told
from pilot_platform.events.stream import EventStream
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from app.agents.models import EVENTS
from app.services.supervisor import LoopHandle, Supervisor
from app.utils.lifecycle_coordinator import (
    LifecycleCoordinatorProtocol,
    LifecycleEvent,
)

EVENT_CLEAN_UP = "agents-event-clean-up"
"""The job."""


class AgentsEventStream:
    """The one stream of Agents' events, which ends as soon as the app begins to
    stop."""

    def __init__(
        self, engine: Engine, lifecycle_coordinator: LifecycleCoordinatorProtocol
    ) -> None:
        # Agents has no table that an event tells of, so nothing stands yet.
        self.stream = EventStream(engine, EVENTS, everything=lambda session: [])
        lifecycle_coordinator.register_lifecycle_notification(self._on_lifecycle_event)

    def _on_lifecycle_event(self, event: LifecycleEvent) -> None:
        if event == LifecycleEvent.PREPARE_SHUTDOWN:
            self.stream.end()


class AgentsEventCleanUp:
    """Deletes Agents' old events, by what each app last told of itself. When one may
    go is pilot-platform's rule (`pilot_platform.events.clean_up`)."""

    def __init__(
        self,
        engine: Engine,
        supervisor: Supervisor,
        how_the_apps_are: Callable[[], list[AppSchema]] | None,
    ) -> None:
        """Register the job, whose reconcile starts its loop.

        Args:
            engine: The app's
            supervisor: Runs the loop from STARTUP
            how_the_apps_are: Asks Core how each app is, and raises where Core doesn't
                answer. None where there is no Core: nobody can say it then, and no
                event ever goes
        """
        if how_the_apps_are is None:
            return
        self._supervisor = supervisor
        self._how_the_apps_are = how_the_apps_are
        self._clean_up = CleanUp(engine, EVENTS, self._told)
        supervisor.register_job(
            EVENT_CLEAN_UP, needs_controller=False, reconcile=self._start
        )

    def _start(self, db: Session) -> None:
        self._supervisor.start_loop(EVENT_CLEAN_UP, self._run)

    def _run(self, handle: LoopHandle) -> None:
        with handle.holding(self._clean_up) as clean_up:
            clean_up.run()

    def _told(self) -> list[Told | None]:
        return [
            None
            if app.told is None
            else Told(app.told.at, timedelta(seconds=app.told.without_trouble_seconds))
            for app in self._how_the_apps_are()
        ]
