"""The fixtures the relay's tests share."""

from collections.abc import Iterator
from datetime import UTC, datetime

import pytest
from sqlalchemy.orm import Session as DbSession

from app import models
from app.models import Project
from app.services.container import ServiceContainer
from app.services.controller_client import ControllerClient
from app.services.relay_service import RelayService
from app.utils.after_commit import clear_after_commit_callbacks
from tests.services.relay.support import (
    STOP_AFTER,
    _agent_session,
    _environment_row,
    _headless,
    _relay_service,
)
from tests.support.fake_controller import ServedFakeController
from tests.support.supervisor import Supervise


@pytest.fixture(autouse=True)
def _no_callbacks() -> Iterator[None]:
    clear_after_commit_callbacks()
    yield
    clear_after_commit_callbacks()


@pytest.fixture
def relays(
    container: ServiceContainer,
    controller_client: ControllerClient,
    supervise: Supervise,
) -> RelayService:
    """The relays on the test's session; no loop of theirs ever runs."""
    return _relay_service(container, supervise)[0]


@pytest.fixture
def controller_session(
    fake_controller: ServedFakeController, controller_client: ControllerClient
) -> str:
    return _headless(fake_controller, controller_client)


@pytest.fixture
def idle(
    session: DbSession, project: Project, controller_session: str
) -> models.Session:
    """An idle Session on the fake's headless session, in an environment Pilot
    started, whose shutdown is armed."""
    _environment_row(session, due=datetime.now(UTC) + STOP_AFTER)
    return _agent_session(session, project, controller_session)


@pytest.fixture
def work_item(
    session: DbSession,
    container: ServiceContainer,
    project: Project,
    idle: models.Session,
) -> models.Session:
    """`idle`, placed as a work item on `project`'s timeline."""
    container.record_service().place_work(project, idle, "Renaming the badge")
    clear_after_commit_callbacks()
    return idle
