"""The fixtures the dashboard's tests share."""

import pytest
from sqlalchemy.orm import Session as DbSession

from app import models
from app.models import Project, User
from tests.support.dashboard import Record, record


@pytest.fixture
def worked(
    session: DbSession, person: User, project: Project, project_session: models.Session
) -> Record:
    return record(session, person, project, project_session)
