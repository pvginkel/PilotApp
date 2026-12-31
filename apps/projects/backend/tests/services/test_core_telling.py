"""This app tells Core how it is, the real one, by its own client. What is told is the
health service's count, whose clock these tests move on. What Core does with it is in
`test_core_following.py`, and in Core's own suite."""

import threading
from collections.abc import Callable, Iterator

import pytest
from flask import Flask
from pilot_core_client.apps import AppToldSchema

from app.services import core_telling, health_service
from app.services.container import ServiceContainer
from app.services.controller_outage import ControllerOutage
from app.services.controller_transport import ControllerTransport
from app.services.core_service import CoreService
from app.services.core_telling import CoreTelling
from app.services.health_service import CheckResult, CheckStatus, HealthService
from app.services.walk_service import register_collector_check
from tests.support.clock import clock_by_hand
from tests.support.core import (
    APPS_CLIENT_ID,
    SERVICES_SECRET,
    RunningCore,
    a_port_where_nobody_answers,
)
from tests.support.fake_controller import (
    ServedFakeController,
)
from tests.support.supervisor import WAIT_SECONDS, Supervise, listening, wait_until

type MoveOn = Callable[[float], None]


@pytest.fixture
def container(oidc_app: Flask) -> ServiceContainer:
    """Of the app as it signs in to the process's Core."""
    container: ServiceContainer = oidc_app.container
    return container


@pytest.fixture
def health(container: ServiceContainer) -> HealthService:
    service: HealthService = container.health_service()
    return service


@pytest.fixture
def move_on(health: HealthService) -> Iterator[MoveOn]:
    """Moves the clock on by which the app is without trouble, from its start."""
    with clock_by_hand(health_service) as move_on:
        health.report_problem("the start", "it is just now")
        health.end_problem("the start")
        yield move_on


@pytest.fixture
def telling(container: ServiceContainer, move_on: MoveOn) -> CoreTelling:
    service: CoreTelling = container.core_telling()
    return service


def _told(core: RunningCore) -> AppToldSchema:
    told = core.told()
    assert told is not None
    return told


def test_it_tells_for_how_long_it_has_been_without_trouble(
    core: RunningCore, telling: CoreTelling, move_on: MoveOn
) -> None:
    move_on(720.9)

    telling.tell()

    before = _told(core)
    assert before.without_trouble_seconds == 720
    move_on(60)
    telling.tell()
    after = _told(core)
    assert after.without_trouble_seconds == 780
    assert before.at < after.at


def test_a_reported_problem_stops_it_and_its_end_starts_a_new_count(
    core: RunningCore, telling: CoreTelling, health: HealthService, move_on: MoveOn
) -> None:
    move_on(720)
    telling.tell()
    before = _told(core)

    health.report_problem("core_event", "it can't be handled")
    move_on(60)
    telling.tell()
    assert core.told() == before

    health.end_problem("core_event")
    move_on(60)
    telling.tell()
    assert _told(core).without_trouble_seconds == 60


@pytest.mark.parametrize("name", ["database", "controller", "collector", "core"])
def test_so_does_each_of_its_checks_that_fails(
    oidc_app: Flask,
    container: ServiceContainer,
    core: RunningCore,
    telling: CoreTelling,
    health: HealthService,
    fake_controller: ServedFakeController,
    name: str,
) -> None:
    ControllerTransport(fake_controller.url, "a-token", health, ControllerOutage())
    register_collector_check(container)

    def look() -> dict[str, object]:
        health.clear_cache()
        with oidc_app.app_context():
            body, _ = health.check_readyz()
        checks: dict[str, object] = body["checks"]
        return checks

    def answers(check: str, status: CheckStatus) -> None:
        health.register_check(
            check,
            lambda: CheckResult(status),
            critical=False,
            timeout=WAIT_SECONDS,
        )

    checks = look().keys()
    assert checks == {"database", "controller", "collector", "core"}
    for check in checks:
        answers(check, CheckStatus.OK)
    look()
    telling.tell()
    before = _told(core)

    answers(name, CheckStatus.ERROR)
    look()
    telling.tell()

    assert core.told() == before


def test_a_core_that_doesnt_take_it_is_a_line_in_the_log_and_no_trouble(
    core: RunningCore, supervise: Supervise, container: ServiceContainer
) -> None:
    supervisor, _ = supervise(container, controller_configured=False)
    health = container.health_service()
    with a_port_where_nobody_answers() as port:
        nowhere = f"http://127.0.0.1:{port}"
        for url, client, reason in (
            (nowhere, APPS_CLIENT_ID, ".*ConnectError.*"),
            (core.url, "not-this-app", "AUTHORIZATION_FAILED: Only projects itself.*"),
        ):
            core.add_service(client)
            service = CoreService(url, True, client, SERVICES_SECRET)
            telling = CoreTelling(supervisor, service, health)

            with listening(core_telling.__name__) as log:
                telling.tell()

            assert log.matching(f"Cannot tell Core how this app is: {reason}")
    assert health.seconds_without_trouble() is not None


def test_its_job_tells_once_a_minute_until_the_app_begins_to_stop(
    core: RunningCore, container: ServiceContainer, supervise: Supervise
) -> None:
    assert core_telling.EVERY_SECONDS == 60
    supervisor, runs = supervise(container, controller_configured=False)
    CoreTelling(
        supervisor, container.core_service(), container.health_service(), every=0.05
    )
    before = core.told()

    runs.fire_startup()

    wait_until(lambda: core.told() != before, "a telling")
    first = core.told()
    wait_until(lambda: core.told() != first, "another one")
    runs.shutdown()
    assert "job-core-telling" not in {each.name for each in threading.enumerate()}


def test_with_no_core_there_is_no_job(
    app: Flask, supervise: Supervise, container: ServiceContainer
) -> None:
    supervisor, runs = supervise(container, controller_configured=False)
    CoreTelling(supervisor, CoreService(None, True, "", ""), container.health_service())

    assert supervisor._jobs == {}
