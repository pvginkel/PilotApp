"""The fixtures the pool's tests share."""

import pytest

from app.services.container import ServiceContainer
from app.services.controller_client import ControllerClient
from app.services.environment_pool import EnvironmentPool
from tests.services.environment_pool.support import _services
from tests.support.supervisor import Supervise


@pytest.fixture
def pool(
    container: ServiceContainer,
    controller_client: ControllerClient,
    supervise: Supervise,
) -> EnvironmentPool:
    return _services(container, supervise)[1]
