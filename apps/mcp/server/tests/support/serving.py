"""The servers that run in the suite's own process: the one under test, and a line to an
app, on which a test sees what goes over it."""

import asyncio
import socket
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import NamedTuple

import httpx
import uvicorn
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import Response
from starlette.routing import Route
from starlette.types import ASGIApp

from pilot_tools.calls import Apps
from pilot_tools.clock import REAL_CLOCK, Clock
from pilot_tools.server import build_app
from tests.support.agent import Agent
from tests.support.pair import SECRET, SERVICE

_SECONDS = 60.0


@contextmanager
def served(app: ASGIApp) -> Iterator[str]:
    """Serves an app for the block, and gives its address. Behind the block nobody
    answers there."""
    listening = socket.create_server(("127.0.0.1", 0))
    server = uvicorn.Server(uvicorn.Config(app, log_level="warning"))
    thread = threading.Thread(target=server.run, args=([listening],), daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{listening.getsockname()[1]}"
    finally:
        server.should_exit = True
        thread.join(_SECONDS)
        listening.close()


@contextmanager
def a_server(
    *,
    core_url: str,
    projects_url: str,
    client_id: str = SERVICE,
    client_secret: str = SECRET,
    clock: Clock = REAL_CLOCK,
) -> Iterator[Agent]:
    """The server under test on these two apps for the block, and an agent of its."""
    apps = Apps(
        core_url=core_url,
        projects_url=projects_url,
        client_id=client_id,
        client_secret=client_secret,
    )
    with served(build_app(Agent.token, apps, clock)) as url:
        yield Agent(url)


class Asked(NamedTuple):
    """A call that went over a line."""

    what: str
    """Its method and its address, with what it asks."""
    headers: httpx.Headers


class Line:
    """A line to an app. What is asked at `url` goes on to the app, and the app's own answer
    comes back, neither of them changed."""

    def __init__(self, to: str) -> None:
        self.url = ""
        self.asked: list[Asked] = []
        self.waiting = 0
        """How many calls the line holds now."""
        self.most = 0
        """The most that it held at once."""
        self._to = to
        self._holds = False
        self._due: list[tuple[str, Callable[[], object]]] = []

    @contextmanager
    def holding(self) -> Iterator[None]:
        """A call that comes in the block goes on only behind it, as one that takes the
        app a while."""
        self._holds = True
        try:
            yield
        finally:
            self._holds = False

    def before(self, address: str, do: Callable[[], object]) -> None:
        """Has something done before the next call at an address that ends so goes on."""
        self._due.append((address, do))

    async def _pass_on(self, request: Request) -> Response:
        self.asked.append(
            Asked(
                f"{request.method} {request.url.path}?{request.url.query}".rstrip("?"),
                httpx.Headers(request.headers.raw),
            )
        )
        self.waiting += 1
        self.most = max(self.most, self.waiting)
        while self._holds:
            await asyncio.sleep(0.01)
        self.waiting -= 1
        for due in [each for each in self._due if request.url.path.endswith(each[0])]:
            self._due.remove(due)
            await asyncio.to_thread(due[1])
        async with httpx.AsyncClient(base_url=self._to, timeout=_SECONDS) as app:
            answer = await app.request(
                request.method,
                request.url.path,
                params=request.url.query,
                headers=[each for each in request.headers.raw if each[0] != b"host"],
                content=await request.body(),
            )
        return Response(
            answer.content,
            answer.status_code,
            {"Content-Type": answer.headers["Content-Type"]},
        )


@contextmanager
def a_line(to: str) -> Iterator[Line]:
    """A line to the app at an address, which is there for the block."""
    line = Line(to)
    methods = ["GET", "POST", "PUT"]
    route = Route("/{address:path}", line._pass_on, methods=methods)
    with served(Starlette(routes=[route])) as line.url:
        yield line


def wait_until(holds: Callable[[], bool], what: str) -> None:
    deadline = time.monotonic() + _SECONDS
    while not holds():
        assert time.monotonic() < deadline, f"not within {_SECONDS:.0f} s: {what}"
        time.sleep(0.01)
