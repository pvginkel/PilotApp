"""The fixtures the fleet consumer's tests share."""

from collections.abc import Generator

import pytest
from flask import Flask

from app.services.fleet_consumer import FleetConsumer, FleetListener
from app.utils.lifecycle_coordinator import LifecycleCoordinator
from tests.services.fleet_consumer.support import Consume, _connected
from tests.support.supervisor import LogWaiter, Supervise, listening, wait_until

CONSUMER_LOGGER = "app.services.fleet_consumer"
SUPERVISOR_LOGGER = "app.services.supervisor"
USAGE_LOGGER = "app.services.usage_service"


@pytest.fixture
def fleet_log() -> Generator[LogWaiter]:
    with listening(CONSUMER_LOGGER, SUPERVISOR_LOGGER, USAGE_LOGGER) as waiter:
        yield waiter


@pytest.fixture
def consume(committed_app: Flask, supervise: Supervise) -> Consume:
    """Starts a fleet consumer on ``committed_app`` as STARTUP does, and waits
    until it has applied its first list."""

    def start(
        *,
        backoff: tuple[float, float] = (0.05, 0.2),
        listeners: tuple[FleetListener, ...] = (),
    ) -> tuple[FleetConsumer, LifecycleCoordinator]:
        supervisor, coordinator = supervise(committed_app.container, backoff=backoff)
        consumer = FleetConsumer(
            container=committed_app.container,
            supervisor=supervisor,
            controller_outage=committed_app.container.controller_outage(),
        )
        for listener in listeners:
            consumer.subscribe(listener)
        coordinator.fire_startup()
        wait_until(_connected, "connected")
        return consumer, coordinator

    return start
