"""The fixtures the projects' API tests share."""

from collections.abc import Iterator

import pytest
from dependency_injector import providers

from app.services.container import ServiceContainer
from tests.support.starts import configured_starts
from tests.support.supervisor import Supervise


@pytest.fixture
def starts(container: ServiceContainer, supervise: Supervise) -> Iterator[None]:
    """The routes' session start with a controller and the store configured,
    its loops never run: Create starts the setup through it."""
    container.session_start_service.override(
        providers.Object(configured_starts(container, supervise))
    )
    try:
        yield
    finally:
        container.session_start_service.reset_last_overriding()
