"""The fixtures the notification reconcile service's tests share."""

from collections.abc import Iterator

import pytest
from flask import Flask

from app.database import scoped_session
from app.services.container import ServiceContainer
from app.services.fake_push_service import FakeSubscription
from app.services.web_push import WebPushService
from app.utils.after_commit import clear_after_commit_callbacks
from tests.services.notification_reconcile_service.support import (
    ENV,
    LOGGER,
    SUPERVISOR_LOGGER,
    _subscribe,
)
from tests.support.fake_push_service import ServedFakePushService
from tests.support.people import put_person
from tests.support.supervisor import LogWaiter, listening


@pytest.fixture(autouse=True)
def _no_callbacks() -> Iterator[None]:
    clear_after_commit_callbacks()
    yield
    clear_after_commit_callbacks()


@pytest.fixture
def container(committed_app: Flask) -> ServiceContainer:
    """The committed app's container, with Ada, Ben, Cal and an environment."""
    container: ServiceContainer = committed_app.container
    with scoped_session(container):
        data = container.test_data_service()
        put_person(container, "ada", "Ada Example")
        put_person(container, "ben", "Ben Example")
        put_person(container, "cal", "Cal Example")
        data.environment(ENV, "Env-A")
    return container


@pytest.fixture
def browsers(
    container: ServiceContainer,
    fake_push_service: ServedFakePushService,
    web_push_service: WebPushService,
) -> dict[str, FakeSubscription]:
    """A browser of Ada's and one of Ben's, each subscribed; Cal has none."""
    return {
        handle: _subscribe(container, fake_push_service, web_push_service, handle)
        for handle in ("ada", "ben")
    }


@pytest.fixture
def log() -> Iterator[LogWaiter]:
    with listening(LOGGER, SUPERVISOR_LOGGER) as waiter:
        yield waiter
