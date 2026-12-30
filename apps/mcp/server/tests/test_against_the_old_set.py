"""That an agent meets what it meets in the set of today, which Projects' own process
serves: the same question to both, as one service and from one environment. It goes with
that set. So whatever it holds is held by a test of this app's own too, and nothing else
uses it."""

import re
from collections.abc import Iterator
from dataclasses import replace
from typing import Any

import httpx
import pytest
from mcp.types import CallToolResult

from tests.support import processes
from tests.support.agent import Agent
from tests.support.fleet import Fleet
from tests.support.pair import SECRET, SERVICE, Pair
from tests.support.processes import PROJECTS, Server


@pytest.fixture(scope="module")
def old(pair: Pair) -> Iterator[Agent]:
    """The same agent at the old set."""

    def server(port: int) -> Server:
        return Server(
            ["uv", "run", "python", "-m", "pilot_mcp"],
            {
                "PILOT_MCP_HOST": "127.0.0.1",
                "PILOT_MCP_PORT": str(port),
                "PILOT_MCP_API_URL": pair.projects.url,
                "PILOT_MCP_CORE_URL": pair.core.url,
                "PILOT_MCP_PROJECTS_TOKEN": Agent.token,
                "PILOT_MCP_SERVICE_CLIENT_ID": SERVICE,
                "PILOT_MCP_SERVICE_CLIENT_SECRET": SECRET,
            },
        )

    with processes.running(PROJECTS, server, says="Uvicorn running on ") as url:
        yield Agent(url, path="/mcp/projects")


def _said(result: CallToolResult) -> dict[str, Any]:
    """All of a tool's answer, but for the version of pydantic, of which each app has its
    own: the address that it gives for a wrong argument has it."""
    said = result.model_dump(mode="json")
    for block in said["content"]:
        block["text"] = re.sub(r"(?<=pydantic\.dev/)[\d.]+", "…", block["text"])
    return said


def test_the_door_refuses_in_the_same_words(agent: Agent, old: Agent) -> None:
    refusals = [
        httpx.post(f"{each.url}{each.path}", json={}, headers={"Authorization": "none"})
        for each in (agent, old)
    ]

    [new_one, old_one] = [
        (each.status_code, each.headers["WWW-Authenticate"], each.content)
        for each in refusals
    ]
    assert new_one == old_one


def test_the_set_opens_in_the_same_way(agent: Agent, old: Agent) -> None:
    assert agent.opening() == old.opening()


def test_the_words_of_a_tool_are_the_same(agent: Agent, old: Agent) -> None:
    olds = {tool.name: tool for tool in old.tools()}

    for tool in agent.tools():
        assert tool == olds[tool.name]


@pytest.mark.parametrize(
    "asked", [{}, {"archived": True}, {"archived": "sideways"}, {"archived": None}]
)
def test_the_projects_are_listed_the_same(
    agent: Agent, old: Agent, fleet: Fleet, asked: dict[str, Any]
) -> None:
    fleet.project(state="draft")
    fleet.project(name="Lamps on the quay", paused=True)
    fleet.project(name="The old boat shed", archived=True)

    new_one, old_one = [each.call("list_projects", **asked) for each in (agent, old)]

    assert _said(new_one) == _said(old_one)


def test_a_call_from_nowhere_is_answered_the_same(agent: Agent, old: Agent) -> None:
    new_one, old_one = [
        replace(each, environment=None, session=None).call("list_projects")
        for each in (agent, old)
    ]

    assert not new_one.isError
    assert _said(new_one) == _said(old_one)
