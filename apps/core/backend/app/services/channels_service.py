"""The channels, by which an app's backend tells the pages at once of what they show. The
app holds a web socket open to Core and sends its events on it, and each page has one
stream, with the channels that it asked for. Core hands an event on as it comes. It keeps
none and knows of none what it is about.
"""

import json
import logging
import threading
from collections.abc import Collection

from pilot_core_client.channels import ChannelEventSchema, RefusedEventSchema
from pilot_core_client.tokens import Caller
from pydantic import ValidationError
from websockets.frames import CloseCode
from websockets.sync.connection import Connection

from app.exceptions import AuthorizationException, InvalidOperationException
from app.services.apps_service import is_name_of
from app.services.sse_connection_manager import SSEConnectionManager, Target
from app.utils.lifecycle_coordinator import (
    LifecycleCoordinatorProtocol,
    LifecycleEvent,
)

logger = logging.getLogger(__name__)

_WAIT_SECONDS = 8.0
"""How long Core's stop waits at most for the ends of the web sockets. One whose app
doesn't answer is cut off sooner (`run_web_socket`)."""


class ChannelsService:
    """Hands the apps' events on to the pages. It ends each web socket as soon as Core
    begins to stop."""

    def __init__(
        self,
        sse_connection_manager: SSEConnectionManager,
        lifecycle_coordinator: LifecycleCoordinatorProtocol,
    ) -> None:
        self._pages = sse_connection_manager
        self._open: set[Connection] = set()
        self._stopping = False
        # Of the two above.
        self._changed = threading.Condition()
        lifecycle_coordinator.register_lifecycle_notification(self._on_lifecycle_event)
        lifecycle_coordinator.register_shutdown_waiter(
            "the apps' web sockets", self._wait_for_the_ends
        )

    def change(
        self,
        request_id: str,
        caller: Caller,
        *,
        add: Collection[str],
        drop: Collection[str],
    ) -> None:
        """Have a page's stream take other channels from here on. One that is both added and
        dropped is added.

        Raises:
            AuthorizationException: The stream is somebody else's
            InvalidOperationException: There is no such stream
        """
        page = self._pages.get_connection_info(request_id)
        if page is not None and page.subject != caller.subject:
            raise AuthorizationException("Only its own page may change a stream")
        # A stream can end at any moment, and a channel that was added to none doesn't
        # count.
        if page is None or not all(
            self._pages.subscribe(request_id, channel) for channel in add
        ):
            raise InvalidOperationException(
                "change the channels of the stream", "it isn't open"
            )
        for channel in set(drop).difference(add):
            self._pages.unsubscribe(request_id, channel)

    def hold(self, app: str, web_socket: Connection) -> None:
        """Hand on what an app sends on its web socket, until that ends.

        Every page's stream ends first. What the app had to say while it had no web socket
        is lost, and the pages, which come back at once, read their data again."""
        with self._changed:
            stopping = self._stopping
            if not stopping:
                self._open.add(web_socket)
        if stopping:
            _go_away(web_socket)
            return
        try:
            ended = self._pages.close_all()
            logger.info(
                "%s has a web socket open, and %d streams of pages end for it",
                app,
                ended,
            )
            for message in web_socket:
                self._hand_on(app, web_socket, message)
        finally:
            logger.info("A web socket of %s has ended", app)
            with self._changed:
                self._open.discard(web_socket)
                self._changed.notify_all()

    def _hand_on(self, app: str, web_socket: Connection, message: str | bytes) -> None:
        try:
            event = _read(app, message)
        except _Dropped as dropped:
            said = dropped.said
            logger.warning(
                "Dropped an event of %s on the channel %.200r: %s",
                app,
                said.channel,
                said.refused,
            )
            # Not by pydantic, which writes no half of a character: a name may be one.
            web_socket.send(json.dumps(said.model_dump(exclude_none=True)))
            return
        self._pages.send_event(
            Target.channel(event.channel), event.data, event.name, "channel"
        )

    def _on_lifecycle_event(self, event: LifecycleEvent) -> None:
        if event != LifecycleEvent.PREPARE_SHUTDOWN:
            return
        with self._changed:
            self._stopping = True
            still_open = list(self._open)
        # Each waits for its app's answer, and none for another.
        for web_socket in still_open:
            threading.Thread(target=_go_away, args=(web_socket,), daemon=True).start()

    def _wait_for_the_ends(self, timeout: float) -> bool:
        with self._changed:
            return self._changed.wait_for(
                lambda: not self._open, min(timeout, _WAIT_SECONDS)
            )


def _go_away(web_socket: Connection) -> None:
    web_socket.close(CloseCode.GOING_AWAY, "Core is stopping")


class _Dropped(Exception):
    """An event goes to no page."""

    def __init__(self, why: str, channel: str | None = None) -> None:
        self.said = RefusedEventSchema(refused=why, channel=channel)
        super().__init__(why)


def _read(app: str, message: str | bytes) -> ChannelEventSchema:
    """The event of an app's that a message is.

    Raises:
        _Dropped: It is none, or is on a channel that isn't the app's
    """
    try:
        said = json.loads(message, parse_constant=_refuse)
    except (ValueError, RecursionError) as error:
        raise _Dropped(f"The message can't be read as JSON: {error}") from error
    try:
        event = ChannelEventSchema.model_validate(said)
    except ValidationError as error:
        wrong = {
            ".".join(map(str, each["loc"])): each["msg"] for each in error.errors()
        }
        readable = isinstance(said, dict) and "channel" not in wrong
        raise _Dropped(
            "The message is no event: "
            + "; ".join(
                f"{field or 'all of it'}: {why}" for field, why in wrong.items()
            ),
            said["channel"] if readable else None,
        ) from error
    if not is_name_of(app, event.channel):
        raise _Dropped(
            f"The name of a channel of {app} begins with {app}/ and goes on behind it",
            event.channel,
        )
    return event


def _refuse(constant: str) -> None:
    """NaN and the two infinities, which Python reads and writes, and no page does."""
    raise ValueError(f"{constant} is no JSON")
