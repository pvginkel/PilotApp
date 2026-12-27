"""The fixtures the items' API tests share."""

import uuid

import pytest
from sqlalchemy.orm import Session

from app import models
from app.models import Environment, Project
from app.models.reference import SessionState
from app.schemas.testing_record import InventedProjectCreateSchema
from app.services.container import ServiceContainer


@pytest.fixture
def camp(container: ServiceContainer, session: Session) -> Project:
    """A created project, with ada a member."""
    created = container.test_data_service().project(
        InventedProjectCreateSchema.model_validate({"name": "Camp", "members": ["ada"]})
    )
    return session.get_one(Project, created.id)


@pytest.fixture
def run(session: Session, camp: Project, environment: Environment) -> models.Session:
    """An idle work session of `camp`, which adds its items."""
    work = models.Session(
        project_id=camp.id,
        environment_id=environment.id,
        kind_code="work",
        cwd="/work/Camp",
        token_hash=uuid.uuid4().hex * 2,
        state_code=SessionState.IDLE,
    )
    session.add(work)
    session.flush()
    return work
