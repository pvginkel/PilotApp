"""The helpers the pool's tests share."""

from collections.abc import Callable
from datetime import timedelta

import pytest
from sqlalchemy.orm import Session

from app.agents import environment_pool
from app.agents.environment_pool import EnvironmentPool
from app.agents.environment_service import EnvironmentService
from app.agents.models import Environment
from app.database import scoped_session
from app.services.container import ServiceContainer
from tests.support.environments import (
    DELETE_AFTER,
    ENV,
    REPO,
    STOP_AFTER,
)
from tests.support.leases import leases, send_leases, waiting_lease
from tests.support.supervisor import Supervise


def _services(
    container: ServiceContainer,
    supervise: Supervise,
    stop_after: timedelta = STOP_AFTER,
) -> tuple[EnvironmentService, EnvironmentPool]:
    """The core and the pool on a supervisor of their own."""
    supervisor = supervise(container)[0]
    environments = EnvironmentService(
        container=container,
        stop_after_seconds=stop_after.total_seconds(),
    )
    return environments, EnvironmentPool(
        container=container,
        supervisor=supervisor,
        environment_service=environments,
        delete_after_seconds=DELETE_AFTER.total_seconds(),
    )


_READS = ["awaiting", "published", "failed"]


def _taken(pool: EnvironmentPool, db: Session) -> str | None:
    """The environment that a lease with none yet got."""
    lease = waiting_lease(db)
    taken = pool.take(db, REPO, lease.id)
    assert lease.environment_id == (None if taken is None else taken.id)
    return lease.environment_id


def _taken_behind_a_list(pool: EnvironmentPool, db: Session) -> str | None:
    """`_taken`, once Agents has the leases as the record is now."""
    send_leases(pool._container)
    return _taken(pool, db)


def _before_the_next_lock(
    monkeypatch: pytest.MonkeyPatch, run: Callable[[], None]
) -> None:
    """Run `run` once just before the next Environment row lock that skips a
    locked row, after the caller read the row it is about to lock. `run` shares
    the caller's Session, `container.db_session` being context-local, and a
    `scoped_session` in it commits that Session on its exit: the lock and its
    re-read then run in a new transaction, which sees what `run` wrote."""
    try_lock = environment_pool.try_lock_environment
    pending = [run]

    def hooked(db: Session, env_id: str) -> Environment | None:
        if pending:
            pending.pop()()
        return try_lock(db, env_id)

    monkeypatch.setattr(environment_pool, "try_lock_environment", hooked)


def _take_first(container: ServiceContainer, pool: EnvironmentPool) -> None:
    """Another start's take of ENV, committed."""
    with scoped_session(container) as db:
        assert _taken(pool, db) == ENV


def _env_ids_with_a_lease(container: ServiceContainer) -> list[str]:
    """The environment of each lease that is on one, for a test on real commits."""
    with scoped_session(container) as db:
        return [lease.environment_id for lease in leases(db) if lease.environment_id]
