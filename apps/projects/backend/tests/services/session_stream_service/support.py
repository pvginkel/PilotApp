"""The helpers the session stream's tests share."""

from typing import Any

from app import models
from app.database import scoped_session
from app.models.reference import RecordKind
from app.services.container import ServiceContainer
from tests.support.heard import Heard


def frames(heard: Heard) -> list[dict[str, Any]]:
    """The frames since last read, in order."""
    events = heard.events()
    assert {event["type"] for event in events} <= {"session"}
    return [event["payload"] for event in events]


def write(container: ServiceContainer, run: models.Session, words: str) -> None:
    """One `server` record, in a transaction of its own."""
    with scoped_session(container):
        container.session_record_service().append(
            run.id, RecordKind.SERVER, payload={"text": words}
        )
