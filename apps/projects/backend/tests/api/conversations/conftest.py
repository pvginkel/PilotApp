"""The fixtures the conversations' tests share."""

from collections.abc import Iterator

import pytest
from dependency_injector import providers
from flask.testing import FlaskClient
from sqlalchemy.orm import Session as DbSession

from app.models import Environment, Project, User
from app.models.reference import ProjectState
from app.services.container import ServiceContainer
from app.utils.after_commit import clear_after_commit_callbacks
from tests.api.conversations.support import (
    CALLER,
    FOLDER,
    STORE_REPO,
    Services,
)
from tests.support.fake_controller import ServedFakeController, client_of
from tests.support.fake_sidecar import STORE_ENVIRONMENT_ID
from tests.support.sign_in import sign_in
from tests.support.starts import configured_starts_and_relays
from tests.support.supervisor import Supervise


@pytest.fixture(autouse=True)
def _no_callbacks() -> Iterator[None]:
    clear_after_commit_callbacks()
    yield
    clear_after_commit_callbacks()


@pytest.fixture
def fake(container: ServiceContainer) -> Iterator[ServedFakeController]:
    """The fake controller, `container`'s client on it: the store running in
    it with the store repo's root and the project's folder on its tree."""
    served = ServedFakeController(keepalive_seconds=0.2)
    client_of(container, served)
    served.add_environment(
        STORE_ENVIRONMENT_ID, name="PilotProjects", status="running", exempt=True
    )
    served.put_file(STORE_ENVIRONMENT_ID, f"{STORE_REPO}/CLAUDE.md", b"# Pilot\n")
    served.put_file(STORE_ENVIRONMENT_ID, f"{FOLDER}/plan.json", b"{}")
    try:
        yield served
    finally:
        served.close()


@pytest.fixture
def services(
    container: ServiceContainer, supervise: Supervise, fake: ServedFakeController
) -> Iterator[Services]:
    """The routes' session start and relay with a controller and the store
    configured, on a supervisor of their own whose loops never run."""
    starts, relays = configured_starts_and_relays(container, supervise)
    container.session_start_service.override(providers.Object(starts))
    container.relay_service.override(providers.Object(relays))
    try:
        yield starts, relays
    finally:
        container.relay_service.reset_last_overriding()
        container.session_start_service.reset_last_overriding()


@pytest.fixture
def opened(session: DbSession, project: Project) -> Project:
    project.state_code = ProjectState.OPEN
    project.slug, project.name = "soup-club", "Soup club"
    session.flush()
    return project


@pytest.fixture
def recipebox(session: DbSession) -> Environment:
    """The caller's environment, on the record."""
    caller = Environment(id=CALLER, name="RecipeBox-2", exempt=False)
    session.add(caller)
    session.flush()
    return caller


@pytest.fixture
def fleet(client: FlaskClient, service_user: User) -> User:
    """The service user, signed in."""
    sign_in(client, service_user.subject)
    return service_user
