"""The server that a stage runs: waitress, which gives a route the socket of its request
under the name that Flask's own server has for it, for a web socket
(`app/utils/web_socket.py`)."""

from typing import Any
from wsgiref.types import WSGIApplication, WSGIEnvironment

from paste.translogger import TransLogger  # type: ignore[import-untyped]
from waitress.channel import HTTPChannel
from waitress.server import BaseWSGIServer, MultiSocketServer, create_server
from waitress.task import WSGITask


def make_production_server(
    app: WSGIApplication, *, host: str, port: int, threads: int
) -> BaseWSGIServer | MultiSocketServer:
    """The server for the app. It listens already, and answers once it runs."""
    listening: dict[int, Any] = {}
    server = create_server(
        TransLogger(app, setup_console_handler=False),
        listening,
        host=host,
        port=port,
        threads=threads,
        # Keep reading a channel while its request runs, so a client
        # that closes is seen at once: an SSE stream then ends on its
        # next write, a heartbeat at the latest, not the third
        channel_request_lookahead=1,
        trusted_proxy="*",
        trusted_proxy_count=1,
        trusted_proxy_headers="x-forwarded-for x-forwarded-proto x-forwarded-host",
    )
    # A host with several addresses has a server for each, under the one it returns.
    for each in listening.values():
        if isinstance(each, BaseWSGIServer):
            each.channel_class = _Channel
    return server


class _Task(WSGITask):
    def get_environment(self) -> WSGIEnvironment:
        environ = super().get_environment()
        environ["werkzeug.socket"] = self.channel.socket
        return environ


class _Channel(HTTPChannel):
    task_class = _Task

    def readable(self) -> bool:
        # Behind a request for a web socket comes what is the web socket's. Where the
        # route refuses it, the connection goes on with the next request.
        asked = any(map(_asks_for_a_web_socket, tuple(self.requests)))
        return not asked and super().readable()


def _asks_for_a_web_socket(request: Any) -> bool:
    asked: str = request.headers.get("UPGRADE", "")
    return asked.lower() == "websocket"
