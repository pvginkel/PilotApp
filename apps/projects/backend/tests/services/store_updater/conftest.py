"""The fixtures the store updater's tests share."""

from collections.abc import Iterator

import pytest
from flask import Flask
from sqlalchemy.orm import Session as DbSession

from app.models import Project
from app.services.container import ServiceContainer
from app.services.store_updater import StoreUpdater
from tests.services.store_updater.support import (
    START_LOGGER,
    UPDATER_LOGGER,
    _built,
    _fleet,
    _person,
    _project,
)
from tests.support.fake_controller import ServedFakeController, client_of
from tests.support.supervisor import LogWaiter, Supervise, listening


@pytest.fixture
def fake(container: ServiceContainer) -> Iterator[ServedFakeController]:
    served = ServedFakeController(keepalive_seconds=0.2)
    client_of(container, served)
    _fleet(served)
    try:
        yield served
    finally:
        served.close()


@pytest.fixture
def updater(
    container: ServiceContainer, fake: ServedFakeController, supervise: Supervise
) -> StoreUpdater:
    """The update on the test's session, its turn wait 0.1 s; no loop of its
    ever runs."""
    return _built(container, supervise, turn_wait=0.1)[0]


@pytest.fixture
def camp(session: DbSession) -> Project:
    return _project(session, _person(session), "camp")


@pytest.fixture
def committed_fake(committed_app: Flask) -> Iterator[ServedFakeController]:
    served = ServedFakeController(keepalive_seconds=0.2)
    client_of(committed_app.container, served)
    _fleet(served)
    try:
        yield served
    finally:
        served.close()


@pytest.fixture
def updater_log() -> Iterator[LogWaiter]:
    with listening(UPDATER_LOGGER, START_LOGGER) as waiter:
        yield waiter
