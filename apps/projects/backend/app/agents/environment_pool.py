"""The pool: the work environments Pilot creates from a repository, takes,
names, frees and deletes, and the delete timer (design 2 §13.5; F143.1, F143.3;
DB 239 to 242).

An environment of the pool is one of Pilot's own that is `pooled` (DB 643, 644);
its bring-up, its claim, its reset and its stop are the core's
(`EnvironmentService`). Which are free, and in what order they are taken, is
`lease_rules`'. A start takes a free one of its lease's repository for that
lease, which has it from the same commit on, renamed after the taking Project.
A start on a new conversation runs in a tree made anew: a created one as it is,
any other reset, its reset's `202` taking the claim as a start's does. The
delete timer's tick clears the name of one that has become free and sets its
`delete_due_at`, both or neither, and deletes it once that has passed with it
still free, its row kept `gone`. Nothing that is not the pool's is taken,
renamed, freed or deleted (DB 239).
"""

import logging
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

from sqlalchemy import exists, select
from sqlalchemy.orm import Session

from app.agents.controller_environments import ControllerEnvironments
from app.agents.controller_shapes import ControllerEnvironment
from app.agents.environment_answers import GONE, LEAVING, EnvironmentAnswer
from app.agents.environment_rows import as_it_is, write
from app.agents.environment_service import (
    ClaimedStart,
    EnvironmentService,
    end_claim,
    lock_environment,
    try_lock_environment,
)
from app.agents.lease_rows import give
from app.agents.lease_rules import awaited, free, is_free, take_order, takeable
from app.agents.models import Environment
from app.database import scoped_session
from app.services.controller_problems import ControllerProblem, ControllerProblemType
from app.services.supervisor import Supervisor

if TYPE_CHECKING:
    from app.services.container import ServiceContainer

logger = logging.getLogger(__name__)

DELETE_TIMER = "environment-delete"


class EnvironmentPool:
    """Creates, takes, names and deletes the pool's environments, and runs the
    delete timer."""

    def __init__(
        self,
        container: "ServiceContainer",
        supervisor: Supervisor,
        environment_service: EnvironmentService,
        delete_after_seconds: float,
    ) -> None:
        """Register the delete timer, the reconcile its tick.

        Args:
            container: Gives the timer and the name their database sessions,
                and the client
            supervisor: Runs the timer on its tick
            environment_service: Creates the pool's, for the claim's use,
                and records their rows
            delete_after_seconds: How long an environment of the pool stands
                free before the delete timer deletes it
        """
        self._container = container
        self._environments = environment_service
        self._delete_after = timedelta(seconds=delete_after_seconds)
        supervisor.register_timer(
            DELETE_TIMER, self.run_delete_timer, needs_controller=True
        )

    def create(
        self, repo: str, slug: str | None, lease_id: uuid.UUID
    ) -> ControllerEnvironment:
        """Create an environment of the pool from `repo`, `owner/Name`, for the
        lease `lease_id`, whose take found none, as the
        core's create makes it for the claim's use (`EnvironmentService.create`,
        `ClaimedStart`): named `slug`, or on a `409 name-conflict` the first of
        `slug-2`, `slug-3`, … the fleet does not hold, KubeCoder's names being
        unique across it; with no slug, it has no name.

        Raises:
            ControllerProblem: The controller refused it: `409
                admission-blocked` at the node's cap, `403
                namespace-not-whitelisted`, `422 validation-error`
            ControllerUnreachable: The controller did not answer
            ExternalServiceException: The controller failed otherwise
        """
        use = ClaimedStart(self._environments, creating_for=lease_id)
        if slug is None:
            return self._environments.create(repo, None, use)
        return _labelled(slug, lambda name: self._environments.create(repo, name, use))

    def record_created(
        self, db: Session, created: ControllerEnvironment, repo: str
    ) -> EnvironmentAnswer:
        """The row of the environment the pool's create made from `repo`, in
        the caller's transaction, and how it stands
        (`EnvironmentService.record_created`). It is free until the caller gives
        it to its lease there (`give`)."""
        answer = self._environments.record_created(db, created, repo, pooled=True)
        logger.info("Created environment %s from %s, pool", created.env_id, repo)
        return answer

    def give(self, db: Session, env_id: str, lease_id: uuid.UUID) -> bool:
        """Give the lease the environment that was created for it, in the
        caller's transaction, which made its row, and say whether Agents has the
        lease."""
        return give(db, lease_id, lock_environment(db, env_id))

    def take(self, db: Session, repo: str, lease_id: uuid.UUID) -> Environment | None:
        """A free environment of the pool created from `repo`, given to the lease
        `lease_id` in the caller's transaction, which commits it before any
        controller call: the first in the take's order (`take_order`), its row
        locked, its claim cleared, so that its rows say its bring-up is still to
        make, and its delete deadline with it. One in `error`, `provisioning` or `starting`,
        or running outside Pilot's claim, is passed over, and a row another
        transaction holds skipped. None when no environment is left to take.

        Each candidate's freedom is read again once its row is locked, in a
        statement of its own, so of two starts the later sees the earlier's
        lease there.
        """
        candidates = db.scalars(
            select(Environment.id).where(*takeable(repo)).order_by(*take_order())
        ).all()
        for env_id in candidates:
            row = try_lock_environment(db, env_id)
            if row is None or not db.scalar(
                select(exists().where(Environment.id == env_id, *takeable(repo)))
            ):
                continue
            end_claim(row)
            row.delete_due_at = None
            # The caller had Agents' answer to a list with the lease.
            assert give(db, lease_id, row)
            return row
        return None

    def retake(self, db: Session, env_id: str) -> bool:
        """The environment of the pool a work item's fresh start runs in again
        (review B1), taken back in the caller's transaction as `take` takes a
        free one: its row locked, its claim cleared, so that its rows say its
        stop and its reset are still to make (review B3). False, with nothing
        changed, when it is gone or deleting: the start lets it go."""
        row = lock_environment(db, env_id)
        if row.last_state in LEAVING:
            return False
        end_claim(row)
        db.flush()
        return True

    def reclaim(self, db: Session, env_id: str) -> None:
        """Under the row's lock, claim an environment of the pool that has no
        claim, its pod unknown, for a start that ends there before its reset:
        the take or a fresh Resume cleared its claim, and the shutdown timer
        then stops it once no lease keeps it running, whatever its bring-up
        came to, every pod of Pilot's own being Pilot's (§13.5). Any other is
        left as it is."""
        row = lock_environment(db, env_id)
        if row.pooled and row.server_started_at is None:
            row.server_started_at = datetime.now(UTC)
            db.flush()

    def name(self, env_id: str, slug: str | None) -> EnvironmentAnswer:
        """Rename the environment `slug`, or on a `409 name-conflict` the
        first of `slug-2`, `slug-3`, … the fleet does not hold, as the create
        names one (§13.5): at every take, after its commit; with no slug, its
        name is cleared. Its row's name is set from the answer.

        Returns:
            The environment as it now is, its name with it

        Raises:
            ControllerProblem: The controller refused it: `409 conflict` while
                it is deleting, `404` when it is gone
            ControllerUnreachable: The controller did not answer
            ExternalServiceException: The controller failed otherwise
        """
        client = self._client()
        renamed = (
            client.rename_environment(env_id, "")
            if slug is None
            else _labelled(slug, lambda name: client.rename_environment(env_id, name))
        )
        with scoped_session(self._container) as db:
            write(lock_environment(db, env_id), name=renamed.name or env_id)
        with scoped_session(self._container) as db:
            answer = as_it_is(db, env_id)
        assert answer is not None
        return answer

    def stop_untaken(self, env_id: str, lease_id: uuid.UUID) -> None:
        """Stop an environment the pool created for a start that moved on
        before taking it, its claim ended: free, it holds no node slot. Free
        from its row's commit, another start may have taken it first: under
        its row's lock, one no longer free is left to that start, and one that
        another lease than the start's, `lease_id`, will get once it runs
        (`awaited`) is left up, its claim standing for the shutdown timer. The
        start's own can still be there, until the next list.

        Raises:
            ControllerUnreachable: The controller did not answer
            ExternalServiceException: The controller failed otherwise
        """
        with scoped_session(self._container) as db:
            row = lock_environment(db, env_id)
            if not free(db, row):
                logger.info("Environment %s was taken before its stop", env_id)
                return
            if awaited(db, row, {lease_id}):
                logger.info("Environment %s is left up for a waiting start", env_id)
                return
            self._client().stop_environment(env_id)
            end_claim(row)
        logger.info("Stopped environment %s, which no Session took", env_id)

    def run_delete_timer(self, db: Session) -> None:
        """The delete timer's tick, and its reconcile (§13.5; DB 242).

        Deletes every environment of the pool whose `delete_due_at` has passed
        while it is still free, whatever its state, and keeps its row,
        `last_state` gone, its claim ended; one no longer free loses its
        deadline. Then every free environment of the pool with no deadline —
        one that has become free since the last tick — has its name cleared
        and its deadline set to now plus ENVIRONMENT_DELETE_AFTER_SECONDS.
        Each environment's action is a transaction of its own, under the row's
        lock: a row another transaction holds is skipped.
        """
        now = datetime.now(UTC)
        overdue = db.scalars(
            select(Environment.id)
            .where(Environment.delete_due_at <= now)
            .order_by(Environment.delete_due_at, Environment.id)
        ).all()
        for env_id in overdue:
            self._delete_if_overdue(db, env_id, now)
            db.commit()

        freed = db.scalars(
            select(Environment.id)
            .where(Environment.delete_due_at.is_(None), *is_free())
            .order_by(Environment.id)
        ).all()
        for env_id in freed:
            row = try_lock_environment(db, env_id)
            if row is not None and row.delete_due_at is None and free(db, row):
                self._release(row)
            db.commit()

    def _delete_if_overdue(self, db: Session, env_id: str, now: datetime) -> None:
        row = try_lock_environment(db, env_id)
        if row is None or row.delete_due_at is None or row.delete_due_at > now:
            return
        due = row.delete_due_at
        if free(db, row):
            self._client().delete_environment(env_id)
            write(row, last_state=GONE)
            end_claim(row)
            logger.info("Deleted environment %s, due %s", env_id, due.isoformat())
        else:
            logger.info(
                "Environment %s is no longer free: its delete, due %s, is cleared",
                env_id,
                due.isoformat(),
            )
        row.delete_due_at = None

    def _release(self, row: Environment) -> None:
        """A free environment of the pool unnamed at the controller, and its
        delete deadline set; one the controller no longer has is gone."""
        try:
            renamed = self._client().rename_environment(row.id, "")
        except ControllerProblem as problem:
            if problem.problem_type is not ControllerProblemType.NOT_FOUND:
                raise
            write(row, last_state=GONE)
            logger.info("Environment %s is gone: it has no delete to arm", row.id)
            return
        write(row, name=renamed.name or row.id)
        row.delete_due_at = datetime.now(UTC) + self._delete_after
        logger.info(
            "Environment %s is free: its name cleared, its delete due %s",
            row.id,
            row.delete_due_at.isoformat(),
        )

    def _client(self) -> ControllerEnvironments:
        client: ControllerEnvironments = self._container.controller_environments()
        return client


def is_pooled(db: Session, env_id: str) -> bool:
    """Whether the environment is the pool's."""
    return bool(db.scalar(select(Environment.pooled).where(Environment.id == env_id)))


def awaits_reset(db: Session, env_id: str) -> bool:
    """Whether the environment is the pool's with no claim, as a take or a fresh
    Resume leaves it: its rename, its stop and its reset are still to make."""
    return bool(
        db.scalar(
            select(Environment.pooled).where(
                Environment.id == env_id, Environment.server_started_at.is_(None)
            )
        )
    )


def _labelled(
    slug: str, call: Callable[[str], ControllerEnvironment]
) -> ControllerEnvironment:
    """`call` with the name `slug`, then `slug-2`, `slug-3`, … while the
    controller answers `409 name-conflict`, KubeCoder's names being unique
    across the fleet."""
    suffix = 1
    while True:
        name = slug if suffix == 1 else f"{slug}-{suffix}"
        try:
            return call(name)
        except ControllerProblem as problem:
            if problem.problem_type is not ControllerProblemType.NAME_CONFLICT:
                raise
            logger.info("The fleet holds the name %s already", name)
        suffix += 1
