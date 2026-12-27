"""The fixtures the dev seed's tests share."""

import pytest

from app.models import Environment, Project, User
from app.services.container import ServiceContainer
from tests.services.seed_data.support import _spec


@pytest.fixture
def camp(
    container: ServiceContainer, person: User, environment: Environment
) -> Project:
    """An open project with its session in `environment`."""
    return container.test_data_service().project(
        _spec(name="Camp", environment_id=environment.id)
    )
