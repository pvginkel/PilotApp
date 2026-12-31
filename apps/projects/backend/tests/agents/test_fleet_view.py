"""The fleet as the browser reads it (F176.3, F177.12; F88 as changed): read
once, then each change told to every person's connections as
`fleet_changed`, and kept as Pilot last read it while the controller does not
answer. Each test runs it on the fleet consumer as the supervisor does, on a
database of its own, against the fake controller.

The event's shape is a surface, the browser's (the root's `docs/change-discipline.md`):
`test_the_first_list_tells_every_person_the_whole_fleet` pins it whole."""

import json
from collections.abc import Callable, Generator
from datetime import UTC, datetime
from queue import Empty
from typing import Any

import pytest
from flask import Flask

from app.agents.fleet_consumer import FLEET_STREAM_CONNECTED
from app.agents.fleet_view import EVENT_NAME, FleetView
from app.database import scoped_session
from app.services.container import ServiceContainer
from app.services.sse_connection_manager import SSEConnection
from app.utils.lifecycle_coordinator import LifecycleCoordinator
from tests.support.environments import fleet_consumer
from tests.support.fake_controller import ControllerClient, ServedFakeController
from tests.support.people import put_person
from tests.support.supervisor import (
    WAIT_SECONDS,
    LogWaiter,
    Supervise,
    listening,
    metric_value,
    wait_until,
)

VIEW_LOGGER = "app.agents.fleet_view"
CONSUMER_LOGGER = "app.agents.fleet_consumer"

RECORDED = datetime(2026, 12, 9, 14, 2, tzinfo=UTC)

type View = Callable[..., tuple[FleetView, LifecycleCoordinator]]


def _frames(connection: SSEConnection) -> list[dict[str, Any]]:
    queued = []
    while True:
        try:
            frame = connection.next_frame(timeout=0)
        except Empty:
            return queued
        assert frame is not None
        queued.append(json.loads(frame.removeprefix("data: ")))


def _next(connection: SSEConnection) -> dict[str, Any]:
    """The connection's next frame, which the consumer's loop sends."""
    frame = connection.next_frame(timeout=WAIT_SECONDS)
    assert frame is not None
    parsed: dict[str, Any] = json.loads(frame.removeprefix("data: "))
    return parsed


def _environment(env_id: str, **fields: Any) -> dict[str, Any]:
    """An environment as the browser reads it, the fake's defaults for one
    stopped of `example/Example` with what `fields` changes."""
    return {
        "env_id": env_id,
        "name": None,
        "repo": "example/Example",
        "ref": "main",
        "profile": "default",
        "managed_by": None,
        "status": "stopped",
        "mode": "normal",
        "status_reason": None,
        "issues": [],
        "setup": None,
        "ports": [],
        "services": [],
        "editor": {"state": "none", "opens": None},
    } | fields


def _changed(
    environments: list[dict[str, Any]], left: list[str] | None = None
) -> dict[str, Any]:
    return {
        "type": EVENT_NAME,
        "payload": {"environments": environments, "left": left or []},
    }


@pytest.fixture
def view(committed_app: Flask, supervise: Supervise) -> View:
    """Starts a fleet consumer and its view on ``committed_app`` as STARTUP
    does, and waits until the consumer has applied its first list."""

    def start(
        *, backoff: tuple[float, float] = (0.05, 0.2)
    ) -> tuple[FleetView, LifecycleCoordinator]:
        container: ServiceContainer = committed_app.container
        supervisor, coordinator = supervise(container, backoff=backoff)
        consumer = fleet_consumer(container, supervisor)
        fleet_view = FleetView(
            container=container,
            fleet_consumer=consumer,
        )
        coordinator.fire_startup()
        wait_until(lambda: metric_value(FLEET_STREAM_CONNECTED) == 1, "connected")
        return fleet_view, coordinator

    return start


@pytest.fixture
def connections(committed_app: Flask) -> Generator[list[SSEConnection]]:
    """Ada's connection, then one of a subject no person has."""
    container: ServiceContainer = committed_app.container
    manager = container.sse_connection_manager()
    with scoped_session(container):
        subject = put_person(container, "ada", "Ada Example").subject
    assert subject is not None
    opened = [
        manager.on_connect("ada-1", subject),
        manager.on_connect("newcomer-1", "subject-newcomer"),
    ]
    yield opened
    for connection in opened:
        manager.on_disconnect(connection)


@pytest.fixture
def ada(connections: list[SSEConnection]) -> SSEConnection:
    return connections[0]


@pytest.fixture
def view_log() -> Generator[LogWaiter]:
    with listening(VIEW_LOGGER, CONSUMER_LOGGER) as waiter:
        yield waiter


@pytest.mark.usefixtures("committed_controller_client")
class TestFleetView:
    def test_before_its_first_list_it_has_read_nothing(
        self, committed_app: Flask, supervise: Supervise
    ) -> None:
        container: ServiceContainer = committed_app.container
        supervisor, _ = supervise(container)
        consumer = fleet_consumer(container, supervisor)
        fleet_view = FleetView(
            container=container,
            fleet_consumer=consumer,
        )

        fleet = fleet_view.fleet()

        assert (fleet.read, fleet.environments) == (False, [])

    def test_the_first_list_tells_every_person_the_whole_fleet(
        self,
        fake_controller: ServedFakeController,
        view: View,
        connections: list[SSEConnection],
    ) -> None:
        """The event's shape, pinned whole: every field the picker and the
        popup read, a row's tooltip's among them (F177.5)."""
        ada, newcomer = connections
        fake_controller.add_environment(
            "env-b", name="Ledger-1", repo="example/Ledger", managed_by="pilot"
        )
        fake_controller.add_environment(
            "env-a", name="RecipeBox-2", repo="example/RecipeBox", status="running"
        )
        fake_controller.set_reason("env-a", "Starting pod")
        fake_controller.add_issue(
            "env-a",
            {
                "severity": "warning",
                "title": "The worker is outdated",
                "detail": "Restart the environment to update it",
                "time": RECORDED,
            },
        )
        fake_controller.setup_steps(
            "env-a",
            [
                {"command": "uv sync", "status": "succeeded"},
                {
                    "command": "pnpm install",
                    "status": "failed",
                    "output_tail": "ERR_PNPM_FETCH_404",
                },
            ],
        )
        fake_controller.set_ports(
            "env-a",
            ports=[{"name": "frontend", "port": 3500, "url": "https://example.home"}],
            services=[{"name": "postgres", "exposed_ports": [{"port": 5432}]}],
        )

        fleet_view, _ = view()

        recipe_box = _environment(
            "env-a",
            name="RecipeBox-2",
            repo="example/RecipeBox",
            status="running",
            issues=[
                {
                    "severity": "warning",
                    "title": "The worker is outdated",
                    "detail": "Restart the environment to update it",
                    "time": "2026-12-09T14:02:00Z",
                }
            ],
            setup={
                "overall": "failed",
                "steps": [
                    {"command": "uv sync", "status": "succeeded", "output_tail": ""},
                    {
                        "command": "pnpm install",
                        "status": "failed",
                        "output_tail": "ERR_PNPM_FETCH_404",
                    },
                ],
            },
            ports=[{"name": "frontend", "port": 3500, "url": "https://example.home"}],
            services=[
                {"name": "postgres", "exposed_ports": [{"port": 5432, "url": None}]}
            ],
        )
        ledger = _environment(
            "env-b", name="Ledger-1", repo="example/Ledger", managed_by="pilot"
        )
        assert _next(ada) == _changed([recipe_box, ledger])
        assert _frames(newcomer) == []
        assert fleet_view.fleet().model_dump(mode="json") == {
            "read": True,
            "environments": [recipe_box, ledger],
        }

    def test_the_event_is_named_fleet_changed(self) -> None:
        """What the picker and the popup listen for."""
        assert EVENT_NAME == "fleet_changed"

    def test_a_first_list_with_nothing_tells_that_the_fleet_was_read(
        self, view: View, ada: SSEConnection
    ) -> None:
        """The popup's empty line waits on Pilot's first read (F177.3)."""
        fleet_view, _ = view()

        assert _next(ada) == _changed([])
        assert fleet_view.fleet().read is True

    def test_the_pages_read_again_at_a_change_of_nothing(
        self, view: View, ada: SSEConnection
    ) -> None:
        fleet_view, _ = view()
        assert _next(ada) == _changed([])

        fleet_view.read_again()

        assert _next(ada) == _changed([])

    def test_none_is_told_so_before_the_first_read(
        self, committed_app: Flask, supervise: Supervise, ada: SSEConnection
    ) -> None:
        """The popup takes such a change for Pilot's first read."""
        container: ServiceContainer = committed_app.container
        consumer = fleet_consumer(container, supervise(container)[0])
        fleet_view = FleetView(container=container, fleet_consumer=consumer)

        fleet_view.read_again()

        assert _frames(ada) == []

    def test_a_frame_tells_the_environment_it_changed(
        self, fake_controller: ServedFakeController, view: View, ada: SSEConnection
    ) -> None:
        fake_controller.add_environment("env-a", name="RecipeBox-2")
        fleet_view, _ = view()
        _next(ada)

        fake_controller.set_status("env-a", "starting")
        fake_controller.set_reason("env-a", "Starting pod")

        starting = _environment("env-a", name="RecipeBox-2", status="starting")
        assert _next(ada) == _changed([starting])
        assert _next(ada) == _changed([starting | {"status_reason": "Starting pod"}])
        assert fleet_view.fleet().environments[0].status_reason == "Starting pod"

    def test_a_frame_that_moves_nothing_the_browser_reads_tells_nothing(
        self,
        committed_controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        view: View,
        ada: SSEConnection,
    ) -> None:
        """KubeCoder's last use, the count's exemption and the editor's
        address are not shown; the rename after them is."""
        fake_controller.add_environment("env-a", status="running")
        fake_controller.set_editor("env-a", address="10.42.3.17:44558")
        view()
        _next(ada)

        fake_controller.last_use("env-a", in_use=True)
        fake_controller.set_exempt("env-a", True)
        fake_controller.set_editor("env-a", address="10.42.3.18:44558")
        committed_controller_client.environments.rename_environment(
            "env-a", "RecipeBox-2"
        )

        renamed = _environment(
            "env-a",
            name="RecipeBox-2",
            status="running",
            setup={"overall": "succeeded", "steps": []},
            editor={"state": "running", "opens": "/work/Example"},
        )
        assert _next(ada) == _changed([renamed])
        assert _frames(ada) == []

    def test_a_change_of_its_editor_is_told_without_its_address(
        self, fake_controller: ServedFakeController, view: View, ada: SSEConnection
    ) -> None:
        fake_controller.add_environment("env-a", status="running")
        fleet_view, _ = view()
        _next(ada)

        fake_controller.set_editor("env-a", "starting")
        fake_controller.set_editor(
            "env-a",
            address="10.42.3.17:44558",
            opens="/work/Example/Example.code-workspace",
        )

        running = _environment(
            "env-a", status="running", setup={"overall": "succeeded", "steps": []}
        )
        assert _next(ada) == _changed(
            [running | {"editor": {"state": "starting", "opens": None}}]
        )
        up = running | {
            "editor": {
                "state": "running",
                "opens": "/work/Example/Example.code-workspace",
            }
        }
        assert _next(ada) == _changed([up])
        assert fleet_view.fleet().model_dump(mode="json")["environments"] == [up]

    def test_one_created_comes_and_one_deleted_leaves(
        self, fake_controller: ServedFakeController, view: View, ada: SSEConnection
    ) -> None:
        fake_controller.add_environment("env-a")
        fleet_view, _ = view()
        _next(ada)

        fake_controller.add_environment("env-b", managed_by="pilot")
        fake_controller.remove_environment("env-a")

        assert _next(ada) == _changed([_environment("env-b", managed_by="pilot")])
        assert _next(ada) == _changed([], ["env-a"])
        assert [e.env_id for e in fleet_view.fleet().environments] == ["env-b"]

    def test_one_in_a_status_pilot_does_not_know_leaves_it(
        self, fake_controller: ServedFakeController, view: View, ada: SSEConnection
    ) -> None:
        fake_controller.add_environment("env-a")
        fleet_view, _ = view()
        _next(ada)

        fake_controller.serve_status("env-a", "hibernating")

        assert _next(ada) == _changed([], ["env-a"])
        assert fleet_view.fleet().environments == []

    def test_one_carrying_a_value_pilot_does_not_know_is_left_out_and_logged(
        self,
        fake_controller: ServedFakeController,
        view: View,
        ada: SSEConnection,
        view_log: LogWaiter,
    ) -> None:
        fake_controller.add_environment("env-a")
        fake_controller.add_environment("env-b")
        fleet_view, _ = view()
        _next(ada)

        fake_controller.set_mode("env-a", "salvage")

        assert _next(ada) == _changed([], ["env-a"])
        view_log.wait_for(
            r"(?s)Environment env-a carries what Pilot does not know, and the "
            r"browser's fleet leaves it out: .*\nmode\n.*'salvage'.*"
        )
        assert [e.env_id for e in fleet_view.fleet().environments] == ["env-b"]

    def test_one_whose_editors_state_pilot_does_not_know_is_left_out_until_it_does(
        self,
        fake_controller: ServedFakeController,
        view: View,
        ada: SSEConnection,
        view_log: LogWaiter,
    ) -> None:
        fake_controller.add_environment("env-a", status="running")
        fake_controller.add_environment("env-b")
        fleet_view, _ = view()
        _next(ada)

        fake_controller.set_editor("env-a", "updating")

        assert _next(ada) == _changed([], ["env-a"])
        view_log.wait_for(
            r"(?s)Environment env-a carries what Pilot does not know.*"
            r"\neditor\.state\n.*'updating'.*"
        )
        assert [e.env_id for e in fleet_view.fleet().environments] == ["env-b"]

        fake_controller.set_editor("env-a")

        (came,) = _next(ada)["payload"]["environments"]
        assert (came["env_id"], came["editor"]["state"]) == ("env-a", "running")

    def test_while_the_stream_is_down_it_keeps_the_fleet_as_last_read(
        self,
        fake_controller: ServedFakeController,
        view: View,
        ada: SSEConnection,
        committed_app: Flask,
    ) -> None:
        """F176.3: "while the controller does not answer, the rows as Pilot
        last read them"."""
        fake_controller.add_environment("env-a", status="running")
        fleet_view, _ = view(backoff=(5.0, 5.0))
        _next(ada)

        fake_controller.outage()
        wait_until(lambda: committed_app.container.controller_outage().holds, "down")

        assert [e.env_id for e in fleet_view.fleet().environments] == ["env-a"]
        assert fleet_view.fleet().read is True
        assert _frames(ada) == []

    def test_a_reconnects_list_tells_what_changed_and_left_meanwhile(
        self,
        fake_controller: ServedFakeController,
        view: View,
        ada: SSEConnection,
        view_log: LogWaiter,
    ) -> None:
        fake_controller.add_environment("env-a", status="running")
        fake_controller.add_environment("env-b")
        fake_controller.add_environment("env-c")
        fleet_view, _ = view(backoff=(0.5, 1.0))
        _next(ada)

        fake_controller.drop_streams()
        # Lost with the stream: only the reconnect's list brings them.
        fake_controller.set_status("env-a", "stopped")
        fake_controller.remove_environment("env-b")
        view_log.wait_for(r"Fleet stream connected; 2 environments listed")

        assert _next(ada) == _changed([_environment("env-a")], ["env-b"])
        assert [e.env_id for e in fleet_view.fleet().environments] == ["env-a", "env-c"]
