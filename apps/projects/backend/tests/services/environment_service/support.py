"""The helpers the environment service's tests share."""

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy.orm import Session

from app.models import Environment
from app.services.container import ServiceContainer
from app.services.environment_service import EnvironmentService
from app.services.fake_controller import FakeController
from tests.support.environments import ENV, STOP_AFTER

WAIT = "?wait=settled&waitMs=3600000"


OTHER = "env-b"


def _unreported(db: Session, **columns: Any) -> Environment:
    """An environment's row no report of the controller's has reached: named
    by its id and not exempt, as a transcript's publication writes one while
    the fleet stream gives none."""
    row = Environment(id=ENV, name=ENV, exempt=False, **columns)
    db.add(row)
    db.flush()
    return row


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
