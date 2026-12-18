"""The fixtures the halt file's tests share."""

from collections.abc import Iterator

import pytest

from app.services.container import ServiceContainer
from app.services.controller_client import ControllerClient
from app.services.halt_file_service import HaltFileService
from app.utils.after_commit import clear_after_commit_callbacks
from tests.services.halt_file_service.support import _service
from tests.support.supervisor import Supervise


@pytest.fixture(autouse=True)
def _no_callbacks() -> Iterator[None]:
    clear_after_commit_callbacks()
    yield
    clear_after_commit_callbacks()


@pytest.fixture
def halt_files(
    container: ServiceContainer,
    controller_client: ControllerClient,
    supervise: Supervise,
) -> HaltFileService:
    """The halt files on the test's session, both halts the cooperative stop;
    no loop of theirs ever runs."""
    return _service(container, supervise)[0]
