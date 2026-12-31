"""The fleet consumer: the row of each environment of the fleet, made and kept
current from the controller's fleet stream (design 2 §8.2, §13.1), and the
subscription's usage readings (design 4 §6) and each whole list handed on to
whoever takes them in the rest of the app.

On every connect it subscribes to `/stream`, lists the environments, applies the
list, and then the frames. Its listeners hear each list and each environment's
frame once applied, on its loop's thread (`subscribe`).

An environment's status or a session's state or mode Pilot does not know is
logged and never fails the stream: such an environment's row takes the
controller's word for its status, and `environment()` gives none for it.

The stream down is the controller unreachable (design 2 §13.4): its failure to
open or its drop turns the outage on, and its reconnect turns it off.
"""

import logging
import threading
from collections.abc import Callable
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Protocol

from prometheus_client import Gauge
from sqlalchemy.orm import Session

from app.agents.controller_environments import ControllerEnvironments
from app.agents.controller_fleet_stream import (
    FleetFrame,
    GoneFrame,
    SessionsFrame,
    StateFrame,
    UsageFrame,
)
from app.agents.controller_shapes import (
    ControllerEnvironment,
    ControllerUsageReading,
    EnvironmentList,
    ReportedEnvironment,
    ReportedSession,
    SessionView,
)
from app.agents.environment_answers import FleetAnswer
from app.agents.environment_rows import (
    report,
    report_gone,
    report_list,
    told_of,
)
from app.agents.models import EVENTS
from app.core_exceptions import ExternalServiceException
from app.database import scoped_session
from app.services.controller_outage import ControllerOutage
from app.services.supervisor import LoopHandle, Supervisor

if TYPE_CHECKING:
    from app.services.container import ServiceContainer

logger = logging.getLogger(__name__)

FLEET_JOB = "fleet"

FLEET_STREAM_CONNECTED = Gauge(
    "pilot_fleet_stream_connected",
    "1 while the fleet consumer holds the controller's /stream open, 0 otherwise",
)


class FleetListener(Protocol):
    """Hears the fleet as the consumer applies it."""

    def listed(self, environments: list[ControllerEnvironment]) -> None:
        """The fleet as a connect's list gave it: each environment in a status
        Pilot knows."""

    def changed(self, env_id: str, environment: ControllerEnvironment | None) -> None:
        """The environment as a frame gave it; None where it left the fleet or
        is in a status Pilot does not know."""


class FleetConsumer:
    """Keeps the rows of the fleet's environments, and each environment's
    latest state and session set; hands on each usage reading and each list,
    and tells its listeners of each list and each environment's frame."""

    def __init__(
        self,
        container: "ServiceContainer",
        supervisor: Supervisor,
        controller_outage: ControllerOutage,
        take_usage: Callable[[ControllerUsageReading], None],
        take_list: Callable[[FleetAnswer], None],
    ) -> None:
        """Register the `fleet` job, whose reconcile starts its loop.

        Args:
            container: Gives each update its database session, and the client
            supervisor: Runs the loop from STARTUP, and restarts it after a drop
            controller_outage: Holds on while the stream is down
            take_usage: Takes each reading of the subscription's usage
            take_list: Takes the fleet as each list gave it, once its rows have
                it
        """
        self._container = container
        self._supervisor = supervisor
        self._outage = controller_outage
        self._take_usage = take_usage
        self._take_list = take_list
        self._lock = threading.Lock()
        self._environments: dict[str, ControllerEnvironment] = {}
        self._sessions: dict[str, tuple[ReportedSession, ...]] = {}
        self._listeners: tuple[FleetListener, ...] = ()
        supervisor.register_job(
            FLEET_JOB, needs_controller=True, reconcile=self._reconcile
        )

    def subscribe(self, listener: FleetListener) -> None:
        """Tell `listener` of each list and each environment's frame, once
        applied, in the loop's thread."""
        self._listeners = (*self._listeners, listener)

    def sessions(self, env_id: str) -> tuple[ReportedSession, ...] | None:
        """The environment's session set, as the latest `sessions` frame gave it;
        None while the stream is down, and for an environment it has not given."""
        with self._lock:
            return self._sessions.get(env_id)

    def environment(self, env_id: str) -> ControllerEnvironment | None:
        """The environment as the latest list or `state` frame gave it; None
        while the stream is down, for an environment it has not given, and for
        one in a status Pilot does not know."""
        with self._lock:
            return self._environments.get(env_id)

    def _reconcile(self, db: Session) -> None:
        # No rows of its own: each connect's list is its reconcile.
        self._supervisor.start_loop(FLEET_JOB, self._consume)

    def _consume(self, handle: LoopHandle) -> None:
        try:
            self._connect(handle)
        except ExternalServiceException:
            self._outage.fleet_stream_down()
            raise

    def _connect(self, handle: LoopHandle) -> None:
        client: ControllerEnvironments = self._container.controller_environments()
        # The list is applied before the frames that came while it was in
        # flight: a `gone` frame carries no state, and a list applied after it
        # would bring the departed environment back (controller-api.md, the
        # state channel).
        with client.open_fleet_stream() as stream, handle.holding(stream):
            try:
                listing = client.list_environments()
                self._apply_listing(listing)
                FLEET_STREAM_CONNECTED.set(1)
                logger.info(
                    "Fleet stream connected; %d environments listed",
                    len(listing.items),
                )
                self._outage.fleet_stream_up()
                for frame in stream:
                    self._apply(frame)
            finally:
                FLEET_STREAM_CONNECTED.set(0)
                with self._lock:
                    self._environments.clear()
                    self._sessions.clear()

    def _apply_listing(self, listing: EnvironmentList) -> None:
        seen_at = datetime.now(UTC)
        known: list[ControllerEnvironment] = []
        for environment in sorted(listing.items, key=lambda each: each.env_id):
            if isinstance(environment, ControllerEnvironment):
                known.append(environment)
            else:
                _unknown_status(environment)
        with self._lock:
            self._environments.update(
                (environment.env_id, environment) for environment in known
            )
        with scoped_session(self._container) as db:
            report_list(db, listing, seen_at)
        with scoped_session(self._container) as db:
            # The number first, so that it claims no more than the rows have.
            as_of = EVENTS.up_to(db)
            environments = told_of(db, [each.env_id for each in listing.items])
        self._take_list(
            FleetAnswer(environments, frozenset(listing.unprojectable), as_of)
        )
        for listener in self._listeners:
            listener.listed(known)

    def _apply(self, frame: FleetFrame) -> None:
        match frame:
            case StateFrame(environment=ControllerEnvironment() as environment):
                with self._lock:
                    self._environments[environment.env_id] = environment
                with scoped_session(self._container) as db:
                    report(db, environment, datetime.now(UTC))
                self._tell(environment.env_id, environment)
            case StateFrame(environment=environment):
                _unknown_status(environment)
                with self._lock:
                    self._environments.pop(environment.env_id, None)
                with scoped_session(self._container) as db:
                    report(db, environment, datetime.now(UTC))
                self._tell(environment.env_id, None)
            case GoneFrame(env_id=env_id):
                with self._lock:
                    self._environments.pop(env_id, None)
                    self._sessions.pop(env_id, None)
                with scoped_session(self._container) as db:
                    report_gone(db, env_id)
                self._tell(env_id, None)
            case SessionsFrame(env_id=env_id, sessions=sessions):
                for view in sessions:
                    if not isinstance(view, SessionView):
                        logger.warning(
                            "Session %s of environment %s is in a state or a mode "
                            "Pilot does not know: %s, %s",
                            view.name,
                            env_id,
                            view.state,
                            view.mode,
                        )
                with self._lock:
                    self._sessions[env_id] = sessions
            case UsageFrame(reading=reading):
                self._take_usage(reading)

    def _tell(self, env_id: str, environment: ControllerEnvironment | None) -> None:
        for listener in self._listeners:
            listener.changed(env_id, environment)


def _unknown_status(environment: ReportedEnvironment) -> None:
    logger.warning(
        "Environment %s is in a status Pilot does not know: %s",
        environment.env_id,
        environment.status,
    )
