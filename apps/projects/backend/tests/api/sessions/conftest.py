"""The fixtures the session routes' tests share."""

from collections.abc import Iterator

import pytest

from app.services.container import ServiceContainer
from app.services.session_record_service import SessionRecordService
from app.utils.after_commit import clear_after_commit_callbacks


@pytest.fixture(autouse=True)
def _no_callbacks() -> Iterator[None]:
    clear_after_commit_callbacks()
    yield
    clear_after_commit_callbacks()


@pytest.fixture
def records(container: ServiceContainer) -> SessionRecordService:
    return container.session_record_service()
