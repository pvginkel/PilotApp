"""The tools' calls to Pilot's apps, and what an agent is told where one goes wrong."""

import asyncio
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor

from mcp.server.fastmcp import Context
from mcp.server.fastmcp.exceptions import ToolError
from mcp.server.session import ServerSession
from pilot_core_client.core import Core
from pilot_core_client.errors import RefusedError as CoreRefusedError
from pilot_core_client.errors import UnavailableError as CoreUnavailableError
from pilot_core_client.kept import KeptToken
from pilot_projects_client.calls import (
    ENVIRONMENT_HEADER,
    SECONDS,
    SESSION_HEADER,
    Call,
    Projects,
)
from pilot_projects_client.errors import NotLetInError, RefusedError, UnavailableError
from starlette.requests import Request

from pilot_tools.unpackaged import UnpackagedCalls

CALLS_AT_ONCE = 64
"""How many calls may wait for an app at the same time, each on a thread of its own. The
next one waits for one of them to end. A client package keeps up to 100 connections."""

ToolCall = Context[ServerSession, object, Request]
"""An agent's call of a tool, as the tool is given it."""


class Apps:
    """Pilot's apps, as the tools call them: with this server's own token, and with the
    environment and the session that the agent's call says it comes from."""

    def __init__(
        self, *, core_url: str, projects_url: str, client_id: str, client_secret: str
    ) -> None:
        core = Core(core_url)
        self._token = KeptToken(lambda: core.app_token(client_id, client_secret))
        self._threads = ThreadPoolExecutor(CALLS_AT_ONCE, "calls")
        self.projects = Projects(projects_url)
        self.unpackaged = UnpackagedCalls(projects_url)

    async def answer[Answer](
        self,
        tool_call: ToolCall,
        ask: Callable[[Call], Answer],
        *,
        seconds: float = SECONDS,
    ) -> Answer:
        """What an app answers to `ask`, which makes the call and blocks until then. The
        server goes on with its other calls meanwhile.

        Raises:
            ToolError: the app refuses it, in the app's own words, or there is no answer.
        """
        request = tool_call.request_context.request
        # Each call comes by HTTP, and so with its request.
        assert request is not None
        environment = request.headers.get(ENVIRONMENT_HEADER)
        session = request.headers.get(SESSION_HEADER)

        def asked() -> Answer:
            try:
                return ask(Call(self._own_token(), environment, session, seconds))
            except (NotLetInError, RefusedError) as refusal:
                raise ToolError(refusal.words) from refusal
            except UnavailableError as error:
                raise ToolError(
                    f"Cannot do this while Projects gives no answer of use. {error}"
                ) from error

        return await asyncio.get_running_loop().run_in_executor(self._threads, asked)

    def _own_token(self) -> str:
        try:
            return self._token.token()
        except CoreRefusedError as refusal:
            raise ToolError(
                "Cannot do this, since Core refuses the name or the secret of the MCP"
                f" server. {refusal}"
            ) from refusal
        except CoreUnavailableError as error:
            raise ToolError(
                "Cannot do this while Core gives the MCP server no token for its calls."
                f" {error}"
            ) from error
