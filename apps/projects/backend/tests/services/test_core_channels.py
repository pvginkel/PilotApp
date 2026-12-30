"""The web socket to Core, a real one of the test's own: for how long it is open, and what the
app says of itself while it isn't. What goes on it is in `test_page_events.py`."""

import threading
from collections.abc import Iterator

import pytest
from flask import Flask

from app.services import health_service
from app.services.container import ServiceContainer
from app.services.core_channels import CoreChannels
from app.services.sse_connection_manager import Target
from app.utils.lifecycle_coordinator import LifecycleCoordinator, LifecycleEvent
from tests.support.clock import clock_by_hand
from tests.support.core import OwnCore
from tests.support.core_pages import SendingApp, page_of_core
from tests.support.supervisor import wait_until

CHANNEL = "projects/ledger"


@pytest.fixture
def sending(ample_checks: None, app_of_own_core: Flask) -> Iterator[SendingApp]:
    sending = SendingApp(app_of_own_core)
    yield sending
    if not sending.runs.is_shutting_down():
        sending.runs.shutdown()


def _holds_one() -> bool:
    return "core-channels" in {thread.name for thread in threading.enumerate()}


class TestWhileItIsntOpen:
    def test_the_app_has_a_problem_from_the_start_and_from_each_loss_and_goes_on(
        self, sending: SendingApp, own_core: OwnCore
    ) -> None:
        health = sending.container.health_service()
        assert sending.problems == {}
        with clock_by_hand(health_service) as move_on:
            sending.runs.fire_startup()
            assert "core_channels" in sending.problems
            wait_until(
                lambda: "Connection refused" in sending.problems["core_channels"],
                "a try",
            )
            assert health.seconds_without_trouble() is None
            sending.channels.send(CHANNEL, "written", {"line": 1})

            database = own_core.database()
            core = own_core.start(database)
            sending.wait_until_open()
            assert health.seconds_without_trouble() == 0
            move_on(720)
            assert health.seconds_without_trouble() == 720
            with page_of_core(core, CHANNEL) as page:
                sending.channels.send(CHANNEL, "written", {"line": 2})
                assert page.event()["payload"] == {"line": 2}

            own_core.stop()
            wait_until(lambda: sending.problems != {}, "a lost web socket")
            words = sending.problems["core_channels"]
            assert words.startswith("The web socket to Core is not open: ")
            assert health.seconds_without_trouble() is None
            sending.channels.send(CHANNEL, "written", {"line": 3})

            core = own_core.start(database)
            sending.wait_until_open()
            assert health.seconds_without_trouble() == 0
            with page_of_core(core, CHANNEL) as page:
                sending.channels.send(CHANNEL, "written", {"line": 4})
                assert page.event() == {
                    "type": "written",
                    "payload": {"line": 4},
                    "channel": CHANNEL,
                }


class TestTheEndOfTheApp:
    def test_what_is_said_until_all_else_has_ended_still_goes_out(
        self, sending: SendingApp, own_core: OwnCore
    ) -> None:
        def a_job_stops(_: float) -> bool:
            sending.channels.send(CHANNEL, "written", {"by": "a job"})
            return True

        def a_service_ends(event: LifecycleEvent) -> None:
            if event is LifecycleEvent.SHUTDOWN:
                sending.channels.send(CHANNEL, "written", {"by": "a service"})

        # Both are asked behind the web socket's own holder, as whatever is built after it.
        sending.runs.register_shutdown_waiter("a job", a_job_stops)
        sending.runs.register_lifecycle_notification(a_service_ends)
        sending.runs.fire_startup()
        core = own_core.start(own_core.database())
        sending.wait_until_open()

        with page_of_core(core, CHANNEL) as page:
            sending.runs.shutdown()

            said = [event["payload"]["by"] for event in page.events(2)]
        assert said == ["a job", "a service"]
        assert not _holds_one()
        assert "core_channels" not in sending.container.health_service()._problems


class TestWhereThereIsNone:
    def test_a_command_opens_none_and_has_no_problem(
        self, ample_checks: None, app_of_own_core: Flask, own_core: OwnCore
    ) -> None:
        """An app as the CLI makes it, which fires no STARTUP."""
        container = app_of_own_core.container  # type: ignore[attr-defined]
        own_core.start(own_core.database())

        container.page_events().send(
            [Target.subject("subject-ada")], {}, "written", "test", channel=CHANNEL
        )

        assert not _holds_one()
        assert container.health_service().seconds_without_trouble() is not None

    def test_without_a_core_the_app_is_the_same_as_ever(
        self, container: ServiceContainer
    ) -> None:
        runs = LifecycleCoordinator(graceful_shutdown_timeout=20)
        health = container.health_service()
        channels = CoreChannels(container.core_service(), health, runs)

        runs.fire_startup()
        channels.send(CHANNEL, "written", {"line": 1})

        assert not _holds_one()
        assert "core_channels" not in health._problems
        runs.shutdown()
