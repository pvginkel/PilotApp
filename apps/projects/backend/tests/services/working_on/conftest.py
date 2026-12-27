"""The fixtures the working-on tests share."""

import pytest
from sqlalchemy.orm import Session as DbSession

from app.models import User
from app.services.container import ServiceContainer
from tests.support.working_on import Camp


@pytest.fixture
def camp(container: ServiceContainer, session: DbSession, person: User) -> Camp:
    return Camp(container, session)
