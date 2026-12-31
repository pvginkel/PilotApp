"""The server as it answers over HTTP: the set `pilot-projects` at `/mcp`, by MCP's
Streamable HTTP, behind its door, and the health.

It is stateless: each call is a request of its own, and the server holds nothing from one
to the next but its own token."""

import hmac
import json

from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.types import ASGIApp, Receive, Scope, Send

from pilot_tools.calls import Apps
from pilot_tools.clock import REAL_CLOCK, Clock
from pilot_tools.tools.analytics import register_analytics
from pilot_tools.tools.conversations import register_conversations
from pilot_tools.tools.files import register_files
from pilot_tools.tools.items import register_items
from pilot_tools.tools.projects import register_projects
from pilot_tools.tools.repositories import register_repositories
from pilot_tools.tools.work import register_work

NAME = "pilot-projects"

INSTRUCTIONS = (
    "Pilot, the project manager, and its projects. These tools read a project"
    " Pilot manages, its documents and its items, what the projects' work cost"
    " and how it went, and the index of where each repository of the fleet"
    " sits, start a project, and talk to Pilot about one. Load the skill"
    " `kubecoder:pilot-usage` before you use them: it maps a project's files"
    " and says which of them answers which question. A link of Pilot's,"
    " `https://<stage>/projects/<folder>/<path>`, names a project by its folder"
    " and a thing of it by its path: hand it to any tool that asks for a"
    " project, and to `read_file` for the file that holds the thing."
)

PATH = "/mcp"

HEALTH_PATHS = ("/health/healthz", "/health/readyz")
"""Both speak of this process alone. One that spoke of an app would take the server away
with it, and its other tools too."""

_NOT_THE_TOKEN = json.dumps(
    {
        "error": (
            "Cannot call Pilot's projects because the request does not carry"
            " their token"
        ),
        "details": {
            "message": "Send PILOT_PROJECTS_TOKEN as `Authorization: Bearer <token>`"
        },
        "code": "AUTHENTICATION_REQUIRED",
    }
).encode()


class Door:
    """Lets a request in with the fleet's token as its bearer alone, but for the
    health, which is asked for without one."""

    def __init__(self, app: ASGIApp, token: str) -> None:
        self._app = app
        self._token = token.encode()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if (
            scope["type"] != "http"
            or scope["path"] in HEALTH_PATHS
            or hmac.compare_digest(_bearer(scope), self._token)
        ):
            await self._app(scope, receive, send)
            return
        refusal = Response(
            _NOT_THE_TOKEN,
            401,
            {"WWW-Authenticate": "Bearer"},
            media_type="application/json",
        )
        await refusal(scope, receive, send)


def _bearer(scope: Scope) -> bytes:
    """The token that a request has as its bearer, and nothing for one that has none."""
    given = dict(scope["headers"]).get(b"authorization", b"")
    scheme, _, token = given.partition(b" ")
    return token.strip() if scheme == b"Bearer" else b""


async def _is_well(_request: Request) -> Response:
    return JSONResponse({"status": "ok"})


def build_app(token: str, apps: Apps, clock: Clock = REAL_CLOCK) -> Starlette:
    """The server, whose door asks for `token`, and whose tools call `apps` and wait by
    `clock`."""
    server = FastMCP(
        NAME,
        INSTRUCTIONS,
        streamable_http_path=PATH,
        stateless_http=True,
        # The door is what keeps others out, by whatever name the server is called.
        transport_security=TransportSecuritySettings(
            enable_dns_rebinding_protection=False
        ),
    )
    for register in (
        register_projects,
        register_items,
        register_work,
        register_files,
        register_repositories,
        register_analytics,
    ):
        register(server, apps)
    register_conversations(server, apps, clock)
    for path in HEALTH_PATHS:
        server.custom_route(path, methods=["GET"])(_is_well)
    app = server.streamable_http_app()
    app.add_middleware(Door, token=token)
    return app
