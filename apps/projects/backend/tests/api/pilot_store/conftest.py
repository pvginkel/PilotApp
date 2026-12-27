"""The fixtures the `pilot-store` routes' tests share."""

from collections.abc import Iterator

import pytest
from dependency_injector import providers

from app.services.container import ServiceContainer
from app.services.controller_client import ControllerClient
from app.services.session_start_service import SessionStartService
from app.utils.after_commit import clear_after_commit_callbacks
from tests.support.fake_controller import ServedFakeController
from tests.support.grants import store_grants
from tests.support.starts import configured_starts
from tests.support.supervisor import Supervise


@pytest.fixture
def started(
    container: ServiceContainer,
    supervise: Supervise,
    controller_client: ControllerClient,
    fake_controller: ServedFakeController,
) -> Iterator[SessionStartService]:
    """The routes' start on a controller, its loops never run, the store's
    checkout holding its grants file."""
    store_grants(fake_controller)
    starts = configured_starts(container, supervise)
    container.session_start_service.override(providers.Object(starts))
    try:
        yield starts
    finally:
        container.session_start_service.reset_override()
        clear_after_commit_callbacks()
