"""What an app's backend sends its events to the pages with: it holds the web socket to Core
open, and opens it again where it is lost.

An event may be missed. One that the app has while no web socket is open is dropped, and
nothing is missed in silence by it: with each that opens Core has every page read its data
again, and what was dropped is of a change that the app had saved by then.

That none is open is a problem of the app's, `core_channels`, for an app that has its health
service told of it: from the start until the first is open, and from each loss until the next
is."""

import json
import logging
import threading
import time
from collections import deque
from collections.abc import Callable
from contextlib import suppress
from typing import Any

from pydantic import ValidationError
from websockets.exceptions import ConnectionClosed, InvalidStatus, WebSocketException
from websockets.sync.client import ClientConnection, connect

from pilot_core_client.channels import (
    MAX_MESSAGE_BYTES,
    ChannelEventSchema,
    RefusedEventSchema,
)
from pilot_core_client.core import Core, core_refuses
from pilot_core_client.errors import RefusedError, UnavailableError

logger = logging.getLogger(__name__)

# The library writes the app's token to its log at DEBUG. What it says of an end stands in
# this module's own line.
_library_logger = logging.getLogger(f"{__name__}.websockets")
_library_logger.setLevel(logging.CRITICAL)

RETRY_SECONDS = 2.0
"""How long after a try that opened no web socket the next one is, however often it fails.
It costs no page anything, and a page is back about as soon once Core is."""

FIRST_PAUSE_SECONDS = 1.0
LONGEST_PAUSE_SECONDS = 30.0
"""How long after a web socket that ended the next one is opened. Each opening has every page
read its data again, so it is twice as long each time, from the first of these to the
second."""

STOOD_SECONDS = 60.0
"""For how long a web socket has to have been open for that pause to be the first one again."""

PING_SECONDS = 20.0
"""How often Core is pinged, and how long it has to answer. It is also how long it may take
one message to go out."""

ROOM_BYTES = 8 * MAX_MESSAGE_BYTES
"""How much may wait to go out. Where more comes, Core takes the events too slowly, and a new
web socket is opened in place of this one."""

STOP_SECONDS = 5.0
"""How long `stop()` waits at most."""

PROBLEM = "core_channels"
"""The name of the problem that the web socket isn't open."""

_OPEN_SECONDS = 5.0
_CLOSE_SECONDS = 5.0

_AWAY = "Core is away"


def _tell_nobody(*_: str) -> None:
    pass


class _Outbox:
    """What is to go out on one web socket, from before it opens until it ends."""

    def __init__(self) -> None:
        self.messages: deque[str] = deque()
        self.bytes = 0
        self.is_open = False
        self.overran = False


class ChannelSender:
    """Sends an app's events to the channels. An app makes one for its process.

    From `start()` until `stop()` it holds the web socket open, on a thread of its own.
    Neither starting nor sending waits for Core, and neither fails without it. It may be
    called from any thread."""

    def __init__(
        self,
        core: Core,
        app: str,
        *,
        token: Callable[[], str] | None = None,
        report_problem: Callable[[str, str], None] = _tell_nobody,
        end_problem: Callable[[str], None] = _tell_nobody,
        retry: float = RETRY_SECONDS,
        first_pause: float = FIRST_PAUSE_SECONDS,
        longest_pause: float = LONGEST_PAUSE_SECONDS,
        stood: float = STOOD_SECONDS,
        ping: float = PING_SECONDS,
        room: int = ROOM_BYTES,
    ) -> None:
        """`app` is the app's name in Core's list, with which each of its channels begins.
        `token` gives its own token and is asked for one at each opening, `KeptToken.token`
        for an app. It is None where nobody signs in.

        `report_problem` takes the name of the problem and what is wrong, in words, and
        `end_problem` the name of one that is over. They are the app's health service's. The
        problem is reported again at each try that fails."""
        self._url = core.channels_url(app)
        self._token = token
        self._report_problem = report_problem
        self._end_problem = end_problem
        self._retry = retry
        self._first_pause = first_pause
        self._longest_pause = longest_pause
        self._stood = stood
        self._ping = ping
        self._room = room
        self._thread = threading.Thread(
            target=self._run, name="core-channels", daemon=True
        )
        # What the log was last told of a web socket that isn't open, None while one is.
        self._said: str | None = None

        self._changed = threading.Condition()
        # Of the two below, and of what is in the outbox. Without one, what comes is dropped.
        self._outbox: _Outbox | None = None
        self._stopping = False

    @property
    def is_open(self) -> bool:
        """Whether the web socket is open, for the app's health."""
        with self._changed:
            return self._outbox is not None and self._outbox.is_open

    def start(self) -> None:
        self._report_problem(PROBLEM, "The web socket to Core is not open yet")
        self._thread.start()

    def stop(self, within: float = STOP_SECONDS) -> None:
        """Send what still waits, and end the web socket. What comes from here on is
        dropped. It is back once that is done, or after so many seconds."""
        with self._changed:
            self._stopping = True
            self._changed.notify_all()
        if self._thread.is_alive():
            self._thread.join(within)

    def send(self, channel: str, name: str, data: Any) -> bool:
        """Send an event, or drop it where no web socket is open: `name` is what happened,
        and `data` any JSON. The app calls it once the change is saved that it tells of.

        One that is larger than a message may be is dropped too, and is in the log, as one
        that Core drops is, with Core's words. The answer is then False, open or not, so
        that the app can send a smaller one in its place."""
        event = ChannelEventSchema(channel=channel, name=name, data=data)
        # Every character of it is one byte. Half of a character can go out so too.
        message = json.dumps(dict(event))
        if len(message) > MAX_MESSAGE_BYTES:
            logger.warning(
                "Dropped an event on the channel %.200r: it makes a message of %d bytes,"
                " and Core takes %d",
                channel,
                len(message),
                MAX_MESSAGE_BYTES,
            )
            return False
        with self._changed:
            outbox = self._outbox
            if outbox is None or self._stopping:
                return True
            if outbox.bytes + len(message) > self._room:
                outbox.overran = True
                self._outbox = None
            else:
                outbox.messages.append(message)
                outbox.bytes += len(message)
            self._changed.notify_all()
        return True

    def _run(self) -> None:
        behind_one = self._first_pause
        while True:
            open_for = self._hold_one()
            if open_for is None:
                pause = self._retry
            else:
                if open_for >= self._stood:
                    behind_one = self._first_pause
                pause = behind_one
                behind_one = min(2 * behind_one, self._longest_pause)
            with self._changed:
                if self._changed.wait_for(lambda: self._stopping, pause):
                    return

    def _hold_one(self) -> float | None:
        """Open a web socket and hold it until it ends. Gives for how many seconds it was
        open, and None where none opened."""
        outbox = _Outbox()
        opened_at: float | None = None
        try:
            with self._connected(outbox) as web_socket:
                opened_at = time.perf_counter()
                # Without it a Core that takes nothing would hold a message forever, and
                # with it the pings.
                web_socket.socket.settimeout(self._ping)
                self._begin(outbox, web_socket)
                while True:
                    _hear(web_socket.recv())
        except Exception as error:
            with self._changed:
                self._outbox = None
                self._changed.notify_all()
                stopping = self._stopping
            if not stopping:
                self._say(error, outbox)
        return None if opened_at is None else time.perf_counter() - opened_at

    def _connected(self, outbox: _Outbox) -> ClientConnection:
        headers = {}
        if self._token is not None:
            headers["Authorization"] = f"Bearer {self._token()}"
        with self._changed:
            # Not only once it is open: Core ends the pages' streams a moment before this
            # side knows that it is, and what is dropped behind that nobody reads again.
            self._outbox = outbox
        try:
            return connect(
                self._url,
                additional_headers=headers,
                compression=None,
                open_timeout=_OPEN_SECONDS,
                close_timeout=_CLOSE_SECONDS,
                ping_interval=self._ping,
                ping_timeout=self._ping,
                logger=_library_logger,
            )
        except InvalidStatus as error:
            answer = error.response
            if 400 <= answer.status_code < 500:
                # Anybody else's answer, as the page server's, is that of a Core that is away.
                with suppress(ValidationError):
                    raise core_refuses(answer.status_code, answer.body) from error
            raise

    def _begin(self, outbox: _Outbox, web_socket: ClientConnection) -> None:
        self._said = None
        logger.info("The web socket to Core is open")
        with self._changed:
            outbox.is_open = True
        self._end_problem(PROBLEM)
        # What Core says is read meanwhile, on this thread.
        threading.Thread(
            target=self._send_out,
            args=(outbox, web_socket),
            name="core-channels-out",
            daemon=True,
        ).start()

    def _send_out(self, outbox: _Outbox, web_socket: ClientConnection) -> None:
        """Send what comes into the outbox, and end the web socket behind the last of it."""
        with web_socket, suppress(ConnectionClosed):
            while (message := self._next(outbox)) is not None:
                web_socket.send(message)

    def _next(self, outbox: _Outbox) -> str | None:
        """The next message, once there is one, and None where the web socket is to end."""
        with self._changed:
            self._changed.wait_for(
                lambda: outbox.messages or self._stopping or self._outbox is not outbox
            )
            if not outbox.messages or self._outbox is not outbox:
                return None
            message = outbox.messages.popleft()
            outbox.bytes -= len(message)
            return message

    def _say(self, error: Exception, outbox: _Outbox) -> None:
        """Say why no web socket is open: as the app's problem each time, and in the log once
        that one was lost or that Core is away, and beside that once each thing that doesn't
        go by itself."""
        its_own = not isinstance(
            error, (UnavailableError, RefusedError, OSError, WebSocketException)
        )
        why = _in_words(error)
        if outbox.is_open and outbox.overran:
            why = "Core takes the events more slowly than they come"
        self._report_problem(PROBLEM, f"The web socket to Core is not open: {why}")
        if outbox.is_open:
            logger.warning(
                "The web socket to Core is lost, and events are dropped until it is back: %s",
                why,
                exc_info=error if its_own else None,
            )
            self._said = _AWAY
            return
        said = why if its_own or isinstance(error, RefusedError) else _AWAY
        if said != self._said and (said != _AWAY or self._said is None):
            logger.warning(
                "Cannot open the web socket to Core, and events are dropped until it is"
                " open: %s",
                why,
                exc_info=error if its_own else None,
            )
        self._said = said


def _hear(message: str | bytes) -> None:
    """What Core says of an event that it dropped goes to the app's log."""
    try:
        said = RefusedEventSchema.model_validate(json.loads(message))
    except ValueError:
        # A newer Core may say something else too.
        logger.warning("Core said what this app can't read: %.200r", message)
        return
    logger.warning(
        "Core dropped an event on the channel %.200r: %s", said.channel, said.refused
    )


def _in_words(error: Exception) -> str:
    words = f"{type(error).__name__}: {error}"
    if isinstance(error, WebSocketException) and error.__cause__ is not None:
        words += f" ({error.__cause__!r})"
    return words
