"""The helpers the dashboard's tests share."""

from datetime import UTC, datetime, timedelta
from typing import Any

from dependency_injector import providers
from flask.testing import FlaskClient
from sqlalchemy.orm import Session as DbSession

from app.dashboard.bounds import Bounds
from app.services.container import ServiceContainer
from tests.support.dashboard import held

SAVED_AT = datetime(2026, 11, 20, 9, 30, tzinfo=UTC)


HOUR = timedelta(hours=1)


DAY = timedelta(days=1)


SETUP_ROOM = 2.0


"""The engine's timeout in a test of a read refused while every slot is
held: what the request does before its read waits for a slot, the
catalogue's reads among it, runs inside the timeout, and on a loaded pod it
can take a fraction of a second."""


IN_WORDS = "/api/projects/dashboard/words"


MASTER_DATA = "/api/projects/dashboard/master-data"


def _busy(
    client: FlaskClient,
    container: ServiceContainer,
    session: DbSession,
    path: str,
    state: str,
) -> Any:
    """The answer to a read while every slot of the engine's is held."""
    bounds = Bounds(timeout_seconds=SETUP_ROOM, at_once=2, pool=5)
    with (
        container.dashboard_bounds.override(providers.Object(bounds)),
        held(bounds, session),
    ):
        return client.get(path, query_string={"state": state})
