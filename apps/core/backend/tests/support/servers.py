"""Each of the two servers that Core runs on, on a port of its own: a stage's, by what
`run.py` makes it with, and Flask's own, which the dev stack and the suites run."""

import socket
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from traceback import walk_tb
from typing import Any

import httpx
from waitress.wasyncore import dispatcher
from werkzeug.serving import WSGIRequestHandler, make_server

from app.utils.production_server import make_production_server

THREADS = 4
"""How many the stage's server has here. Flask's own makes one for each connection."""


def until(there: Callable[[], bool], what: str = "it") -> None:
    deadline = time.monotonic() + 15
    while not there():
        assert time.monotonic() < deadline, f"{what} did not come in time"
        time.sleep(0.005)


@contextmanager
def on_the_stages_server(app: Any) -> Iterator[str]:
    """Gives the address."""
    server: Any = make_production_server(app, host="127.0.0.1", port=0, threads=THREADS)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.effective_port}"
    finally:
        # Its own thread closes it, behind the answers that are on their way: another one
        # would take the sockets away from under it.
        server.trigger.pull_trigger(lambda: dispatcher.close(server))
        until(lambda: not server.active_channels, "the end of the connections")
        # It closes the pipe that wakes it too. A pull queues what it is given and only then
        # writes to that pipe, which a thread that is awake already would have closed by
        # then. It needs the lock for what is queued, so here it closes behind the write.
        with server.trigger.lock:
            server.trigger.thunks.append(server.trigger.close)
            server.trigger.pull_trigger()
        thread.join()
        server.task_dispatcher.shutdown()


class _FlasksHandler(WSGIRequestHandler):
    """Behind its answer it reads what is left on the line, with a selector that it leaves
    open where the line is reset meanwhile. This closes it, so that a test can hold an
    open selector against the app."""

    def connection_dropped(self, error: BaseException, environ: Any = None) -> None:
        for frame, _ in walk_tb(error.__traceback__):
            if frame.f_globals["__name__"] == WSGIRequestHandler.__module__:
                selector = frame.f_locals.get("selector")
                if selector is not None:
                    selector.close()


@contextmanager
def on_flasks_own_server(app: Any) -> Iterator[str]:
    """Gives the address."""
    server = make_server(
        "127.0.0.1", 0, app, threaded=True, request_handler=_FlasksHandler
    )
    thread = threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.port}"
    finally:
        server.shutdown()
        thread.join()
        server.server_close()


SERVERS = {"stage": on_the_stages_server, "flask": on_flasks_own_server}

KEY = "dGhlIHNhbXBsZSBub25jZQ=="


def opened_by_hand(address: str, headers: dict[str, str]) -> socket.socket:
    """The line of a web socket on which nobody says or answers anything by itself."""
    url = httpx.URL(address)
    line = socket.create_connection((url.host, url.port), timeout=10)
    asked = {
        "Host": url.host,
        "Connection": "Upgrade",
        "Upgrade": "websocket",
        "Sec-WebSocket-Key": KEY,
        "Sec-WebSocket-Version": "13",
        **headers,
    }
    line.sendall(
        "\r\n".join(
            [
                f"GET {url.raw_path.decode()} HTTP/1.1",
                *(f"{name}: {value}" for name, value in asked.items()),
                "",
                "",
            ]
        ).encode()
    )
    assert line.recv(4096).startswith(b"HTTP/1.1 101 ")
    return line
