"""What the app sends on Core's channels, kept as it is sent, for a test of what is told and when.
That it then gets to a page is a real Core's to show, in `tests/services/test_page_channels.py`
and `test_session_channel.py`."""

import json
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from queue import Empty, Queue
from typing import Any
from unittest.mock import patch

from app.services.container import ServiceContainer
from app.services.session_stream_service import session_channel
from tests.support.supervisor import WAIT_SECONDS

type Event = dict[str, Any]


class Heard:
    """The events on the channels that a test asked for, in their order, each its `type` and its
    `payload`."""

    def __init__(self) -> None:
        self._events: Queue[Event] = Queue()

    def events(self) -> list[Event]:
        """Those since the last look."""
        heard = []
        while True:
            try:
                heard.append(self._events.get_nowait())
            except Empty:
                return heard

    def next(self) -> Event:
        """The next one, which another thread sends."""
        return self._events.get(timeout=WAIT_SECONDS)


@contextmanager
def hearing(container: ServiceContainer, *channels: str) -> Iterator[Heard]:
    """Hears the channels while the block runs, as a page does that asked for them."""
    heard = Heard()
    core = container.core_channels()
    send = core.send

    def sent(channel: str, event_name: str, payload: dict[str, Any]) -> bool:
        if channel in channels:
            event = {"type": event_name, "payload": payload}
            heard._events.put(json.loads(json.dumps(event)))
        return send(channel, event_name, payload)

    with patch.object(core, "send", sent):
        yield heard


@contextmanager
def hearing_sessions(
    container: ServiceContainer, *session_ids: uuid.UUID
) -> Iterator[Heard]:
    """Hears the live frames of the Sessions as they go out where there is a Core, each event's
    `payload` a frame. Without a Core none does."""
    streams = container.session_stream_service()
    with (
        patch.object(streams, "_for_core", True),
        patch.object(streams, "_hubs", {}),
        hearing(container, *map(session_channel, session_ids)) as heard,
    ):
        yield heard
