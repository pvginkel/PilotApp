"""The fixtures the step estimate's tests share."""

import uuid

import pytest
from sqlalchemy.orm import Session as DbSession

from app import models
from app.models import Project
from app.models.reference import SessionState
from tests.services.step_estimate.support import _run


@pytest.fixture
def run(
    session: DbSession, project: Project, project_session: models.Session
) -> uuid.UUID:
    """A running work item placed in `REPO`, with no list yet."""
    return _run(session, project, project_session)


@pytest.fixture
def past(
    session: DbSession, project: Project, project_session: models.Session
) -> uuid.UUID:
    """A work item no test estimates, which the timings hang on."""
    return _run(session, project, project_session, state=SessionState.ENDED)
