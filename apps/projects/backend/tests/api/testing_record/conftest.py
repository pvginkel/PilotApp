"""The fixtures the testing record's tests share."""

import pytest

from app.models import User
from app.services.container import ServiceContainer
from tests.support.people import put_person


@pytest.fixture
def ben(container: ServiceContainer) -> User:
    return put_person(container, "ben", "Ben Example")
