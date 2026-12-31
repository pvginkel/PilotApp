"""The helpers the session stream's tests share."""

import json
from collections.abc import Callable
from queue import Empty
from typing import Any

from app import models
from app.database import scoped_session
from app.models.reference import RecordKind
from app.services.container import ServiceContainer
from app.services.sse_connection_manager import SSEConnection

SUBJECT = "subject-ada"

type Connect = Callable[..., SSEConnection]


def frames(connection: SSEConnection) -> list[dict[str, Any]]:
    """The `session` events queued on the connection, in order."""
    queued = []
    while True:
        try:
            frame = connection.next_frame(timeout=0)
        except Empty:
            return queued
        assert frame is not None
        event = json.loads(frame.removeprefix("data: "))
        assert event["type"] == "session"
        queued.append(event["payload"])


def write(container: ServiceContainer, run: models.Session, words: str) -> None:
    """One `server` record, in a transaction of its own."""
    with scoped_session(container):
        container.session_record_service().append(
            run.id, RecordKind.SERVER, payload={"text": words}
        )
