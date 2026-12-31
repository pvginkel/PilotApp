"""The helpers the pool's tests share."""

import uuid
from collections.abc import Callable
from datetime import timedelta

import pytest
from sqlalchemy.orm import Session

from app.agents import environment_pool
from app.agents.environment_pool import EnvironmentPool
from app.agents.environment_service import EnvironmentService
from app.agents.models import Environment
from app.database import scoped_session
from app.models import Project
from app.models.reference import SessionState
from app.services.container import ServiceContainer
from tests.support.environments import (
    DELETE_AFTER,
    ENV,
    REPO,
    STOP_AFTER,
    agent_session,
)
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
    taken = pool.take(db, REPO)
    return None if taken is None else taken.id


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


def _take_and_start(
    container: ServiceContainer, pool: EnvironmentPool, project_id: uuid.UUID
) -> uuid.UUID:
    """A start's take of ENV, its Session `starting` there, committed."""
    with scoped_session(container) as db:
        assert _taken(pool, db) == ENV
        return agent_session(
            db, db.get_one(Project, project_id), SessionState.STARTING
        ).id
