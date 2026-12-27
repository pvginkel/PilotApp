"""The fixtures the MCP tools' tests share."""

from dataclasses import replace

import pytest
from dependency_injector import providers
from pilot_scenario import SCENARIO, Builder
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.models import Project, User
from app.models.reference import ProjectState
from app.schemas.testing_record import InventedProjectCreateSchema
from app.services.container import ServiceContainer
from app.services.controller_client import ControllerClient
from tests.pilot_mcp.tools.support import (
    _ITS_SESSION_ALONE,
    GATHERED,
    SUPPER_UNTIL,
    Supper,
    _make,
)
from tests.support.fake_controller import ServedFakeController
from tests.support.grants import store_grants
from tests.support.starts import configured_starts
from tests.support.supervisor import Supervise


@pytest.fixture
def placing(container: ServiceContainer, supervise: Supervise) -> None:
    """The container's start on a controller, its loops never run, through
    which a person's close of an item of Pilot's own places the job after
    it."""
    container.session_start_service.override(
        providers.Object(configured_starts(container, supervise))
    )


@pytest.fixture
def granting(
    placing: None,
    controller_client: ControllerClient,
    fake_controller: ServedFakeController,
) -> None:
    """The start on a controller whose store's checkout holds its grants
    file, which a work item's add reads."""
    store_grants(fake_controller)


@pytest.fixture
def soup(container: ServiceContainer, session: DbSession) -> models.Project:
    """An open project, committed."""
    project = _make(container, name="Soup club")
    session.commit()
    return project


@pytest.fixture
def supper(
    container: ServiceContainer, session: DbSession, person: User, service_user: User
) -> Supper:
    """The scenario written at `SUPPER_UNTIL`, its last walk `GATHERED`,
    committed, so that a refused call's rollback keeps it."""
    made = container.test_data_service()
    recipes = made.project(
        InventedProjectCreateSchema(name="Recipe box", members=[person.handle])
    )
    club = made.project(
        InventedProjectCreateSchema(name="Supper club", members=[person.handle])
    )
    runs = []
    threads = []
    for scenario, project in (
        (SCENARIO, recipes),
        (replace(_ITS_SESSION_ALONE, name="supper-again"), recipes),
        (replace(_ITS_SESSION_ALONE, name="supper-club"), club),
    ):
        built = Builder(scenario, SUPPER_UNTIL)
        threads += container.scenario_service().write(built, {"recipe-box": project.id})
        [run] = built.runs()
        runs.append(
            session.scalars(
                select(models.Session).where(
                    models.Session.conversation_id == run.conversation
                )
            ).one()
        )
    session.add(models.Walk(ended_at=GATHERED))
    session.commit()
    units = {unit.title: unit for unit in session.scalars(select(models.WorkUnit))}
    rides = session.scalars(
        select(Project).where(Project.state_code == ProjectState.ADOPTED)
    ).one()
    return Supper(
        recipes,
        club,
        rides,
        *runs,
        threads[0],
        units["Scale the recipes"],
        units["Halve the stew"],
    )
