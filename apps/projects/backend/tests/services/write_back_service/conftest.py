"""The fixtures the write-back's tests share."""

from collections.abc import Iterator

import pytest
from sqlalchemy.orm import Session as DbSession

from app import models
from app.models import Project
from app.services.container import ServiceContainer
from app.services.controller_client import ControllerClient
from app.services.write_back_service import WriteBackService
from app.utils.after_commit import clear_after_commit_callbacks
from tests.services.write_back_service.support import (
    DECISION,
    ENV,
    PATH,
    _run,
    _service,
    _WriteWatched,
)
from tests.support.fake_controller import ServedFakeController, client_of
from tests.support.supervisor import Supervise


@pytest.fixture(autouse=True)
def _no_callbacks() -> Iterator[None]:
    clear_after_commit_callbacks()
    yield
    clear_after_commit_callbacks()


@pytest.fixture
def write_backs(
    container: ServiceContainer,
    controller_client: ControllerClient,
    supervise: Supervise,
) -> WriteBackService:
    """The write-backs on the test's session; no loop of theirs ever runs."""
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
    fake_controller.put_file(ENV, PATH, DECISION.encode())
    return _run(session, container, project)


@pytest.fixture
def watched(
    session: DbSession,
    container: ServiceContainer,
    project: Project,
) -> Iterator[tuple[_WriteWatched, models.Session]]:
    """The fake as `_WriteWatched`, holding the document's file, and a work
    item's Session in its environment."""
    fake = _WriteWatched(keepalive_seconds=0.2)
    client_of(container, fake)
    fake.add_environment(ENV, status="running")
    fake.put_file(ENV, PATH, DECISION.encode())
    try:
        yield fake, _run(session, container, project)
    finally:
        fake.close()
