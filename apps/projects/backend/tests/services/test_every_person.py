"""The fan-out of an event that concerns every person, and of a project's,
which concerns every service user too (SSE-2): each names its users by their
subjects. The other events every person hears, `fleet_changed`,
`conditions_changed`, `usage_changed`, `standalone_chat_changed`,
`collection_changed` and `environment_start_ended`, are told without the service
users. Read off test connections' queues."""

import json
from collections.abc import Iterator
from queue import Empty

import pytest

from app.models import User
from app.services.container import ServiceContainer
from app.services.every_person import tell_every_person
from app.services.sse_connection_manager import SSEConnection, SSEConnectionManager
from tests.support.people import put_person

PAYLOAD = {"as_of": "2026-12-18T09:00:00Z"}


@pytest.fixture
def manager(container: ServiceContainer) -> SSEConnectionManager:
    return container.sse_connection_manager()


@pytest.fixture
def tabs(
    container: ServiceContainer,
    manager: SSEConnectionManager,
    person: User,
    service_user: User,
) -> Iterator[dict[str, SSEConnection]]:
    """A connection of two persons, of the service user, of a subject no user
    has and of none."""
    ben = put_person(container, "ben", "Ben Example")
    opened = {
        "ada": manager.on_connect("ada-1", person.subject),
        "ben": manager.on_connect("ben-1", ben.subject),
        "fleet": manager.on_connect("fleet-1", service_user.subject),
        "newcomer": manager.on_connect("newcomer-1", "subject-newcomer"),
        "unbound": manager.on_connect("unbound-1", None),
    }
    yield opened
    for connection in opened.values():
        manager.on_disconnect(connection)


def heard(connection: SSEConnection) -> list[str]:
    """The types of the events queued on the connection, in order."""
    types = []
    while True:
        try:
            frame = connection.next_frame(timeout=0)
        except Empty:
            return types
        assert frame is not None
        types.append(json.loads(frame.removeprefix("data: "))["type"])


class TestTellEveryPerson:
    def test_every_persons_connections_hear_it_and_no_one_elses(
        self,
        container: ServiceContainer,
        tabs: dict[str, SSEConnection],
    ) -> None:
        tell_every_person(
            container,
            PAYLOAD,
            "collection_changed",
            "collection",
            channel="projects/collection",
        )

        assert {name: heard(tab) for name, tab in tabs.items()} == {
            "ada": ["collection_changed"],
            "ben": ["collection_changed"],
            "fleet": [],
            "newcomer": [],
            "unbound": [],
        }

    def test_with_the_service_users_theirs_hear_it_too(
        self,
        container: ServiceContainer,
        tabs: dict[str, SSEConnection],
    ) -> None:
        tell_every_person(
            container,
            PAYLOAD,
            "project_changed",
            "project",
            channel="projects/projects",
            service_users=True,
        )

        assert {name: heard(tab) for name, tab in tabs.items()} == {
            "ada": ["project_changed"],
            "ben": ["project_changed"],
            "fleet": ["project_changed"],
            "newcomer": [],
            "unbound": [],
        }
