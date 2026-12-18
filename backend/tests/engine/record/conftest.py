"""The fixtures the record's tests share."""

import pytest
from dependency_injector import providers
from sqlalchemy.orm import Session as DbSession

from app.models import Environment, Project
from app.models.reference import ProjectState
from app.services.container import ServiceContainer
from tests.support.starts import configured_starts
from tests.support.supervisor import Supervise


@pytest.fixture
def opened(session: DbSession, project: Project, store: Environment) -> Project:
    """`project` open, with its slug, the store the record names."""
    project.state_code = ProjectState.OPEN
    project.slug = "camp"
    session.flush()
    return project


@pytest.fixture
def placing(container: ServiceContainer, supervise: Supervise) -> None:
    """The container's start on a controller, its loops never run, through
    which a close places the job after it."""
    container.session_start_service.override(
        providers.Object(configured_starts(container, supervise))
    )
