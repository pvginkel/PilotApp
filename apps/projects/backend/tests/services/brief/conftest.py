"""The fixtures the brief's tests share."""

import pytest
from sqlalchemy.orm import Session as DbSession

from app.models import Environment, Project
from app.models.reference import ProjectState
from app.services.brief_service import BriefService
from app.services.container import ServiceContainer
from tests.support.environments import add_environment


@pytest.fixture
def briefs(container: ServiceContainer) -> BriefService:
    return container.brief_service()


@pytest.fixture
def opened(session: DbSession, project: Project) -> Project:
    """`project` open, named and with its slug."""
    project.state_code = ProjectState.OPEN
    project.slug, project.name = "soup-club", "Soup club"
    session.flush()
    return project


@pytest.fixture
def caller(session: DbSession) -> Environment:
    """The environment a conversation is opened from."""
    row = add_environment(session, "example-recipebox-1a2b3c", "RecipeBox-2")
    session.add(row)
    session.flush()
    return row
