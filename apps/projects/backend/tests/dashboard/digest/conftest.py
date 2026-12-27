"""The fixtures the digest's tests share."""

import pytest
from sqlalchemy.orm import Session as DbSession

from app import models
from app.dashboard.digest import DigestService
from app.models import Project, User
from app.services.container import ServiceContainer
from tests.dashboard.digest.support import _course, _elsewhere
from tests.support.dashboard import Labelled, Record, labelled, record


@pytest.fixture
def worked(
    session: DbSession, person: User, project: Project, project_session: models.Session
) -> Record:
    return record(session, person, project, project_session)


@pytest.fixture
def kitchen(session: DbSession, worked: Record) -> Labelled:
    return labelled(session, worked)


@pytest.fixture
def service(container: ServiceContainer) -> DigestService:
    return container.digest_service()


@pytest.fixture
def peers(
    session: DbSession,
    person: User,
    environment: models.Environment,
    worked: Record,
    kitchen: Labelled,
) -> None:
    """The Soup's peers: Stew and Salad on Recipe box, Bread on Bakery; and
    Tart, still running, and Pie, a waiter's, which are none."""
    _course(session, worked, kitchen, "Stew", ("1.00", "2.00"), (60, 70))
    _course(session, worked, kitchen, "Salad", ("0.50", "0.50"), (80, 85))
    _course(
        session,
        worked,
        kitchen,
        "Bread",
        ("2.50", "2.50"),
        (90, 91),
        ran_in=_elsewhere(session, person, environment),
    )
    _course(session, worked, kitchen, "Tart", ("4.50", "4.50"), (100, 200), ended=False)
    _course(
        session, worked, kitchen, "Pie", ("0.05", "0.05"), (110, 111), role="waiter"
    )
