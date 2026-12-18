"""The fixtures the testing record's tests share."""

import pytest

from app.models import User
from app.services.container import ServiceContainer


@pytest.fixture
def ben(container: ServiceContainer) -> User:
    return container.test_data_service().person("ben", "Ben Example")
