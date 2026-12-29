"""An app made of the library alone, on the server that the apps run on, and somebody who
reads its stream as it comes over HTTP."""

import json
import socket
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any, NamedTuple

import httpx
from waitress.server import create_server
from werkzeug import Request, Response

from pilot_platform.events.stream import EventStream

_PATIENCE = httpx.Timeout(10.0)
"""For how long a test waits for the next thing that a stream says."""

SIGN_OF_LIFE = ""
"""What `Follower.next()` gives for one."""


class Told(NamedTuple):
    id: int
    kind: str
    data: Any


class Follower:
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
    def follow(self, after: int = 0) -> Iterator[Follower]:
        with httpx.stream(
            "GET", self.url, params={"after": after}, timeout=_PATIENCE
        ) as answer:
            yield Follower(answer)


@contextmanager
def serving(stream: EventStream) -> Iterator[Site]:
    @Request.application
    def app(request: Request) -> Response:
        return stream.answer(int(request.args["after"]))

    listening = socket.create_server(("127.0.0.1", 0))
    host, port = listening.getsockname()
    server = create_server(
        app, sockets=[listening], threads=8, channel_request_lookahead=1
    )
    threading.Thread(target=server.run, daemon=True).start()
    try:
        yield Site(f"http://{host}:{port}/events")
    finally:
        stream.end()
        server.close()
