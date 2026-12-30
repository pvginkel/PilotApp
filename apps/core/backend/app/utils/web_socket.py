"""A route's web socket, on each of the two servers that Core runs on: a stage's
(`app/utils/production_server.py`) and Flask's own."""

import socket
from collections.abc import Callable
from contextlib import suppress
from http import HTTPStatus

from flask import request
from flask.wrappers import Response
from websockets.datastructures import Headers
from websockets.exceptions import ConnectionClosed
from websockets.http11 import Request
from websockets.protocol import State
from websockets.server import ServerProtocol
from websockets.sync.connection import Connection

from app.exceptions import ValidationException


def run_web_socket(
    handle: Callable[[Connection], None],
    *,
    max_size: int,
    ping_seconds: float = 20,
    close_seconds: float = 5,
) -> Response:
    """Open the web socket that the request asks for, and have `handle` hold it until it is
    done or the other side is gone.

    A route calls it, one whose rule says `websocket=True`, and returns what it gives back.
    Whatever refuses the caller comes before it, and is a plain answer. The request lasts
    as long as the web socket does, and has a thread of the server's for that time.

    Args:
        handle: Holds the web socket. Its return ends the web socket. Where it still reads
            or writes once the other side has ended it, or is gone, it is left by
            `ConnectionClosed`, which goes no further than here. Any other error of its own
            ends the web socket with 1011, and is the request's.
        max_size: The most bytes of one message. A larger one ends the web socket with 1009.
        ping_seconds: How often the other side is pinged, and how long it has to answer.
        close_seconds: How long the other side has to answer the end.
    """
    # Open from the start, since the server has read the request already: what comes next
    # on the line is the web socket's.
    protocol = ServerProtocol(state=State.OPEN, max_size=max_size)
    accepted = protocol.accept(
        Request(request.path, Headers(request.headers.items()), request.method)
    )
    if accepted.status_code != HTTPStatus.SWITCHING_PROTOCOLS:
        raise ValidationException(
            f"Cannot open a web socket because of the request: {protocol.handshake_exc}"
        )

    line: socket.socket = request.environ["werkzeug.socket"]
    try:
        # The web socket closes the socket it has, and the server's own is the server's to
        # close: waitress ends altogether where a socket of its connections is closed
        # behind its back.
        with line.dup() as its_own:
            its_own.setblocking(True)
            its_own.sendall(accepted.serialize())
            with (
                suppress(ConnectionClosed),
                Connection(
                    its_own,
                    protocol,
                    ping_interval=ping_seconds,
                    ping_timeout=ping_seconds,
                    close_timeout=close_seconds,
                ) as web_socket,
            ):
                web_socket.start_keepalive()
                handle(web_socket)
    finally:
        # The server writes the answer all the same, and this has it go nowhere. Flask's
        # own server would also wait there for the other side to stop talking.
        with suppress(OSError):
            line.shutdown(socket.SHUT_RDWR)
    return Response(status=HTTPStatus.SWITCHING_PROTOCOLS)
