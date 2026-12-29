"""The helpers the projects' API tests share."""

import uuid
from typing import Any

from flask.testing import FlaskClient
from sqlalchemy.orm import Session

from app import models
from app.models import Environment, Project
from app.models.reference import SessionState
from app.schemas.testing_record import InventedProjectCreateSchema
from app.services.container import ServiceContainer
from tests.support.adoption import FIRST_MENUS

PROJECTS = "/api/projects/ui/projects"


EXTERNAL_PROJECTS = "/api/projects/projects"


"""Where another program calls."""


BASE_URL = "http://localhost:3500"


"""The app's public address in the suite's settings (`baseurl`)."""


def _sign_in(
    client: FlaskClient,
    subject: str = "subject-ada",
    roles: tuple[str, ...] = ("editor",),
) -> None:
    response = client.post(
        "/api/projects/testing/auth/session",
        json={"subject": subject, "name": "Ada Example", "roles": list(roles)},
    )
    assert response.status_code == 201


def _run(
    session: Session, project: Project, environment: Environment
) -> models.Session:
    """An idle work session of `project`, which adds its items."""
    run = models.Session(
        project_id=project.id,
        environment_id=environment.id,
        kind_code="work",
        cwd="/work/Camp",
        token_hash=uuid.uuid4().hex * 2,
        state_code=SessionState.IDLE,
    )
    session.add(run)
    session.flush()
    return run


def _adopted(container: ServiceContainer) -> uuid.UUID:
    """The adopted Project of an invented group, as a publication that first
    names the group makes it; a `service_user` is its creator."""
    return container.adoption_service().adopt(
        FIRST_MENUS, "The first menus", "The menus Ada wrote by hand."
    )


def _make(container: ServiceContainer, **spec: Any) -> uuid.UUID:
    spec.setdefault("members", ["ada"])
    return (
        container.test_data_service()
        .project(InventedProjectCreateSchema.model_validate(spec))
        .id
    )


def _running(
    container: ServiceContainer,
    session: Session,
    project_id: uuid.UUID,
    environment: Environment,
    title: str,
) -> models.Session:
    """A running work session of the project, with its work item."""
    project = session.get_one(Project, project_id)
    run = _run(session, project, environment)
    run.state_code = SessionState.RUNNING
    container.record_service().place_work(project, run, title)
    return run
