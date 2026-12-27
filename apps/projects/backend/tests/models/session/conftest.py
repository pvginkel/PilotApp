"""The fixtures the session model's tests share."""

import pytest
from sqlalchemy.orm import Session as DbSession

from app.models import Session, Turn
from tests.models.session.support import _turn


@pytest.fixture
def turn(session: DbSession, project_session: Session) -> Turn:
    """The first Turn of ``project_session``, the server's brief."""
    brief = _turn(project_session)
    session.add(brief)
    session.flush()
    return brief
