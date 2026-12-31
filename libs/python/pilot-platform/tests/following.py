"""An app made of the library alone, on the server that the apps run on, and somebody who
reads its stream as it comes over HTTP."""

import json
import socket
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import TYPE_CHECKING, Any, NamedTuple

import httpx
from waitress.server import TcpWSGIServer, create_server
from waitress.wasyncore import dispatcher
from werkzeug import Request, Response

from pilot_platform.events.stream import EventStream

if TYPE_CHECKING:
    from _typeshed.wsgi import WSGIApplication

_PATIENCE = httpx.Timeout(10.0)
"""For how long a test waits for the next thing that a stream says."""

SIGN_OF_LIFE = ""
"""What `Reader.next()` gives for one."""


def until(there: Callable[[], bool]) -> None:
    deadline = time.monotonic() + 15
    while not there():
        assert time.monotonic() < deadline, "it did not come in time"
        time.sleep(0.005)


class Told(NamedTuple):
    id: int
    kind: str
    data: Any


class Reader:
    """Reads one open stream."""

    def __init__(self, answer: httpx.Response) -> None:
        self.answer = answer
        self._lines = answer.iter_lines()

    def next(self) -> Told | str | None:
        """What the stream says next: an event, a sign of life, or None at its end."""
        frame = []
        for line in self._lines:
            if line:
                frame.append(line)
            elif frame == [":"]:
                return SIGN_OF_LIFE
            else:
                number, kind, data = frame
                return Told(
                    int(number.removeprefix("id: ")),
                    kind.removeprefix("event: "),
                    json.loads(data.removeprefix("data: ")),
                )
        assert frame == []
        return None

    def next_event(self) -> Told:
        """The next event, whatever signs of life are before it."""
        while (said := self.next()) == SIGN_OF_LIFE:
            pass
        assert isinstance(said, Told)
        return said

    def told_meanwhile(self) -> list[Told]:
        """The events that come within a moment, in which the stream looks for them many
        times and says so."""
        told = []
        until = time.monotonic() + 0.2
        while time.monotonic() < until:
            said = self.next()
            assert said is not None
            if isinstance(said, Told):
                told.append(said)
        return told


class Site:
    """The app's server, at an address of its own."""

    def __init__(self, url: str) -> None:
        self.url = url

    @contextmanager
    def follow(self, after: int | None = 0) -> Iterator[Reader]:
        """None is without a number."""
        params = {} if after is None else {"after": after}
        with httpx.stream("GET", self.url, params=params, timeout=_PATIENCE) as answer:
            yield Reader(answer)


@contextmanager
def serving(stream: EventStream) -> Iterator[Site]:
    @Request.application
    def app(request: Request) -> Response:
        return stream.answer(request.args.get("after", type=int))

    with listening(app) as address:
        try:
            yield Site(f"{address}/events")
        finally:
            stream.end()


@contextmanager
def listening(app: "WSGIApplication", port: int = 0) -> Iterator[str]:
    """An app on a server of its own. It gives the address, whose port is a free one where
    none is asked for."""
    listens = socket.create_server(("127.0.0.1", port))
    host, port = listens.getsockname()
    server = create_server(
        app, sockets=[listens], threads=8, channel_request_lookahead=1
    )
    assert isinstance(server, TcpWSGIServer)
    trigger: Any = server.trigger
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    try:
        yield f"http://{host}:{port}"
    finally:
        # Its own thread closes it, behind the answers that are on their way: another one
        # would take the sockets away from under it.
        trigger.pull_trigger(lambda: dispatcher.close(server))
        until(lambda: not server.active_channels)
        # A pull queues what it is given before it writes to the pipe that wakes the loop.
        # A loop that something else woke would close the pipe before that write.
        pulled = threading.Event()

        def close_the_trigger() -> None:
            pulled.wait()
            trigger.close()

        trigger.pull_trigger(close_the_trigger)
        pulled.set()
        thread.join()
