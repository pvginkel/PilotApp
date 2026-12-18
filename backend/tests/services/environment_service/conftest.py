"""The fixtures the environment service's tests share."""

import pytest

from app.services.container import ServiceContainer
from app.services.controller_client import ControllerClient
from app.services.environment_service import EnvironmentService
from tests.support.environments import STOP_AFTER


@pytest.fixture
def environments(
    container: ServiceContainer, controller_client: ControllerClient
) -> EnvironmentService:
    return EnvironmentService(
        container=container,
        stop_after_seconds=STOP_AFTER.total_seconds(),
    )
