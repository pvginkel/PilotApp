"""Environments on demand: the core every use of Pilot's own shares, the
managed create, the claim, the start, the settle, the stop, the reset and the
restart, and the claim's deadline (design 2 §13.2, §13.3, §13.5; F88.1, F73.1; DB 233, 239).

Pilot starts an environment knowing whether it started it, and stops only what
it started, but the store at its update and, outside its claim, an idle one
(`IdleStop`) or one stopped to make room at the node's cap (`EnvironmentRoom`;
DB 649). A create, a start or a reset the node's cap refuses is made once more
after that room is made (F171.5). The claim is `server_started_at`, set when
Pilot's create, or a start or a reset for the claim's use, scheduled the
bring-up, and `started_pod_at`, the `pod.startedAt` that bring-up settled on
(D12; DB 233). An environment Pilot created is its own, its
`server_created_at` and `repo` set (DB 239, 644); the pool's rules are the
pool's module (`EnvironmentPool`). The shutdown timer's deadline, `stop_due_at`,
is armed only on an environment Pilot started, whatever KubeCoder's exemption of
it from the node's cap says, and while no lease keeps it running (`lease_rules`):
as the list of the leases comes that says so (`lease_rows`), at the settle of a
bring-up that no such lease waits for, or else by the upkeep sweep. The claim's
stop, at that deadline, is the sweep's too (`ClaimStop`), and waits while a lease
with no environment yet will get this one (`lease_rules.awaited`; F171.1). On one
not Pilot's own, a pod gone, another's or unknown ends the claim with no stop, at
the sweep or at a settled start of the claim's use; the claim's three columns, its
deadline among them, end together. The fleet consumer writes none of them (§13.1).

The core's create, start, reset and settle serve a use its caller brings
(`StartUse`): the core brings the environment up, makes room at the node's
cap by the use's rule and settles it; whether a bring-up it scheduled takes
the claim, and what its failure says, is the use's. A Session's start and the
store's update bring the claim's (`ClaimedStart`), whose settled start checks
the claim; a start for a person brings its own, which takes none
(`PersonStart`; DB 683).

Nothing that is not Pilot's own is reset by Pilot's own work but the store
`STORE_ENVIRONMENT_ID` names while the record names none, which the store's
update stops and resets (F144.3; DB 239). A person's press of the Environments
popup's Reset resets any environment, through the acts' own call
(`EnvironmentActs`; F143.1 as changed, F177.7).
"""

import logging
import uuid
from abc import ABC, abstractmethod
from collections.abc import Iterable
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

from sqlalchemy import Select, exists, select
from sqlalchemy.orm import Session

from app.agents.controller_environments import ControllerEnvironments
from app.agents.controller_shapes import ControllerEnvironment, ReportedEnvironment
from app.agents.environment_answers import EnvironmentAnswer
from app.agents.environment_rows import as_it_is, report_first
from app.agents.lease_rules import kept_from_others, kept_running
from app.agents.models import Environment
from app.core_exceptions import ExternalServiceException
from app.database import scoped_session
from app.services.controller_problems import ControllerProblem, ControllerProblemType

if TYPE_CHECKING:
    from app.agents.environment_room import EnvironmentRoom
    from app.services.container import ServiceContainer

logger = logging.getLogger(__name__)

IN_USE_MARGIN = timedelta(seconds=60)
"""How far behind its read a last use may read and still read now: a read of
an environment in use answers its own instant, to the second, by the
controller's clock."""
_FAILED_SETTLES = ("error", "stopped", "deleting")
_AT_REST = ("running", *_FAILED_SETTLES)
"""The statuses a settled wait answers at; a wait run out can read running too."""


class EnvironmentStartFailed(ExternalServiceException):
    """The controller refused the start, or the environment settled other than
    `running`: a session start fails on it (F125)."""

    def __init__(self, env_id: str, cause: str, *, words: str = "") -> None:
        """`words` are the controller's alone for it (F183.4): a refusal's
        title, the newest error issue's; empty where it gave none."""
        self.env_id = env_id
        self.words = words
        super().__init__(f"start environment {env_id}", cause)


class StartUse(ABC):
    """A use of the start core (`EnvironmentService`): what it records of a
    bring-up its call scheduled and of the environment the bring-up's wait
    found, what it keeps from the stop that makes room for it at the node's cap
    (`EnvironmentRoom`), and the words of its failure. A wait that ran out, a
    refusal other than the cap's and a create's refusal are the controller's
    failure, raised as they came whatever the use."""

    creating_for: uuid.UUID | None = None
    """The lease a create of the use makes an environment for, its take
    having found none; None for any other bring-up. No free environment is
    kept for it from the room its create asks for (`EnvironmentRoom`)."""

    @abstractmethod
    def scheduled(self, env_id: str) -> None:
        """A bring-up the use's start or reset scheduled, answered `202`,
        before its wait."""

    @abstractmethod
    def settled(self, env_id: str, environment: ControllerEnvironment) -> None:
        """The environment as the wait for its bring-up found it, whatever its
        status."""

    @abstractmethod
    def keeps(
        self, db: Session, environment: ReportedEnvironment, read_at: datetime
    ) -> bool:
        """Whether the room made for the use's bring-up passes over
        `environment`, as a read made at `read_at` gives it, beyond what every
        room passes over; read in the room's pick, `db`."""

    @abstractmethod
    def refused(self, env_id: str, problem: ControllerProblem) -> Exception:
        """The failure of a start the node's cap refused, `409
        admission-blocked`, once the room made has not sufficed."""

    @abstractmethod
    def reset_refused(self, env_id: str, problem: ControllerProblem) -> Exception:
        """The failure of a reset the node's cap refused, as `refused`."""

    @abstractmethod
    def stop_failed(self, env_id: str, stopped: ControllerEnvironment) -> Exception:
        """The failure of a reset whose stop came to rest other than
        `stopped`."""

    @abstractmethod
    def failed(self, env_id: str, settled: ControllerEnvironment) -> Exception:
        """The failure of a bring-up that came to rest `error`, `stopped` or
        `deleting`."""


class EnvironmentService:
    """Creates environments of Pilot's own, starts, resets and settles
    environments, and arms the shutdown timer's deadline."""

    def __init__(
        self,
        container: "ServiceContainer",
        stop_after_seconds: float,
    ) -> None:
        """Keep the shutdown timer's measure.

        Args:
            container: Gives the start its database sessions and the client
            stop_after_seconds: How long an environment Pilot started stands
                idle before the claim's stop stops it
        """
        self._container = container
        self._stop_after = timedelta(seconds=stop_after_seconds)

    def ensure_environment(self, db: Session, env_id: str) -> None:
        """Have the environment's row, made from the controller's own report where
        Agents has none yet, in the caller's transaction.

        Raises:
            ControllerProblem: `not-found` if the controller has no such
                environment
        """
        if db.get(Environment, env_id) is None:
            report = self._client().get_environment(env_id)
            report_first(db, report, datetime.now(UTC))

    def create(
        self, repo: str, name: str | None, use: StartUse
    ) -> ControllerEnvironment:
        """Create an environment of Pilot's own from `repo`, `owner/Name`,
        managed by Pilot's client (§13.5), for `use`, without `wait`: its
        answer, `provisioning`, carries its env id before its bring-up ends in
        a running pod. It is named `name`, or has no name.

        Raises:
            ControllerProblem: The controller refused it: `409
                admission-blocked` at the node's cap once the room made
                there by `use`'s rule has not sufficed (`EnvironmentRoom`),
                `409 name-conflict` where the fleet holds the name, `403
                namespace-not-whitelisted`, `422 validation-error`
            ControllerUnreachable: The controller did not answer
            ExternalServiceException: The controller failed otherwise
        """
        client = self._client()
        return self._room().admitted(lambda: client.create_environment(repo, name), use)

    def record_created(
        self,
        db: Session,
        created: ControllerEnvironment,
        repo: str,
        *,
        pooled: bool,
    ) -> EnvironmentAnswer:
        """The row of the environment Pilot's create made from `repo`, in the
        caller's transaction, and how it stands: Pilot's own, the pool's where
        `pooled`, its claim taken from the create's `202`, its pod unknown until
        its bring-up settles. The fleet stream can have told of it before the
        create's answer is recorded. What it said is newer, and stays."""
        now = datetime.now(UTC)
        made = report_first(db, created, now)
        row = lock_environment(db, created.env_id)
        if made:
            row.repo = repo
        row.pooled = pooled
        row.server_created_at = row.server_started_at = now
        answer = as_it_is(db, created.env_id)
        assert answer is not None
        return answer

    def drop_claim(self, env_id: str) -> None:
        """End Pilot's claim on the environment, if there is one, in a
        transaction of its own."""
        with scoped_session(self._container) as db:
            row = db.scalars(_locking(env_id)).one_or_none()
            if row is not None:
                end_claim(row)

    def start(self, env_id: str, use: StartUse) -> ControllerEnvironment:
        """Bring the environment up for `use` and wait until it settles
        (§13.2).

        The start goes without `wait`, since only then does its answer say
        whether this call scheduled the bring-up: on `202` it did, and `use`
        records it before the wait (`StartUse.scheduled`); on `200` it was
        running already. Then the wait, as `settle` makes it.

        Returns:
            The environment as the wait left it, `running`

        Raises:
            Exception: `use`'s failure: the controller refused the start (`409
                admission-blocked`) once the room made at the node's cap by
                `use`'s rule has not sufficed (`EnvironmentRoom`), or the
                environment settled `error`, `stopped` or `deleting`
            ControllerUnreachable: The controller did not answer a call
            ExternalServiceException: The wait ran out before it settled, or
                the controller failed otherwise
        """
        with scoped_session(self._container) as db:
            self.ensure_environment(db, env_id)
        client = self._client()
        try:
            outcome = self._room().admitted(
                lambda: client.start_environment(env_id), use
            )
        except ControllerProblem as problem:
            if problem.problem_type is not ControllerProblemType.ADMISSION_BLOCKED:
                raise
            raise use.refused(env_id, problem) from problem
        if outcome.started:
            use.scheduled(env_id)
            logger.info("Started environment %s", env_id)
        else:
            logger.info("Environment %s was running already", env_id)
        return self.settle(env_id, use)

    def reset(self, env_id: str, use: StartUse) -> ControllerEnvironment:
        """Bring the environment up in a tree made anew for `use`, for a start
        on a new conversation (§13.5) or the store's update (`StoreUpdater`),
        and wait until it settles. KubeCoder resets a
        `stopped` environment only, and its stop takes no `wait`: one not
        `stopped` is stopped first, `error` among them, and its settled
        `stopped` waited on. The reset ends in a running pod as a start does,
        so no start follows it: its `202`, a bring-up it scheduled, `use`
        records before the wait (`StartUse.scheduled`). Then the wait, as
        `settle` makes it.

        Returns:
            The environment as the wait left it, `running`

        Raises:
            Exception: `use`'s failure: the controller refused the reset
                (`409 admission-blocked`) once the room made at the node's cap
                by `use`'s rule has not sufficed (`EnvironmentRoom`), or the
                environment settled other than `stopped` after its stop, or
                `error`, `stopped` or `deleting` after its reset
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
                raise use.stop_failed(env_id, stopped)
        try:
            self._room().admitted(lambda: client.reset_environment(env_id), use)
        except ControllerProblem as problem:
            if problem.problem_type is not ControllerProblemType.ADMISSION_BLOCKED:
                raise
            raise use.reset_refused(env_id, problem) from problem
        use.scheduled(env_id)
        logger.info("Reset environment %s", env_id)
        return self.settle(env_id, use)

    def settle(self, env_id: str, use: StartUse) -> ControllerEnvironment:
        """Wait until the environment's bring-up for `use` settles: the single
        `GET` with `wait=settled`, which `use` records whatever it found
        (`StartUse.settled`).

        Returns:
            The environment as the wait left it, `running`

        Raises:
            Exception: `use`'s failure: the environment settled `error`,
                `stopped` or `deleting`
            ControllerUnreachable: The controller did not answer
            ExternalServiceException: The wait ran out before it settled, or
                the controller failed otherwise
        """
        settled = self._client().get_environment(env_id, wait="settled")
        use.settled(env_id, settled)
        if settled.status in _FAILED_SETTLES:
            raise use.failed(env_id, settled)
        if settled.status != "running":
            raise ExternalServiceException(
                f"start environment {env_id}",
                f"it was still {settled.status} when the wait ran out",
            )
        return settled

    def restart(self, env_id: str) -> ControllerEnvironment:
        """Restart the running environment onto a new pod, its images read
        afresh, and wait until that bring-up settles: one call with
        `wait=settled`, since without it the answer is the old pod's
        snapshot, the claim checked against the pod it settles on as `settle`
        checks it. The room made at the node's cap is not asked: KubeCoder
        admits the restart of an environment exempt from the cap, as the
        store, the one Pilot restarts, is.

        Returns:
            The environment as the wait left it, `running` on its new pod

        Raises:
            ControllerUnreachable: The controller did not answer
            ExternalServiceException: The controller refused the restart
                (`409 conflict` for one not running), the wait ran out before
                the new pod settled, the new pod settled other than
                `running`, or the controller failed otherwise
        """
        operation = f"restart environment {env_id}"
        outcome = self._client().restart_environment(env_id, wait="settled")
        if not outcome.answered:
            raise ExternalServiceException(
                operation, "the wait for its new pod ran out"
            )
        settled = outcome.environment
        self.check_claim(env_id, settled)
        if settled.status != "running":
            raise ExternalServiceException(
                operation, f"its new pod settled {settled.status}"
            )
        logger.info("Restarted environment %s", env_id)
        return settled

    def arm(self, row: Environment) -> None:
        """Set `stop_due_at` of an environment Pilot started to now plus
        ENVIRONMENT_STOP_AFTER_SECONDS, its row locked and no lease there that
        keeps it running; any other's is left as it is."""
        if row.server_started_at is None:
            return
        row.stop_due_at = datetime.now(UTC) + self._stop_after
        logger.info(
            "Armed the shutdown of environment %s, due %s",
            row.id,
            row.stop_due_at.isoformat(),
        )

    def check_claim(self, env_id: str, settled: ControllerEnvironment) -> None:
        """The claim checked against the pod a settled wait found, a claim
        with no pod yet taking it, and the shutdown timer armed if no lease
        keeps it running."""
        with scoped_session(self._container) as db:
            row = lock_environment(db, env_id)
            _settle_claim(row, settled)
            if not db.scalar(select(kept_running(env_id))):
                self.arm(row)

    def take_claim(self, env_id: str) -> None:
        """The claim of a bring-up Pilot's call scheduled, in a transaction of
        its own before its wait: its pod unknown until it settles."""
        with scoped_session(self._container) as db:
            row = lock_environment(db, env_id)
            row.server_started_at = datetime.now(UTC)
            row.started_pod_at = None

    def _client(self) -> ControllerEnvironments:
        client: ControllerEnvironments = self._container.controller_environments()
        return client

    def _room(self) -> "EnvironmentRoom":
        room: EnvironmentRoom = self._container.environment_room()
        return room


class ClaimedStart(StartUse):
    """The use of Pilot's own work, a Session's start and the store's update:
    a bring-up its call scheduled is Pilot's, its claim taken before its wait,
    the claim checked against the pod the wait found (D12; DB 233); its room
    passes over nothing but what every room does; its failure is the start's
    (F125)."""

    def __init__(
        self,
        environment_service: EnvironmentService,
        creating_for: uuid.UUID | None = None,
    ) -> None:
        """Keep the core, which keeps the claim.

        Args:
            environment_service: Takes and checks the claim
            creating_for: The lease its create makes an environment for
        """
        self._environments = environment_service
        self.creating_for = creating_for

    def scheduled(self, env_id: str) -> None:
        self._environments.take_claim(env_id)

    def settled(self, env_id: str, environment: ControllerEnvironment) -> None:
        self._environments.check_claim(env_id, environment)

    def keeps(
        self, db: Session, environment: ReportedEnvironment, read_at: datetime
    ) -> bool:
        return False

    def refused(self, env_id: str, problem: ControllerProblem) -> Exception:
        return EnvironmentStartFailed(
            env_id, f"the controller refused it: {problem.title}", words=problem.title
        )

    def reset_refused(self, env_id: str, problem: ControllerProblem) -> Exception:
        return EnvironmentStartFailed(
            env_id,
            f"the controller refused its reset: {problem.title}",
            words=problem.title,
        )

    def stop_failed(self, env_id: str, stopped: ControllerEnvironment) -> Exception:
        return EnvironmentStartFailed(
            env_id, f"it settled {stopped.status} after its stop"
        )

    def failed(self, env_id: str, settled: ControllerEnvironment) -> Exception:
        return EnvironmentStartFailed(
            env_id,
            f"it settled {settled.status}",
            words=newest_error(settled) or "",
        )


def newest_error(environment: ControllerEnvironment) -> str | None:
    """The title of the environment's newest error issue; None where it has
    none."""
    errors = [issue for issue in environment.issues if issue.severity == "error"]
    # The list is in the order KubeCoder recorded each: the last is the newest.
    return errors[-1].title if errors else None


def lock_environment(db: Session, env_id: str) -> Environment:
    """The Environment row, locked and read afresh."""
    return db.scalars(_locking(env_id)).one()


def try_lock_environment(db: Session, env_id: str) -> Environment | None:
    """The Environment row, locked and read afresh; None while another
    transaction holds it, one that puts a lease there among them."""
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
    pod = pod_started_at(settled)
    if row.started_pod_at is None or row.server_created_at is not None:
        if pod is None and settled.status in _AT_REST:
            logger.info(
                "Environment %s settled %s with no pod of Pilot's start: its "
                "claim ends",
                row.id,
                settled.status,
            )
            end_claim(row)
        else:
            row.started_pod_at = pod
    elif row.started_pod_at != pod:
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


def pod_started_at(environment: ControllerEnvironment) -> datetime | None:
    """The `startedAt` of the environment's pod; None with no pod, or one of
    unknown start."""
    return None if environment.pod is None else environment.pod.started_at


def in_use_now(environment: ReportedEnvironment, read_at: datetime) -> bool:
    """Whether someone is in the environment now, as a read made at
    `read_at` answers it: a window, an SSH session or a Claude turn there
    makes its last use read the read's own instant (F171.4)."""
    last_use = environment.last_env_activity
    return last_use is not None and last_use >= read_at - IN_USE_MARGIN


def last_use(
    environment: ReportedEnvironment, started_for_person_at: datetime | None
) -> datetime | None:
    """The environment's last use as the idle stop and the room made count it:
    the later of KubeCoder's last use and Pilot's latest start of it for a
    person, of the two that are known; None with neither (F171.2, F183.7; DB
    649)."""
    known = [
        at
        for at in (environment.last_env_activity, started_for_person_at)
        if at is not None
    ]
    return max(known, default=None)


def started_for_person(db: Session, env_ids: Iterable[str]) -> dict[str, datetime]:
    """Pilot's latest start for a person of each of the environments that it
    has started for one (DB 683)."""
    rows = db.execute(
        select(Environment.id, Environment.started_for_person_at).where(
            Environment.id.in_(env_ids)
        )
    )
    return {env_id: at for env_id, at in rows if at is not None}


def coming_up(db: Session, env_id: str) -> bool:
    """Whether a bring-up of Pilot's there awaits its settle: its claim has no
    pod yet."""
    return bool(
        db.scalar(
            select(
                exists().where(
                    Environment.id == env_id,
                    Environment.server_started_at.is_not(None),
                    Environment.started_pod_at.is_(None),
                )
            )
        )
    )


def claim_stoppable(db: Session, row: Environment) -> bool:
    """Whether the environment is the claim's stop's: Pilot started it, whatever
    its `exempt` reads (F88.1), and no lease keeps it running. A stop asks too
    whether a lease that waits for one will get it (`lease_rules.awaited`)."""
    return row.server_started_at is not None and not db.scalar(
        select(kept_running(row.id))
    )


def pilot_holds(db: Session, env_id: str) -> bool:
    """Whether Pilot holds the environment from a stop outside its claim (DB
    649): a claim of Pilot's there, or a lease that keeps it from others, read
    under its row's lock, held to the end of `db`'s transaction; a row another
    transaction holds is held. One no report has reached yet has no row, and no
    lease."""
    if db.get(Environment, env_id) is None:
        return False
    row = try_lock_environment(db, env_id)
    if row is None or row.server_started_at is not None:
        return True
    return bool(db.scalar(select(kept_from_others(env_id))))
