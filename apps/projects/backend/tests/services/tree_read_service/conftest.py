"""The fixtures the tree read's tests share."""

import pytest
from sqlalchemy.orm import Session as DbSession

from app import models
from app.models import Project, User
from app.models.reference import ProjectState
from app.services.container import ServiceContainer
from tests.support.adoption import adopted_project


@pytest.fixture
def badges(
    session: DbSession,
    container: ServiceContainer,
    project: Project,
    project_session: models.Session,
) -> Project:
    """An open project, `badge-colours`: its draft, its handbook, a notice
    and a decision."""
    documents = container.document_service()
    documents.bear_draft(project, "# Badges\nBlue or green.\n")
    project.slug = "badge-colours"
    project.state_code = ProjectState.OPEN
    documents.bear_handbook(project, "Keep it short.\n")
    documents.bear_item(project, "notice", "The palette", project_session)
    documents.bear_item(project, "decision", "Which colour?", project_session)
    session.flush()
    return project


@pytest.fixture
def adopted(session: DbSession, service_user: User) -> str:
    """An adopted project's folder."""
    return f"draft-{adopted_project(session, service_user).number}"
