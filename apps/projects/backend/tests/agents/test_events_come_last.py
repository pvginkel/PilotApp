"""An event of Agents' is the last thing that its transaction saves, and no call to
KubeCoder comes behind it: from an event's saving to the end of its transaction no other
event can be given to anybody."""

import re
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from flask import Flask
from sqlalchemy import event, func, select

from app.agents.controller_fleet_stream import GoneFrame, StateFrame
from app.agents.models import EVENTS, Environment
from app.database import scoped_session
from app.services.container import ServiceContainer
from tests.support.environments import (
    ENV,
    fleet_consumer,
    pool_environment,
    reported_environment,
)
from tests.support.fake_controller import ControllerClient, ServedFakeController
from tests.support.leases import leased, waiting_lease
from tests.support.supervisor import Supervise

_WRITES = re.compile(r"\b(INSERT\s+INTO|UPDATE|DELETE\s+FROM)\s+([\w.\"]+)", re.I)

EVENTS_TABLE = "agents.app_events"


class Watched:
    """What an app does, on any of its threads, between the saving of an event and the
    end of the event's transaction."""

    def __init__(self) -> None:
        self.behind_an_event: list[str] = []
        self.events = 0
        self._told: set[int] = set()

    def statement(self, _: Any, __: Any, statement: str, *___: Any) -> None:
        thread = threading.get_ident()
        for _verb, table in _WRITES.findall(statement):
            if table == EVENTS_TABLE:
                self.events += 1
                self._told.add(thread)
            elif thread in self._told and "FOR UPDATE" not in statement:
                self.behind_an_event.append(statement)

    def over(self, _: Any) -> None:
        self._told.discard(threading.get_ident())

    def called(self, what: str) -> None:
        if threading.get_ident() in self._told:
            self.behind_an_event.append(what)


@contextmanager
def _watched(container: ServiceContainer) -> Iterator[Watched]:
    watched = Watched()
    engine = container.engine()
    transport = container.controller_transport()
    made = transport.call

    def call(*args: Any, **kwargs: Any) -> Any:
        watched.called(f"KubeCoder: {args}")
        return made(*args, **kwargs)

    listeners = {
        "before_cursor_execute": watched.statement,
        "commit": watched.over,
        "rollback": watched.over,
    }
    for name, listener in listeners.items():
        event.listen(engine, name, listener)
    setattr(transport, "call", call)  # noqa: B010
    try:
        yield watched
    finally:
        delattr(transport, "call")
        for name, listener in listeners.items():
            event.remove(engine, name, listener)


def _a_list(container: ServiceContainer, supervise: Supervise) -> None:
    fleet = fleet_consumer(container, supervise(container)[0])
    fleet._apply_listing(container.controller_environments().list_environments())


def _a_frame(container: ServiceContainer, supervise: Supervise) -> None:
    fleet = fleet_consumer(container, supervise(container)[0])
    environment = container.controller_environments().get_environment(ENV)
    fleet._apply(StateFrame(environment=environment))


def _a_departure(container: ServiceContainer, supervise: Supervise) -> None:
    fleet_consumer(container, supervise(container)[0])._apply(GoneFrame(env_id=ENV))


def _a_rename(container: ServiceContainer, _: Supervise) -> None:
    container.environment_pool().name(ENV, "camp")


def _the_delete_timer(container: ServiceContainer, _: Supervise) -> None:
    with scoped_session(container) as db:
        container.environment_pool().run_delete_timer(db)


def _a_first_touch(container: ServiceContainer, _: Supervise) -> None:
    container.environment_copies().touch(ENV)


def _a_start_for_a_person(container: ServiceContainer, _: Supervise) -> None:
    container.environment_person_start().start(ENV).ended(timeout=30)


def _a_start_under_a_lease(container: ServiceContainer, _: Supervise) -> None:
    """In the environment that is free, or in one that is created."""
    with scoped_session(container) as db:
        lease_id = waiting_lease(db).id
    agents = container.agents()
    given = agents.give_environment(lease_id, afresh_for="1.0.0").answer
    agents.bring_up_environment(given.environment.id, lease_id, afresh_for="1.0.0")


def _a_create_for_a_holder(container: ServiceContainer, _: Supervise) -> None:
    with scoped_session(container) as db:
        lease_id = leased(db, None).id
    agents = container.agents()
    env_id = agents.create_for_holder(
        lease_id, "example/Example", "shed"
    ).environment.id
    agents.wait_until_up(env_id)


def _a_stop_for_a_holder(container: ServiceContainer, _: Supervise) -> None:
    """Of one that Agents has none of yet."""
    container.agents().stop_for_holder(ENV)


@pytest.mark.parametrize(
    ("does", "there_is"),
    [
        (_a_list, None),
        (_a_frame, None),
        (_a_departure, "reported"),
        (_a_rename, "pooled"),
        (_the_delete_timer, "pooled"),
        (_the_delete_timer, "overdue"),
        (_a_first_touch, None),
        (_a_start_for_a_person, None),
        (_a_start_under_a_lease, "pooled"),
        (_a_start_under_a_lease, None),
        (_a_create_for_a_holder, None),
        (_a_stop_for_a_holder, None),
    ],
    ids=[
        "a-list",
        "a-frame",
        "a-departure",
        "a-rename",
        "a-release",
        "a-delete",
        "a-first-touch",
        "a-start-for-a-person",
        "a-take",
        "a-create",
        "a-create-for-a-holder",
        "a-stop-for-a-holder",
    ],
)
def test_nothing_is_saved_and_nothing_asked_behind_an_event(
    committed_app: Flask,
    committed_controller_client: ControllerClient,
    fake_controller: ServedFakeController,
    supervise: Supervise,
    does: Callable[[ServiceContainer, Supervise], None],
    there_is: str | None,
) -> None:
    container: ServiceContainer = committed_app.container
    fake_controller.add_environment(ENV, name="old", status="running")
    with scoped_session(container) as db:
        if there_is == "reported":
            reported_environment(db)
        elif there_is is not None:
            due = datetime.now(UTC) - timedelta(minutes=1)
            row = pool_environment(
                db, delete_due=due if there_is == "overdue" else None
            )
            row.name = "old"

    with _watched(container) as watched:
        does(container, supervise)

    assert watched.events == 1
    assert watched.behind_an_event == []
    with scoped_session(container) as db:
        assert db.scalar(select(func.count()).select_from(EVENTS.table)) == 1
        assert db.scalar(select(func.count()).select_from(Environment)) >= 1
