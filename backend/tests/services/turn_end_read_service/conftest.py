"""The fixtures the turn-end read's tests share."""

from collections.abc import Iterator

import pytest
from sqlalchemy.orm import Session as DbSession

from app import models
from app.models import Project
from app.services.container import ServiceContainer
from app.services.controller_client import ControllerClient
from app.services.turn_end_read_service import TurnEndReadService
from app.utils.after_commit import clear_after_commit_callbacks
from tests.services.turn_end_read_service.support import ENV, PATH, TEXT, _run, _service
from tests.support.fake_controller import ServedFakeController
from tests.support.supervisor import Supervise


@pytest.fixture(autouse=True)
def _no_callbacks() -> Iterator[None]:
    clear_after_commit_callbacks()
    yield
    clear_after_commit_callbacks()


@pytest.fixture
def reads(
    container: ServiceContainer,
    controller_client: ControllerClient,
    supervise: Supervise,
) -> TurnEndReadService:
    """The reads on the test's session; no loop of theirs ever runs."""
    return _service(container, supervise)[0]


@pytest.fixture
def run(
    session: DbSession,
    container: ServiceContainer,
    fake_controller: ServedFakeController,
    project: Project,
) -> models.Session:
    """A work item's Session in an environment the fake runs, which holds the
    document's file as its worker wrote it."""
    fake_controller.add_environment(ENV, status="running")
    fake_controller.put_file(ENV, PATH, TEXT.encode())
    return _run(session, container, project)
