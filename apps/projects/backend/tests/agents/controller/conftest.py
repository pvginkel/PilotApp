"""The fixtures that the tests of Agents' half of the controller's client share."""

import pytest

from app.services.container import ServiceContainer
from app.services.controller_session_shapes import HeadlessCreateRequest
from app.services.health_service import HealthService
from tests.support.controller_answers import ENV
from tests.support.fake_controller import ControllerClient, ServedFakeController


@pytest.fixture
def health_service(container: ServiceContainer) -> HealthService:
    return HealthService(
        lifecycle_coordinator=container.lifecycle_coordinator(),
        settings=container.config(),
    )


@pytest.fixture
def running(fake_controller: ServedFakeController) -> ServedFakeController:
    """``fake_controller`` with ``ENV`` running."""
    fake_controller.add_environment(ENV, name="Example", status="running")
    return fake_controller


@pytest.fixture
def session_name(
    running: ServedFakeController, controller_client: ControllerClient
) -> str:
    """A headless session in ``ENV``, idle."""
    return controller_client.sessions.create_headless_session(
        ENV, HeadlessCreateRequest()
    ).name
