"""Room made at the node's cap: on KubeCoder's refusal of a bring-up of
Pilot's, `409 admission-blocked`, one environment stopped and the bring-up
made once more (design 6; F171.5, F143.5, F170.3; DB 649's second case).

The bring-ups are the core's create, start and reset (`EnvironmentService`): a
work item's, and the store's create at the switch. The environment stopped is,
first, one of Pilot's pool idle under the claim, the one due soonest: one the
claim's stop may stop (`EnvironmentService.claim_stoppable`), that no held
start will take (`environment_free.awaited`; F171.1), that KubeCoder does not
exempt from the cap, whose stop would free no place on the node, running, and
nobody in it now (F171.4). A start that is creating an environment has none
kept for it: its take found none (`StartUse.creating_for`). Else it is one of
the operator's that KubeCoder's timer pick would find available, by the
controller's facts: managed by no client, running, in mode `normal`, no setup
running, not exempt, no timer's run on it, neither the store nor the one a
`create` replaced, and not held by Pilot (`pilot_holds`); the one used longest
ago first, by its last use as the idle stop counts it, the later of KubeCoder's
last use and Pilot's latest start of it for a person, of the two that are known
(`last_use`), one with neither known before any. A window or an SSH session
there makes KubeCoder's last use read now, which puts it last. Where
KubeCoder's own pick differs, by its order by name and by its exemption read
only of a stopped one, these conditions and this order govern. Of either, the
bring-up's use, the one its caller brings (`StartUse`), passes over those it
keeps (`StartUse.keeps`), as the pool's read afresh, or the fleet's read, gives
them.

Of either, a read of its sessions just before its stop passes over one where a
session is working, and a read the controller refuses passes over it. The
picks take turns across processes (`ROOM_LOCK`), each pick's stop answered
and its claim ended before the next pick reads, so that starts refused at
once each stop a different one. The bring-up is made again once the one
stopped reads `stopped`, its pod gone and its slot with it. Nothing to stop,
a stop that comes to rest otherwise, or a second refusal leaves the refusal as
it came, which a start or a reset raises in its use's words
(`StartUse.refused`): a work item's failed start (F125), the store's update's
error. Each
stop is logged with the environment's last use, and recorded nowhere (649).
"""

import logging
import threading
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.controller_environments import ControllerEnvironments
from app.agents.controller_shapes import ControllerEnvironment, ReportedEnvironment
from app.agents.environment_free import awaited
from app.agents.environment_service import (
    EnvironmentService,
    StartUse,
    end_claim,
    in_use_now,
    last_use,
    pilot_holds,
    started_for_person,
    try_lock_environment,
)
from app.models import Environment
from app.models.reference import EnvironmentUse
from app.services.advisory_turn import advisory_turn
from app.services.controller_problems import ControllerProblem, ControllerProblemType
from app.services.environment_store import EnvironmentStore

if TYPE_CHECKING:
    from app.services.container import ServiceContainer

logger = logging.getLogger(__name__)

ROOM_LOCK = 649
"""The advisory lock's class of the room's pick, its second key 0."""

_NEVER = datetime.min.replace(tzinfo=UTC)


class EnvironmentRoom:
    """Makes room at the node's cap for a bring-up of Pilot's it refused."""

    def __init__(
        self,
        container: "ServiceContainer",
        environment_service: EnvironmentService,
        environment_store: EnvironmentStore,
    ) -> None:
        """Keep what the pick reads.

        Args:
            container: Gives the pick its database sessions and the client
            environment_service: Says whether one of the pool is the claim's
                stop's to stop
            environment_store: Names the store, never stopped
        """
        self._container = container
        self._environments = environment_service
        self._store = environment_store
        self._lock = threading.Lock()
        self._creating: set[uuid.UUID] = set()

    def admitted[T](self, bring_up: Callable[[], T], use: StartUse) -> T:
        """`bring_up`'s answer: on the node's refusal, room made by `use`'s
        rule and `bring_up` made once more, its refusal then raised as it
        came.

        Raises:
            ControllerProblem: `409 admission-blocked` with nothing stopped,
                with the one stopped not `stopped` when the wait for its
                stop ran out, or refused again; any other refusal of
                `bring_up`'s
            ControllerUnreachable: The controller did not answer
            ExternalServiceException: The controller failed otherwise
        """
        with self._creating_for(use):
            try:
                return bring_up()
            except ControllerProblem as problem:
                if (
                    problem.problem_type is not ControllerProblemType.ADMISSION_BLOCKED
                    or not self._made(use)
                ):
                    raise
            return bring_up()

    @contextmanager
    def _creating_for(self, use: StartUse) -> Iterator[None]:
        """The Session `use` creates an environment for, where it creates one,
        known to every pick of this process while the create is made: two
        starts that create at once keep no free one from each other's room.
        Another process's pick keeps one for it."""
        if use.creating_for is None:
            yield
            return
        with self._lock:
            self._creating.add(use.creating_for)
        try:
            yield
        finally:
            with self._lock:
                self._creating.discard(use.creating_for)

    def _made(self, use: StartUse) -> bool:
        """One environment stopped, and its stop awaited: False when none
        was, or the one stopped came to rest other than `stopped`."""
        with advisory_turn(self._container.session_maker(), ROOM_LOCK, 0) as db:
            stopped = self._pools(db, use) or self._operators(db, use)
        if stopped is None:
            logger.info("Nothing to stop to make room at the node's cap")
            return False
        if stopped.status != "stopped":
            stopped = self._client().get_environment(stopped.env_id, wait="settled")
        if stopped.status != "stopped":
            logger.warning(
                "Environment %s, stopped to make room at the node's cap, is %s: "
                "the refused bring-up is not made again",
                stopped.env_id,
                stopped.status,
            )
            return False
        return True

    def _pools(self, db: Session, use: StartUse) -> ControllerEnvironment | None:
        """One of the pool's idle under the claim stopped, the one due
        soonest, and its claim ended; None when none is."""
        with self._lock:
            creating = frozenset(self._creating)
        due = db.scalars(
            select(Environment.id)
            .where(
                Environment.use_code == EnvironmentUse.POOL,
                Environment.stop_due_at.is_not(None),
            )
            .order_by(Environment.stop_due_at, Environment.id)
        ).all()
        for env_id in due:
            candidate = db.begin_nested()
            row = try_lock_environment(db, env_id)
            if (
                row is not None
                and row.stop_due_at is not None
                and not row.exempt
                and self._environments.claim_stoppable(db, row)
                and not awaited(db, row, creating)
            ):
                stopped = self._stop_unused(db, row, use)
                if stopped is not None:
                    end_claim(row)
                    candidate.commit()
                    return stopped
            candidate.rollback()
        return None

    def _stop_unused(
        self, db: Session, row: Environment, use: StartUse
    ) -> ControllerEnvironment | None:
        """The pool's environment stopped where it runs, nobody is in it now
        (F171.4) and `use` keeps it not, as a read of it afresh answers; None
        when it is not."""
        env_id = row.id
        read_at = datetime.now(UTC)
        try:
            environment = self._client().get_environment(env_id)
        except ControllerProblem as problem:
            logger.info(
                "Environment %s is passed over: it could not be read: %s",
                env_id,
                problem,
            )
            return None
        if (
            environment.status != "running"
            or in_use_now(environment, read_at)
            or use.keeps(db, environment, read_at)
        ):
            return None
        return self._stop(environment, last_use(environment, row.started_for_person_at))

    def _operators(self, db: Session, use: StartUse) -> ControllerEnvironment | None:
        """One of the operator's stopped, the one used longest ago first, of
        those `use` keeps not; None when none is available."""
        client = self._client()
        read_at = datetime.now(UTC)
        try:
            listing = client.list_environments()
        except ControllerProblem as problem:
            logger.info("The fleet could not be read to make room: %s", problem)
            return None
        available = [e for e in listing.items if self._available(db, e)]
        if not available:
            return None
        started = started_for_person(db, [e.env_id for e in available])
        used = {e.env_id: last_use(e, started.get(e.env_id)) for e in available}
        available.sort(key=lambda e: (used[e.env_id] or _NEVER, e.env_id))
        try:
            timer_runs = client.timer_run_environments()
        except ControllerProblem as problem:
            logger.info("The timers could not be read to make room: %s", problem)
            return None
        for environment in available:
            if environment.env_id in timer_runs:
                continue
            candidate = db.begin_nested()
            if not pilot_holds(db, environment.env_id) and not use.keeps(
                db, environment, read_at
            ):
                stopped = self._stop(environment, used[environment.env_id])
                if stopped is not None:
                    candidate.commit()
                    return stopped
            candidate.rollback()
        return None

    def _available(self, db: Session, environment: ReportedEnvironment) -> bool:
        """Whether the list's facts leave it to KubeCoder's timer pick."""
        return (
            environment.managed_by is None
            and environment.status == "running"
            and environment.mode == "normal"
            and not environment.setup_running
            and not environment.exempt
            and not self._store.is_a_store(db, environment.env_id)
        )

    def _stop(
        self, environment: ReportedEnvironment, used: datetime | None
    ) -> ControllerEnvironment | None:
        """Stop the environment, its sessions read just before, the stop
        logged with its last use, `used`: None, with nothing stopped, when one
        is working there, or the read or the stop is refused."""
        env_id = environment.env_id
        client = self._client()
        try:
            sessions = client.list_sessions(env_id)
        except ControllerProblem as problem:
            logger.info(
                "Environment %s is passed over: its sessions could not be read: %s",
                env_id,
                problem,
            )
            return None
        working = [session.name for session in sessions if session.working]
        if working:
            logger.info(
                "Environment %s is passed over: %s working",
                env_id,
                ", ".join(working),
            )
            return None
        try:
            stopped = client.stop_environment(env_id)
        except ControllerProblem as problem:
            logger.info(
                "Environment %s is passed over: its stop was refused: %s",
                env_id,
                problem,
            )
            return None
        logger.info(
            "Stopped environment %s to make room at the node's cap, last used %s",
            env_id,
            "never" if used is None else used.isoformat(),
        )
        return stopped

    def _client(self) -> ControllerEnvironments:
        client: ControllerEnvironments = self._container.controller_environments()
        return client
