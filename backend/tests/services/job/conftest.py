"""The fixtures the jobs' tests share."""

from collections.abc import Iterator

import pytest
from dependency_injector import providers
from sqlalchemy.orm import Session as DbSession

from app.models import Item, Project, User
from app.models.reference import ProjectState
from app.services.container import ServiceContainer
from app.services.session_scope import STORE_REPO
from app.services.session_start_service import SessionStartService
from tests.services.job.support import _Sent
from tests.support.fake_controller import client_of
from tests.support.fake_sidecar import STORE_ENVIRONMENT_ID
from tests.support.starts import configured_starts
from tests.support.supervisor import Supervise


@pytest.fixture
def opened(session: DbSession, project: Project) -> Project:
    """`project` open, named and with its slug, as Create leaves it."""
    project.state_code = ProjectState.OPEN
    project.slug, project.name = "soup-club", "Soup club"
    session.flush()
    return project


@pytest.fixture
def opening(container: ServiceContainer, opened: Project, person: User) -> Item:
    return container.document_service().bear_opening(
        opened, "Ada Example started this project", person, "Soup for the club?"
    )


@pytest.fixture
def starts(container: ServiceContainer, supervise: Supervise) -> SessionStartService:
    """The start with a controller and the store configured, its loops never
    run, on a slot of one work item per project."""
    return configured_starts(container, supervise, project_max=1)


@pytest.fixture
def fake(container: ServiceContainer) -> Iterator[_Sent]:
    """The fake controller, `container`'s client on it, the store running in
    it with the store repo's root on its tree and no project folder."""
    served = _Sent(keepalive_seconds=0.2)
    client_of(container, served)
    served.add_environment(
        STORE_ENVIRONMENT_ID, name="PilotProjects", status="running", exempt=True
    )
    served.put_file(STORE_ENVIRONMENT_ID, f"{STORE_REPO}/CLAUDE.md", b"# Pilot\n")
    try:
        yield served
    finally:
        served.close()


@pytest.fixture
def placing(container: ServiceContainer, starts: SessionStartService) -> None:
    """The container's start the configured one, through which a close
    places the job after it."""
    container.session_start_service.override(providers.Object(starts))
