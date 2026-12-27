"""The fixtures the session start's tests share."""

from collections.abc import Iterator

import pytest
from dependency_injector import providers
from flask import Flask
from sqlalchemy.orm import Session as DbSession

from app.models import Project, User
from app.models.reference import ProjectState
from app.services.container import ServiceContainer
from app.services.session_start_service import SessionStartService
from app.utils.after_commit import clear_after_commit_callbacks
from tests.services.session_start.support import MCP_URL, SLUG, _Recording, _services
from tests.services.session_start.support_runs import HARD_HALTS
from tests.support.fake_controller import client_of
from tests.support.supervisor import Supervise


@pytest.fixture(autouse=True)
def _no_callbacks() -> Iterator[None]:
    clear_after_commit_callbacks()
    yield
    clear_after_commit_callbacks()


@pytest.fixture
def project(session: DbSession, person: User) -> Project:
    """An open project, `camp`, created by ``person``: the environments its
    work creates are named after its slug."""
    opened = Project(
        created_by_user_id=person.id, state_code=ProjectState.OPEN, slug=SLUG
    )
    session.add(opened)
    session.flush()
    return opened


@pytest.fixture
def fake(container: ServiceContainer) -> Iterator[_Recording]:
    """The fake controller, `container`'s client on it, with no environment:
    each fresh start creates its own."""
    served = _Recording(keepalive_seconds=0.2)
    client_of(container, served)
    try:
        yield served
    finally:
        served.close()


@pytest.fixture
def starts(
    container: ServiceContainer, fake: _Recording, supervise: Supervise
) -> SessionStartService:
    """The session starts on the test's session; no loop of theirs ever runs."""
    return _services(container, supervise)[0]


@pytest.fixture
def committed_fake(committed_app: Flask) -> Iterator[_Recording]:
    served = _Recording(keepalive_seconds=0.2)
    client_of(committed_app.container, served)
    try:
        yield served
    finally:
        served.close()


@pytest.fixture
def hard_starts(
    container: ServiceContainer, fake: _Recording, supervise: Supervise
) -> SessionStartService:
    """The session starts on HARD_HALTS; no loop of theirs ever runs."""
    return _services(container, supervise, halts=HARD_HALTS)[0]


@pytest.fixture
def slotted(
    container: ServiceContainer, fake: _Recording, supervise: Supervise
) -> SessionStartService:
    """The session starts with 2 slots across every project and 1 in each."""
    return _services(container, supervise, work_max=2, project_max=1)[0]


@pytest.fixture
def continues(
    container: ServiceContainer, starts: SessionStartService
) -> SessionStartService:
    """`starts`, the start the record's closes continue a run through."""
    container.session_start_service.override(providers.Object(starts))
    return starts


@pytest.fixture
def boxing(
    container: ServiceContainer, fake: _Recording, supervise: Supervise
) -> SessionStartService:
    """The session starts handing Pilot's server, their boxed creates made
    again every 0.05 s for 2 s."""
    starts = _services(container, supervise, mcp_url=MCP_URL)[0]
    starts._folder_wait, starts._folder_retry = 2.0, 0.05
    return starts
