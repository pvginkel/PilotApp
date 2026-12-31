"""The helpers the environment service's tests share."""

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy.orm import Session

from app.agents.environment_service import EnvironmentService
from app.agents.models import Environment
from app.services.container import ServiceContainer
from app.services.fake_controller import FakeController
from tests.support.environments import ENV, STOP_AFTER, add_agents_environment

WAIT = "?wait=settled&waitMs=3600000"


OTHER = "env-b"


def _unnamed(db: Session, **columns: Any) -> Environment:
    """The row of an environment with no name, as a report of the controller's left it,
    with no claim but what `columns` gives it."""
    return add_agents_environment(
        db, ENV, ENV, last_seen_at=datetime.now(UTC), **columns
    )


def _armed_around(row: Environment | None, before: datetime) -> bool:
    assert row is not None and row.stop_due_at is not None
    return before + STOP_AFTER <= row.stop_due_at <= datetime.now(UTC) + STOP_AFTER


def _pod(fake: FakeController, env_id: str = ENV) -> datetime:
    """The `startedAt` of the environment's pod at the fake."""
    started_at = fake.environment(env_id).pod_started_at
    assert started_at is not None
    return started_at


def _service(
    container: ServiceContainer, stop_after: timedelta = STOP_AFTER
) -> EnvironmentService:
    return EnvironmentService(
        container=container,
        stop_after_seconds=stop_after.total_seconds(),
    )
