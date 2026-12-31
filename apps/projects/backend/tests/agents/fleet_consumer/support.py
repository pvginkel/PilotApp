"""The helpers the fleet consumer's tests share."""

import threading
from collections.abc import Callable
from typing import Any

from sqlalchemy import select
from werkzeug.wrappers import Request, Response

from app.agents.controller_shapes import ControllerEnvironment
from app.agents.fleet_consumer import FLEET_STREAM_CONNECTED, FleetConsumer
from app.agents.models import Environment
from app.database import scoped_session
from app.services.container import ServiceContainer
from app.utils.lifecycle_coordinator import LifecycleCoordinator
from tests.support.fake_controller import ServedFakeController
from tests.support.supervisor import metric_value

type Consume = Callable[..., tuple[FleetConsumer, LifecycleCoordinator]]


def _connected() -> bool:
    return metric_value(FLEET_STREAM_CONNECTED) == 1


def _environment(env_id: str, name: str, **columns: Any) -> Environment:
    """An environment's row, of no pool."""
    return Environment(
        id=env_id, name=name, **{"exempt": False, "pooled": False} | columns
    )


def _add(container: ServiceContainer, *rows: Environment) -> None:
    with scoped_session(container) as db:
        db.add_all(rows)


def _columns(container: ServiceContainer, env_id: str) -> dict[str, Any] | None:
    """The environment's row as committed; None with no row."""
    with scoped_session(container) as db:
        row = db.scalars(select(Environment).where(Environment.id == env_id)).first()
        if row is None:
            return None
        return {
            "name": row.name,
            "repo": row.repo,
            "last_state": row.last_state,
            "last_seen_at": row.last_seen_at,
            "exempt": row.exempt,
            "server_started_at": row.server_started_at,
            "started_pod_at": row.started_pod_at,
            "stop_due_at": row.stop_due_at,
        }


def _column(container: ServiceContainer, env_id: str, column: str) -> Any:
    columns = _columns(container, env_id)
    assert columns is not None
    return columns[column]


class _Heard:
    """A listener that keeps what it hears: the ids, the status a frame
    gave, and the thread it heard it in."""

    def __init__(self) -> None:
        self.heard: list[tuple[Any, ...]] = []

    def listed(self, environments: list[ControllerEnvironment]) -> None:
        ids = [environment.env_id for environment in environments]
        self.heard.append(("listed", ids, threading.current_thread().name))

    def changed(self, env_id: str, environment: ControllerEnvironment | None) -> None:
        status = None if environment is None else environment.status
        self.heard.append(("changed", env_id, status, threading.current_thread().name))


class _ListHook(ServedFakeController):
    """The fake, running `during_list` once after it has read the list it
    answers."""

    def __init__(self) -> None:
        super().__init__(keepalive_seconds=0.2)
        self.during_list: Callable[[], None] | None = None

    def _list_environments(self, request: Request) -> Response:
        response = super()._list_environments(request)
        hook, self.during_list = self.during_list, None
        if hook is not None:
            hook()
        return response
