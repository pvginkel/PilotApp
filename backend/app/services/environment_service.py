"""Environments on demand: the core every use of Pilot's own shares, the
managed create, the claim, the start, the settle, the stop and the reset, and
the shutdown timer (design 2 §13.2, §13.3, §13.5; F88.1, F73.1; DB 233, 239).

Pilot starts an environment knowing whether it started it, and stops only what
it started, but the store at its update. The claim is `server_started_at`, set when Pilot's own `start` or
create scheduled the bring-up, and `started_pod_at`, the `pod.startedAt` that
bring-up settled on (D12; DB 233). An environment Pilot created is its own,
its use, `server_created_at` and `repo` set (DB 239, 644); the pool's rules
are the pool's module (`EnvironmentPool`), the store's the store's
(`EnvironmentStore`). The shutdown timer stops an
environment only while it is not exempt, no Session is `running` or `starting`
there, and its pod is still the claim's — on one of Pilot's own, whose every
pod is Pilot's, whatever pod runs there. On any other, a pod gone,
another's or unknown ends the claim with no stop, at the tick or at a settled
start; the claim's three columns, its deadline `stop_due_at` among them, end
together. The fleet consumer writes none of them (§13.1).

Nothing that is not Pilot's own is reset but the store `STORE_ENVIRONMENT_ID`
names while the record names none (`EnvironmentStore`), which the store's
update stops and resets (`StoreUpdater`): the one reset of an environment Pilot
did not create (F144.3; DB 239).
"""

import logging
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any

from sqlalchemy import Exists, Select, exists, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import InstrumentedAttribute, Session

from app.core_exceptions import ExternalServiceException
from app.database import scoped_session
from app.models import Environment
from app.models import Session as AgentSession
from app.models.reference import EnvironmentUse, SessionState
from app.services.controller_client import (
    ControllerClient,
    ControllerEnvironment,
    ControllerProblem,
    ControllerProblemType,
    ReportedEnvironment,
)
from app.services.supervisor import Supervisor

if TYPE_CHECKING:
    from app.services.container import ServiceContainer

logger = logging.getLogger(__name__)

SHUTDOWN_TIMER = "environment-shutdown"

GONE = "gone"
"""The `last_state` of an environment the controller no longer has."""

_BUSY_STATES = (SessionState.RUNNING, SessionState.STARTING)
_START_STATES = (SessionState.HELD, SessionState.STARTING)
LEAVING = ("deleting", GONE)
"""The statuses of an environment on its way out, or out: never free."""
_FAILED_SETTLES = ("error", "stopped", "deleting")
_AT_REST = ("running", *_FAILED_SETTLES)
"""The statuses a settled wait answers at; a wait run out can read running too."""


def reported_columns(
    environment: ReportedEnvironment, seen_at: datetime
) -> dict[str, Any]:
    """The columns of an Environment row the controller's report gives (§13.1).

    A null `name` is unset at the controller, whose callers fall back to the
    environment id.
    """
    return {
        "name": environment.name or environment.env_id,
        "last_state": environment.status,
        "last_seen_at": seen_at,
        "exempt": environment.exempt,
    }


class EnvironmentStartFailed(ExternalServiceException):
    """The controller refused the start, or the environment settled other than
    `running`: a session start fails on it (F125)."""

    def __init__(self, env_id: str, cause: str) -> None:
        self.env_id = env_id
        super().__init__(f"start environment {env_id}", cause)


class EnvironmentService:
    """Creates environments of Pilot's own, starts, resets and settles
    environments, and runs the shutdown timer."""

    def __init__(
        self,
        container: "ServiceContainer",
        supervisor: Supervisor,
        stop_after_seconds: float,
    ) -> None:
        """Register the shutdown timer, the reconcile its tick.

        Args:
            container: Gives the start its database sessions and the client
            supervisor: Runs the timer on its tick
            stop_after_seconds: How long an environment Pilot started stands
                idle before the shutdown timer stops it
        """
        self._container = container
        self._stop_after = timedelta(seconds=stop_after_seconds)
        supervisor.register_timer(
            SHUTDOWN_TIMER, self.run_shutdown_timer, needs_controller=True
        )

    def ensure_environment(self, db: Session, env_id: str) -> None:
        """Make the environment's row from the controller's own report, on
        Pilot's first touch of it, in the caller's transaction. A row a
        report of the controller's has reached is left as it is, the
        controller not asked. One no report has reached, with no
        `last_seen_at`, takes this one: a transcript's publication or a
        Conversation's opening wrote it, named by its id and not exempt
        (`PublicationService`, `CallerEnvironmentService.row`).

        Raises:
            ControllerProblem: `not-found` if the controller has no such
                environment
        """
        row = db.get(Environment, env_id)
        if row is None or row.last_seen_at is None:
            self.ensure_reported(db, env_id)

    def ensure_reported(self, db: Session, env_id: str) -> None:
        """Make the environment's row as `ensure_environment` makes it, the
        controller asked whether Pilot has the row or not; a row a report
        has reached is left as it is.

        Raises:
            ControllerProblem: `not-found` if the controller has no such
                environment
        """
        report = self._client().get_environment(env_id)
        reported = reported_columns(report, datetime.now(UTC))
        # An exempt environment is never armed (DB Environment `stop_due_at`).
        unarmed = {"stop_due_at": None} if report.exempt else {}
        # Two statements, so that a row a report has reached is locked by
        # neither: `ON CONFLICT DO UPDATE` locks the row it meets whatever its
        # `WHERE` says, and callers ask before the Project's lock.
        db.execute(
            insert(Environment)
            .values(id=env_id, **reported)
            .on_conflict_do_nothing(index_elements=[Environment.id])
        )
        # The row a session holds of the environment is read again as written.
        db.scalars(
            update(Environment)
            .where(Environment.id == env_id, Environment.last_seen_at.is_(None))
            .values(reported | unarmed)
            .returning(Environment),
            execution_options={"populate_existing": True},
        ).all()

    def create(self, repo: str, name: str | None) -> ControllerEnvironment:
        """Create an environment of Pilot's own from `repo`, `owner/Name`,
        managed by Pilot's client (§13.5), without `wait`: its answer,
        `provisioning`, carries its env id before its bring-up ends in a
        running pod. It is named `name`, or has no name.

        Raises:
            ControllerProblem: The controller refused it: `409
                admission-blocked` at the node's cap, `409 name-conflict`
                where the fleet holds the name, `403
                namespace-not-whitelisted`, `422 validation-error`
            ControllerUnreachable: The controller did not answer
            ExternalServiceException: The controller failed otherwise
        """
        return self._client().create_environment(repo, name)

    def record_created(
        self,
        db: Session,
        created: ControllerEnvironment,
        repo: str,
        use: EnvironmentUse,
    ) -> Environment:
        """The row of the environment Pilot's create made from `repo`, in the
        caller's transaction: Pilot's own, of `use`, its claim taken from the
        create's `202`, its pod unknown until its bring-up settles."""
        now = datetime.now(UTC)
        row = Environment(
            id=created.env_id,
            **reported_columns(created, now),
            use_code=use,
            server_created_at=now,
            repo=repo,
            server_started_at=now,
        )
        db.add(row)
        db.flush()
        logger.info("Created environment %s from %s, %s", created.env_id, repo, use)
        return row

    def start(self, env_id: str) -> ControllerEnvironment:
        """Bring the environment up and wait until it settles (§13.2).

        The start goes without `wait`, since only then does its answer say
        whether this call scheduled the bring-up: on `202` Pilot started it, and
        `server_started_at` is set in a transaction of its own before the wait,
        the claim's pod unknown until it settles; on `200` it was running
        already, and nothing is set. Then the wait, as `settle` makes it.

        Returns:
            The environment as the wait left it, `running`

        Raises:
            EnvironmentStartFailed: The controller refused the start (`409
                admission-blocked`), or the environment settled `error`,
                `stopped` or `deleting`
            ControllerUnreachable: The controller did not answer a call
            ExternalServiceException: The wait ran out before it settled, or
                the controller failed otherwise
        """
        with scoped_session(self._container) as db:
            self.ensure_environment(db, env_id)
        client = self._client()
        try:
            outcome = client.start_environment(env_id)
        except ControllerProblem as problem:
            if problem.problem_type is not ControllerProblemType.ADMISSION_BLOCKED:
                raise
            raise EnvironmentStartFailed(
                env_id, f"the controller refused it: {problem.title}"
            ) from problem
        if outcome.started:
            self._take_claim(env_id)
            logger.info("Started environment %s", env_id)
        else:
            logger.info("Environment %s was running already", env_id)
        return self.settle(env_id)

    def reset(self, env_id: str) -> ControllerEnvironment:
        """Bring the environment up in a tree made anew, for a start on a new
        conversation (§13.5) or the store's update (`StoreUpdater`), and wait
        until it settles. KubeCoder resets a
        `stopped` environment only, and its stop takes no `wait`: one not
        `stopped` is stopped first, `error` among them, and its settled
        `stopped` waited on. The reset ends in a running pod as a start does,
        so no start follows it: its `202` takes the claim, set in a
        transaction of its own before the wait, its pod unknown until it
        settles. Then the wait, as `settle` makes it.

        Returns:
            The environment as the wait left it, `running`

        Raises:
            EnvironmentStartFailed: The controller refused the reset (`409
                admission-blocked`), or the environment settled other than
                `stopped` after its stop, or `error`, `stopped` or `deleting`
                after its reset
            ControllerUnreachable: The controller did not answer a call
            ExternalServiceException: A wait ran out before it settled, or
                the controller failed otherwise
        """
        client = self._client()
        if client.stop_environment(env_id).status != "stopped":
            stopped = client.get_environment(env_id, wait="settled")
            if stopped.status not in _AT_REST:
                raise ExternalServiceException(
                    f"reset environment {env_id}",
                    f"it was still {stopped.status} when the wait for its stop ran out",
                )
            if stopped.status != "stopped":
                raise EnvironmentStartFailed(
                    env_id, f"it settled {stopped.status} after its stop"
                )
        try:
            client.reset_environment(env_id)
        except ControllerProblem as problem:
            if problem.problem_type is not ControllerProblemType.ADMISSION_BLOCKED:
                raise
            raise EnvironmentStartFailed(
                env_id, f"the controller refused its reset: {problem.title}"
            ) from problem
        self._take_claim(env_id)
        logger.info("Reset environment %s", env_id)
        return self.settle(env_id)

    def settle(self, env_id: str) -> ControllerEnvironment:
        """Wait until the environment's bring-up settles: the single `GET` with
        `wait=settled`, whose pod the claim is checked against, a claim with no
        pod yet taking it, and the shutdown timer armed if nothing runs or
        starts there.

        Returns:
            The environment as the wait left it, `running`

        Raises:
            EnvironmentStartFailed: The environment settled `error`, `stopped`
                or `deleting`
            ControllerUnreachable: The controller did not answer
            ExternalServiceException: The wait ran out before it settled, or
                the controller failed otherwise
        """
        settled = self._client().get_environment(env_id, wait="settled")
        with scoped_session(self._container) as db:
            _settle_claim(lock_environment(db, env_id), settled)
            self.arm_shutdown_timer(db, env_id)
        if settled.status in _FAILED_SETTLES:
            raise EnvironmentStartFailed(env_id, f"it settled {settled.status}")
        if settled.status != "running":
            raise ExternalServiceException(
                f"start environment {env_id}",
                f"it was still {settled.status} when the wait ran out",
            )
        return settled

    def arm_shutdown_timer(self, db: Session, env_id: str) -> None:
        """Set `stop_due_at` to now plus ENVIRONMENT_STOP_AFTER_SECONDS when Pilot
        started the environment, it is not exempt, and no Session is `running`
        or `starting` there; otherwise leave it as it is.

        It reads the Sessions under the Environment row's lock, so of two
        Sessions there whose turns end at once, the later's call arms it,
        whether each runs in the transaction that ended its Session's turn or
        after its commit.
        """
        self._arm(db, lock_environment(db, env_id))

    def clear_shutdown_timer(self, db: Session, env_id: str) -> None:
        """Clear `stop_due_at`, in the transaction that makes a Session there
        `running` or `starting`."""
        lock_environment(db, env_id).stop_due_at = None

    def run_shutdown_timer(self, db: Session) -> None:
        """The shutdown timer's tick, and its reconcile.

        Ends the claim on every overdue environment Pilot started, not exempt,
        with no Session `running` or `starting` there. One of Pilot's own,
        whose every pod is Pilot's (§13.5), is stopped whatever pod runs
        there; any other, read afresh, is stopped while its pod is the
        claim's, and left running when its pod is gone, another's or unknown.
        A claim with no pod yet is kept while a start of Pilot's waits there
        to resume, `held`; otherwise it ends, the environment stopped when it
        is Pilot's own, left running when it is not.
        Then arms every such environment that has no `stop_due_at`, which a
        restart between a Session's end and its arm leaves. Each environment's
        action is a transaction of its own, under the row's lock: a row another
        process's tick holds is skipped.
        """
        now = datetime.now(UTC)
        overdue = db.scalars(
            select(Environment.id)
            .where(Environment.stop_due_at <= now)
            .order_by(Environment.stop_due_at, Environment.id)
        ).all()
        for env_id in overdue:
            self._stop_if_overdue(db, env_id, now)
            db.commit()

        unarmed = db.scalars(
            select(Environment.id)
            .where(
                Environment.stop_due_at.is_(None),
                Environment.server_started_at.is_not(None),
                Environment.exempt.is_(False),
                ~_busy(Environment.id),
            )
            .order_by(Environment.id)
        ).all()
        for env_id in unarmed:
            row = try_lock_environment(db, env_id)
            if row is not None and row.stop_due_at is None:
                self._arm(db, row)
            db.commit()

    def _stop_if_overdue(self, db: Session, env_id: str, now: datetime) -> None:
        row = try_lock_environment(db, env_id)
        if (
            row is None
            or row.stop_due_at is None
            or row.stop_due_at > now
            or not _stoppable(db, row)
        ):
            return
        if row.started_pod_at is None and db.scalar(select(_starting(env_id))):
            return
        due = row.stop_due_at
        if row.use_code is not None:
            self._stop(env_id, due)
        elif row.started_pod_at is None:
            logger.info(
                "Environment %s has no pod of Pilot's start: its claim, due "
                "%s, ends with no stop",
                env_id,
                due.isoformat(),
            )
        elif self._runs_pod(env_id, row.started_pod_at):
            self._stop(env_id, due)
        else:
            logger.info(
                "Environment %s no longer runs the pod Pilot's start brought up: "
                "its claim, due %s, ends with no stop",
                env_id,
                due.isoformat(),
            )
        end_claim(row)

    def _runs_pod(self, env_id: str, started_at: datetime) -> bool:
        """Whether the environment, read afresh with no wait, runs the pod that
        started at `started_at`; one the controller no longer has runs none."""
        try:
            environment = self._client().get_environment(env_id)
        except ControllerProblem as problem:
            if problem.problem_type is not ControllerProblemType.NOT_FOUND:
                raise
            return False
        return _pod_started_at(environment) == started_at

    def _stop(self, env_id: str, due: datetime) -> None:
        try:
            self._client().stop_environment(env_id)
        except ControllerProblem as problem:
            if problem.problem_type is not ControllerProblemType.NOT_FOUND:
                raise
            logger.info(
                "Environment %s is gone: its shutdown, due %s, is cleared",
                env_id,
                due.isoformat(),
            )
        else:
            logger.info("Stopped environment %s, due %s", env_id, due.isoformat())

    def _arm(self, db: Session, row: Environment) -> None:
        if not _stoppable(db, row):
            return
        row.stop_due_at = datetime.now(UTC) + self._stop_after
        logger.info(
            "Armed the shutdown of environment %s, due %s",
            row.id,
            row.stop_due_at.isoformat(),
        )

    def _take_claim(self, env_id: str) -> None:
        """The claim of a bring-up Pilot's call scheduled, in a transaction of
        its own before its wait: its pod unknown until it settles."""
        with scoped_session(self._container) as db:
            row = lock_environment(db, env_id)
            row.server_started_at = datetime.now(UTC)
            row.started_pod_at = None

    def _client(self) -> ControllerClient:
        client: ControllerClient = self._container.controller_client()
        return client


def lock_environment(db: Session, env_id: str) -> Environment:
    """The Environment row, locked and read afresh."""
    return db.scalars(_locking(env_id)).one()


def try_lock_environment(db: Session, env_id: str) -> Environment | None:
    """The Environment row, locked and read afresh; None while another
    transaction holds it."""
    return db.scalars(_locking(env_id, skip_locked=True)).one_or_none()


def _locking(env_id: str, *, skip_locked: bool = False) -> Select[Environment]:
    return (
        select(Environment)
        .where(Environment.id == env_id)
        .with_for_update(skip_locked=skip_locked)
        .execution_options(populate_existing=True)
    )


def _settle_claim(row: Environment, settled: ControllerEnvironment) -> None:
    """The claim, as a settled start finds the environment: a claim with no pod
    yet — its `202` just made, or recorded by a start cut before its settle —
    takes the settled pod, and ends when the environment came to rest with no
    pod of known start. On one of Pilot's own, whose every pod is Pilot's
    (§13.5), a claim on another pod takes the pod it reads as one with no pod
    yet does; on any other it ends (D12)."""
    if row.server_started_at is None:
        return
    pod_started_at = _pod_started_at(settled)
    if row.started_pod_at is None or row.use_code is not None:
        if pod_started_at is None and settled.status in _AT_REST:
            logger.info(
                "Environment %s settled %s with no pod of Pilot's start: its "
                "claim ends",
                row.id,
                settled.status,
            )
            end_claim(row)
        else:
            row.started_pod_at = pod_started_at
    elif row.started_pod_at != pod_started_at:
        logger.info(
            "Environment %s no longer runs the pod Pilot's start brought up: "
            "its claim ends",
            row.id,
        )
        end_claim(row)


def end_claim(row: Environment) -> None:
    """End the claim, its three columns together (DB 233)."""
    row.server_started_at = None
    row.stop_due_at = None
    row.started_pod_at = None


def _pod_started_at(environment: ControllerEnvironment) -> datetime | None:
    return None if environment.pod is None else environment.pod.started_at


def _busy(env_id: InstrumentedAttribute[str] | str) -> Exists:
    """Whether a Session is `running` or `starting` in the environment."""
    return exists().where(
        AgentSession.environment_id == env_id,
        AgentSession.state_code.in_(_BUSY_STATES),
    )


def _starting(env_id: str) -> Exists:
    """Whether a start of Pilot's is to run in the environment: a Session
    `held` or `starting` there."""
    return exists().where(
        AgentSession.environment_id == env_id,
        AgentSession.state_code.in_(_START_STATES),
    )


def _stoppable(db: Session, row: Environment) -> bool:
    """Whether the server may stop the environment now: it started it, it is
    not exempt, and no Session is `running` or `starting` there."""
    if row.server_started_at is None or row.exempt:
        return False
    return not db.scalar(select(_busy(row.id)))
