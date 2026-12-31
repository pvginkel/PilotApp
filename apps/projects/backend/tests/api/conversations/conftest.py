"""The fixtures the conversations' tests share."""

from collections.abc import Iterator

import pytest
from flask.testing import FlaskClient
from sqlalchemy.orm import Session as DbSession

from app.models import Environment, Project, User
from app.models.reference import ProjectState
from app.services.container import ServiceContainer
from app.utils.after_commit import clear_after_commit_callbacks
from tests.api.conversations.support import (
    CALLER,
    Services,
    _controller,
    _on_starts,
)
from tests.support.environments import add_environment
from tests.support.fake_controller import ServedFakeController
from tests.support.sign_in import sign_in
from tests.support.supervisor import Supervise


@pytest.fixture(autouse=True)
def _no_callbacks() -> Iterator[None]:
    clear_after_commit_callbacks()
    yield
    clear_after_commit_callbacks()


@pytest.fixture
def fake(container: ServiceContainer) -> Iterator[ServedFakeController]:
    with _controller(container) as served:
        yield served


@pytest.fixture
def services(
    container: ServiceContainer, supervise: Supervise, fake: ServedFakeController
) -> Iterator[Services]:
    with _on_starts(container, supervise) as both:
        yield both


@pytest.fixture
def opened(session: DbSession, project: Project) -> Project:
    project.state_code = ProjectState.OPEN
    project.slug, project.name = "soup-club", "Soup club"
    session.flush()
    return project


@pytest.fixture
def recipebox(session: DbSession) -> Environment:
    """The caller's environment, on the record."""
    caller = add_environment(session, CALLER, "RecipeBox-2")
    session.add(caller)
    session.flush()
    return caller


@pytest.fixture
def fleet(client: FlaskClient, service_user: User) -> User:
    """The service user, signed in."""
    sign_in(client, service_user.subject)
    return service_user
