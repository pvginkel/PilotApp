"""The following of Agents: a job that does what this app does about each of Agents'
events, once and in their order.

Agents' side is a part of this app, so the job reads Agents' stream itself and no
address. It begins with everything as it stands, and goes on from the event up to which
that is current. What goes wrong with it is a problem in the app's health,
`agents_connection` or `agents_event`, and leaves the app ready. How an app follows
another one is pilot-platform's (`pilot_platform.events.following`).
"""

from collections.abc import Callable, Mapping
from functools import partial
from typing import TYPE_CHECKING

from pilot_platform.events.following import (
    FIRST_PAUSE_SECONDS,
    LONGEST_PAUSE_SECONDS,
    Follower,
    Whole,
)
from pilot_platform.events.saved import Event
from sqlalchemy.orm import Session

from app.agents.calls import Agents
from app.database import scoped_session
from app.models import FOLLOWED_APPS
from app.services.health_service import HealthService
from app.services.supervisor import LoopHandle, Supervisor

if TYPE_CHECKING:
    from app.services.container import ServiceContainer

AGENTS = "agents"
"""Agents among the apps that this one follows, and the job that follows it."""


class AgentsFollowing:
    """Follows Agents, with a controller or without, and with a Core or without."""

    def __init__(
        self,
        container: "ServiceContainer",
        supervisor: Supervisor,
        agents: Agents,
        health_service: HealthService,
        handle: Mapping[str, Callable[[Session, Event], None]],
        first_pause: float = FIRST_PAUSE_SECONDS,
        longest_pause: float = LONGEST_PAUSE_SECONDS,
    ) -> None:
        """Register the job, whose reconcile starts its loop.

        Args:
            container: Gives each transaction its database session
            supervisor: Runs the loop from STARTUP
            agents: Agents, whose stream it reads
            health_service: Is told of what goes wrong, and that it is over
            handle: What the app does about an event, by its kind and in the session's
                transaction. One that says how a thing stands, to start with, goes
                there too, and is marked as such. One of any other kind is passed over
            first_pause: How long after a try that failed the next one is, twice as
                long each time
            longest_pause: How long it is at most
        """
        self._supervisor = supervisor
        self._handle = handle
        self._follower = Follower(
            AGENTS,
            agents.event_stream,
            followed_apps=FOLLOWED_APPS,
            transaction=partial(scoped_session, container),
            take_all=self._take_all,
            handle=handle,
            report_problem=health_service.report_problem,
            end_problem=health_service.end_problem,
            first_pause=first_pause,
            longest_pause=longest_pause,
        )
        supervisor.register_job(AGENTS, needs_controller=False, reconcile=self._start)

    def _start(self, db: Session) -> None:
        self._supervisor.start_loop(AGENTS, self._follow)

    def _follow(self, handle: LoopHandle) -> None:
        with handle.holding(self._follower) as follower:
            follower.run()

    def _take_all(self, db: Session, whole: Whole[list[Event]]) -> None:
        for event in whole.content:
            handle = self._handle.get(event.kind)
            if handle is not None:
                handle(db, event)
