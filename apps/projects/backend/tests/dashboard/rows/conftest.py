"""The fixtures the rows' tests share."""

import pytest
from sqlalchemy.orm import Session as DbSession

from app import models
from app.dashboard.rows import RowsService
from app.models import Project, User
from app.services.container import ServiceContainer
from tests.support.dashboard import Record, record


@pytest.fixture
def worked(
    session: DbSession, person: User, project: Project, project_session: models.Session
) -> Record:
    return record(session, person, project, project_session)


@pytest.fixture
def service(container: ServiceContainer) -> RowsService:
    return container.rows_service()
