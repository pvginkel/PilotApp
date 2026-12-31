"""What the tools on the dashboard's data share: how an answer reaches a session, and which
tool a refusal sends an agent to."""

import json
from typing import Any

import httpx
import pytest
from mcp.types import TextContent

from tests.support.agent import Agent
from tests.support.fleet import Fleet
from tests.support.pair import SERVICE, Pair


@pytest.mark.parametrize(
    ("tool", "asked", "address"),
    [
        ("find_work", {"words": "Halve the stew"}, "things"),
        (
            "query_analytics",
            {"state": "t=all&by=call&m=cost.sum&m=misses.sum", "rows": 500},
            "words",
        ),
        ("describe_analytics", {"part": "measures"}, "master-data"),
    ],
)
def test_an_answer_reaches_a_session_in_as_many_bytes_as_the_dashboard_counted(
    agent: Agent, pair: Pair, tool: str, asked: dict[str, Any], address: str
) -> None:
    result = agent.call(tool, **asked)

    [text] = result.content
    assert isinstance(text, TextContent)
    sent = httpx.get(
        f"{pair.projects.url}/api/projects/dashboard/{address}",
        params=asked,
        headers={"Authorization": f"Bearer {pair.core.token_of(SERVICE)}"},
        timeout=60,
    ).raise_for_status()
    assert text.text == sent.text
    assert len(text.text.encode()) <= 16_384
    assert json.loads(text.text) == result.structuredContent


def test_what_is_left_of_a_digest_reaches_it_as_compactly(
    agent: Agent, fleet: Fleet
) -> None:
    box = fleet.scenarios["tally"]["recipe-box"]

    result = agent.call("analyze_work", thing=f"project:{box.id}")

    [text] = result.content
    assert isinstance(text, TextContent)
    assert text.text == json.dumps(
        result.structuredContent, ensure_ascii=False, separators=(",", ":")
    )


@pytest.mark.parametrize(
    ("tool", "asked", "sent_to"),
    [
        ("find_work", {"words": "stew", "kind": "erand"}, '"dimensions"'),
        ("query_analytics", {"state": "by=phases"}, '"dimensions"'),
        ("query_analytics", {"state": "c=modle:x"}, '"dimensions"'),
        ("query_analytics", {"state": "m=cots.sum"}, '"measures"'),
        ("query_analytics", {"state": "ev=x"}, '"values", dimension="event_kind"'),
        ("query_analytics", {"state": "it=event,x:1"}, '"values", dimension="event_'),
        ("query_analytics", {"state": "c=model:x"}, '"values", dimension="model"'),
        ("describe_analytics", {"part": "values"}, '"values", dimension="model"'),
        ("describe_analytics", {"part": "time", "words": "x"}, '"values", dimension='),
        (
            "load_workflow_views",
            {
                "views": [{"key": "legs", "name": "Legs", "state": "m=r:x&by=phases"}],
                "ratios": [],
            },
            '"dimensions"',
        ),
    ],
)
def test_a_refusal_sends_an_agent_to_the_tool_that_it_has(
    agent: Agent, tool: str, asked: dict[str, Any], sent_to: str
) -> None:
    refusal = agent.error(tool, **asked)

    assert f"describe_analytics({sent_to}" in refusal
    assert "describe_data" not in refusal


def test_what_the_agent_wrote_itself_is_told_as_it_wrote_it(agent: Agent) -> None:
    refusal = agent.error("find_work", words="stew", kind="describe_data")

    assert refusal.startswith('Cannot find work of the kind "describe_data" because')
