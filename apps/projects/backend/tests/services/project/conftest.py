"""The fixtures the project's tests share."""

from collections.abc import Iterator

import pytest
from dependency_injector import providers

from app.services.container import ServiceContainer
from app.services.session_start_service import SessionStartService
from tests.support.starts import configured_starts
from tests.support.supervisor import Supervise


@pytest.fixture
def starts(
    container: ServiceContainer, supervise: Supervise
) -> Iterator[SessionStartService]:
    """The container's session start with a controller and the store
    configured, its loops never run: Create starts the setup through it."""
    starting = configured_starts(container, supervise)
    container.session_start_service.override(providers.Object(starting))
    try:
        yield starting
    finally:
        container.session_start_service.reset_last_overriding()
