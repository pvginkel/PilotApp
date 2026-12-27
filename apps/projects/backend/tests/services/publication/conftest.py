"""The fixtures the publication's tests share."""

from datetime import timedelta

import pytest
from sqlalchemy.orm import Session as DbSession

from app import models
from app.models import Project
from app.services.container import ServiceContainer
from app.services.publication_service import PublicationService
from tests.services.publication.support import _at_time
from tests.support import transcripts
from tests.support.transcripts import CAMP
from tests.support.turns import turn_at


@pytest.fixture
def publications(container: ServiceContainer) -> PublicationService:
    return container.publication_service()


@pytest.fixture
def waited(
    session: DbSession,
    container: ServiceContainer,
    project: Project,
    project_session: models.Session,
) -> models.Session:
    """A Session of Pilot's that is a Work, created before the conversation
    began, its Turn in flight since then, whose step names the main thread:
    the one that waited on the loop a driver ran the thread in."""
    project_session.created_at = _at_time(-10)
    container.record_service().place_work(project, project_session, "Scaling")
    turn_at(session, project_session, _at_time(-9))
    transcripts.named_by_step(session, project_session)
    return project_session


@pytest.fixture
def run(session: DbSession, project_session: models.Session) -> models.Session:
    """A Session of Pilot's on the main thread's conversation: its first
    Turn sent as the first Launch began and ended as that one did, its
    second sent as the second Launch began, in flight."""
    project_session.conversation_id = CAMP
    turn_at(session, project_session, _at_time(0) - timedelta(seconds=4), _at_time(9))
    turn_at(session, project_session, _at_time(10) - timedelta(seconds=4))
    return project_session
