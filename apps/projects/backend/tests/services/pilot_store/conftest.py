"""The fixtures the pilot-store's tests share."""

import pytest
from dependency_injector import providers

from app.services.container import ServiceContainer
from app.services.session_start_service import SessionStartService
from tests.support.starts import configured_starts
from tests.support.supervisor import Supervise


@pytest.fixture
def starts(container: ServiceContainer, supervise: Supervise) -> SessionStartService:
    """The start on a controller, its loops never run, on a slot of one work
    item per project."""
    return configured_starts(container, supervise, project_max=1)


@pytest.fixture
def placing(container: ServiceContainer, starts: SessionStartService) -> None:
    """The container's start the configured one, through which a person's
    close of an item of Pilot's own places the job after it."""
    container.session_start_service.override(providers.Object(starts))
