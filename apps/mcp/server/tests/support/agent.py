"""An agent of the fleet: a session of Claude Code's as an MCP server sees it, with a real
MCP client over HTTP."""

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import timedelta
from typing import Any, ClassVar

import httpx
from mcp.client.session import ClientSession
from mcp.client.streamable_http import streamable_http_client
from mcp.types import CallToolResult, InitializeResult, TextContent, Tool

_SECONDS = 60.0

Progress = tuple[float, float | None, str | None]
"""What a tool tells its caller meanwhile: how far it is, of how much, and in words."""


@dataclass(frozen=True)
class Agent:
    """One that calls the server at `url`, from an environment and a session, each none
    where it doesn't say it."""

    url: str
    path: str = "/mcp"
    environment: str | None = "example-harbour-1a2b3c"
    session: str | None = "tides"

    token: ClassVar = "the-token-of-the-fleet"
    """What it knocks with at the door."""

    def headers(self) -> dict[str, str]:
        """What its entry for the server sends with every request."""
        said = {
            "Authorization": f"Bearer {self.token}",
            "X-Pilot-Environment": self.environment,
            "X-Pilot-Session": self.session,
        }
        return {name: value for name, value in said.items() if value is not None}

    def answer(self, tool: str, **arguments: Any) -> dict[str, Any]:
        """What a tool answers a good call."""
        result = self.call(tool, **arguments)
        assert not result.isError, result.content
        assert result.structuredContent is not None
        return result.structuredContent

    def error(self, tool: str, **arguments: Any) -> str:
        """What a tool says where the call goes wrong, behind the words that the SDK
        puts before each."""
        result = self.call(tool, **arguments)
        assert result.isError, result.structuredContent
        [said] = result.content
        assert isinstance(said, TextContent)
        before = f"Error executing tool {tool}: "
        assert said.text.startswith(before)
        return said.text.removeprefix(before)

    def call(self, tool: str, **arguments: Any) -> CallToolResult:
        return self._in_a_session(lambda session: session.call_tool(tool, arguments))

    def answer_with_progress(
        self, tool: str, **arguments: Any
    ) -> tuple[dict[str, Any], list[Progress]]:
        """What a tool answers a good call, and what it told of itself before that."""
        told: list[Progress] = []

        async def hears(
            progress: float, total: float | None, message: str | None
        ) -> None:
            told.append((progress, total, message))

        result = self._in_a_session(
            lambda session: session.call_tool(tool, arguments, progress_callback=hears)
        )
        assert not result.isError, result.content
        assert result.structuredContent is not None
        return result.structuredContent, told

    def tools(self) -> list[Tool]:
        return self._in_a_session(lambda session: session.list_tools()).tools

    def opening(self) -> InitializeResult:
        """What the server says of itself as a session begins."""
        said: list[InitializeResult] = []

        async def nothing_more(_session: ClientSession) -> None: ...

        self._in_a_session(nothing_more, said.append)
        [opening] = said
        return opening

    def _in_a_session[Answer](
        self,
        do: Callable[[ClientSession], Awaitable[Answer]],
        opened: Callable[[InitializeResult], None] = lambda _opening: None,
    ) -> Answer:
        async def session() -> Answer:
            async with (
                httpx.AsyncClient(headers=self.headers(), timeout=_SECONDS) as http,
                streamable_http_client(f"{self.url}{self.path}", http_client=http) as (
                    read,
                    write,
                    _,
                ),
                # Else a call that is never answered keeps its test waiting for good.
                ClientSession(read, write, timedelta(seconds=_SECONDS)) as session,
            ):
                opened(await session.initialize())
                return await do(session)

        return asyncio.run(session())
