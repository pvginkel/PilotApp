"""The fixtures the conversation service's tests share."""

from collections.abc import Iterator

import pytest
from sqlalchemy.orm import Session as DbSession

from app.models import Project
from app.models.reference import ProjectState
from app.services.container import ServiceContainer
from app.services.conversation_service import ConversationService
from app.services.relay_service import RelayService
from app.services.session_start_service import SessionStartService
from app.utils.after_commit import clear_after_commit_callbacks
from tests.services.conversation_service.support import (
    CALLER,
    CALLER_NAME,
    FOLDER,
    STORE_REPO,
    _conversations,
    _Sent,
    _starts,
)
from tests.support.fake_controller import client_of
from tests.support.fake_sidecar import STORE_ENVIRONMENT_ID
from tests.support.supervisor import Supervise


@pytest.fixture(autouse=True)
def _no_callbacks() -> Iterator[None]:
    clear_after_commit_callbacks()
    yield
    clear_after_commit_callbacks()


@pytest.fixture
def opened(session: DbSession, project: Project) -> Project:
    """`project` open, named and with its slug."""
    project.state_code = ProjectState.OPEN
    project.slug, project.name = "soup-club", "Soup club"
    session.flush()
    return project


@pytest.fixture
def fake(container: ServiceContainer) -> Iterator[_Sent]:
    """The fake controller, `container`'s client on it: the store running in
    it with the store repo's root and the project's folder on its tree, and
    the caller's environment, which it reports by its name."""
    served = _Sent(keepalive_seconds=0.2)
    client_of(container, served)
    served.add_environment(
        STORE_ENVIRONMENT_ID, name="PilotProjects", status="running", exempt=True
    )
    served.put_file(STORE_ENVIRONMENT_ID, f"{STORE_REPO}/CLAUDE.md", b"# Pilot\n")
    served.put_file(STORE_ENVIRONMENT_ID, f"{FOLDER}/plan.json", b"{}")
    served.add_environment(CALLER, name=CALLER_NAME, status="running")
    try:
        yield served
    finally:
        served.close()


@pytest.fixture
def services(
    container: ServiceContainer, fake: _Sent, supervise: Supervise
) -> tuple[SessionStartService, RelayService]:
    return _starts(container, supervise)


@pytest.fixture
def conversations(
    container: ServiceContainer, services: tuple[SessionStartService, RelayService]
) -> ConversationService:
    return _conversations(container, *services)
