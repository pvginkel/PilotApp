"""The fixtures the session stream's tests share."""

from collections.abc import Iterator

import pytest

from app import models
from app.services.container import ServiceContainer
from app.services.session_stream_service import SessionStreamService
from app.utils.after_commit import clear_after_commit_callbacks
from tests.support.heard import Heard, hearing_sessions


@pytest.fixture(autouse=True)
def _no_callbacks() -> Iterator[None]:
    clear_after_commit_callbacks()
    yield
    clear_after_commit_callbacks()


@pytest.fixture
def streams(container: ServiceContainer) -> SessionStreamService:
    return container.session_stream_service()


@pytest.fixture
def heard(
    container: ServiceContainer, project_session: models.Session
) -> Iterator[Heard]:
    """What a page on the Session `project_session` hears."""
    with hearing_sessions(container, project_session.id) as heard:
        yield heard
