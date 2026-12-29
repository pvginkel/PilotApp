"""Core tells how it is itself, as every app does, while nothing is wrong with it."""

import logging
import time
from collections.abc import Callable, Iterator

import pytest
from pilot_core_client.apps import AppToldSchema

from app.database import scoped_session
from app.services import core_telling, health_service
from app.services.core_telling import CoreTelling
from app.services.health_service import CheckResult, CheckStatus, HealthService
from tests.support.clock import clock_by_hand
from tests.support.signing_core import SigningCore


@pytest.fixture
def health(committed_core: SigningCore) -> HealthService:
    service: HealthService = committed_core.container.health_service()
    return service


@pytest.fixture
def move_on(health: HealthService) -> Iterator[Callable[[float], None]]:
    """Moves the clock on by which Core is without trouble, from its start."""
    with clock_by_hand(health_service) as move_on:
        health.report_problem("the start", "it is just now")
        health.end_problem("the start")
        yield move_on


@pytest.fixture
def make(committed_core: SigningCore) -> Callable[..., CoreTelling]:
    container = committed_core.container
    return lambda **other: CoreTelling(
        container,
        container.health_service(),
        container.lifecycle_coordinator(),
        **other,
    )


def _told(core: SigningCore) -> AppToldSchema | None:
    with scoped_session(core.container):
        own, _ = core.container.apps_service().apps()
    assert own.name == "core"
    told: AppToldSchema | None = own.told
    return told


def _wait_until(condition: Callable[[], bool]) -> None:
    deadline = time.perf_counter() + 30
    while not condition():
        assert time.perf_counter() < deadline
        time.sleep(0.01)


def test_it_tells_for_how_long_it_has_been_without_trouble(
    committed_core: SigningCore,
    make: Callable[..., CoreTelling],
    move_on: Callable[[float], None],
) -> None:
    move_on(720.9)

    make().tell()

    told = _told(committed_core)
    assert told is not None and told.without_trouble_seconds == 720


def test_it_tells_nothing_while_a_part_of_it_has_a_problem(
    committed_core: SigningCore,
    health: HealthService,
    make: Callable[..., CoreTelling],
    move_on: Callable[[float], None],
) -> None:
    telling = make()
    move_on(720)
    telling.tell()
    before = _told(committed_core)

    health.report_problem("a part", "it is broken")
    telling.tell()
    assert _told(committed_core) == before

    health.end_problem("a part")
    telling.tell()
    after = _told(committed_core)
    assert before is not None and after is not None
    assert before.at < after.at
    assert after.without_trouble_seconds == 0


@pytest.mark.parametrize("name", ["database", "keycloak"])
def test_nor_while_one_of_its_checks_fails(
    committed_core: SigningCore,
    health: HealthService,
    make: Callable[..., CoreTelling],
    name: str,
) -> None:
    def look() -> dict[str, object]:
        with committed_core.app.app_context():
            body, _ = health.check_readyz()
        checks: dict[str, object] = body["checks"]
        return checks

    # What Core stands on, the whole of it.
    assert look().keys() == {"database", "keycloak"}
    health.register_check(
        name, lambda: CheckResult(CheckStatus.ERROR, "it is down"), critical=False
    )
    look()

    make().tell()

    assert _told(committed_core) is None


def test_from_its_start_it_tells_once_a_minute_until_core_begins_to_stop(
    committed_core: SigningCore,
    make: Callable[..., CoreTelling],
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert core_telling.EVERY_SECONDS == 60
    telling = make(every=0.01)
    tell = telling.tell
    fails = [ConnectionError("the database is away")]

    def fail_at_first() -> None:
        if fails:
            raise fails.pop()
        tell()

    monkeypatch.setattr(telling, "tell", fail_at_first)
    with caplog.at_level(logging.ERROR, core_telling.__name__):
        telling.start()
        _wait_until(lambda: _told(committed_core) is not None)
    first = _told(committed_core)
    _wait_until(lambda: _told(committed_core) != first)
    assert "Cannot keep how Core is" in caplog.text

    coordinator = committed_core.container.lifecycle_coordinator()
    ended_as_core_began_to_stop = []

    def wait_for_it(remaining: float) -> bool:
        telling._thread.join(10)
        ended_as_core_began_to_stop.append(not telling._thread.is_alive())
        return True

    coordinator.register_shutdown_waiter("the test", wait_for_it)
    coordinator.shutdown()

    assert ended_as_core_began_to_stop == [True]
