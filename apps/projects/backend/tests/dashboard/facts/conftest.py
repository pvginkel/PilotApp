"""The fixtures the facts' tests share."""

import pytest
from sqlalchemy.orm import Session as DbSession

from app import models
from app.models import Project, User
from tests.support.dashboard import Record, record


@pytest.fixture
def held(
    session: DbSession, person: User, project: Project, project_session: models.Session
) -> Record:
    return record(session, person, project, project_session)
