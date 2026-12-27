"""The fixtures the fake controller's tests share."""

import pytest
from werkzeug.test import Client

from app.services.fake_controller import FakeController
from tests.services.fake_controller.support import TOKEN


@pytest.fixture
def fake() -> FakeController:
    return FakeController(TOKEN, keepalive_seconds=0.1)


@pytest.fixture
def http(fake: FakeController) -> Client:
    return Client(fake)
