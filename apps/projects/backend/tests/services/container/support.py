"""The helpers the container's tests share."""

import uuid

from app.database import scoped_session
from app.models import Session as AgentSession
from app.models.reference import SessionState
from app.services.container import ServiceContainer


def _state(container: ServiceContainer, run_id: uuid.UUID) -> SessionState:
    with scoped_session(container) as db:
        return db.get_one(AgentSession, run_id).state_code
