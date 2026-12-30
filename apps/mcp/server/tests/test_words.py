"""What an agent reads before it calls a tool, held word for word (`tests/words/`). It
needs neither app."""

import re
from typing import Any

import pytest

from tests.support.agent import Agent
from tests.words import INSTRUCTIONS, TOOLS

_OF_THE_INSIDE = re.compile(r"\b(brain|stor(e|es|ed|ing)|record\w*|trees?)\b", re.I)
"""Pilot's own words for its inside, which mean nothing to an agent of the fleet."""


def _on_one_line(text: str | None) -> str:
    return " ".join((text or "").split())


def test_each_tool_has_its_words(alone: Agent) -> None:
    said = {
        tool.name: (
            tool.inputSchema,
            tool.outputSchema,
            _on_one_line(tool.description),
        )
        for tool in alone.tools()
    }

    assert said == TOOLS


def test_the_set_is_pilot_projects_with_its_instructions(alone: Agent) -> None:
    opening = alone.opening()

    assert opening.serverInfo.name == "pilot-projects"
    assert opening.instructions == INSTRUCTIONS


def test_no_tool_is_loaded_before_a_session_looks_for_it(alone: Agent) -> None:
    # Claude Code loads one with a mark in its `_meta` as each session starts (P-403).
    assert [tool.name for tool in alone.tools() if tool.meta] == []


@pytest.mark.parametrize("tool", TOOLS)
def test_a_description_begins_with_the_projects_that_pilot_manages(tool: str) -> None:
    # An agent looks a tool up by its description, and has many that read files or lists.
    _, _, description = TOOLS[tool]

    assert re.search(r"\bprojects? Pilot manages\b", description.partition(",")[0])


def _texts(schema: Any) -> list[str]:
    """Every text in a schema: its descriptions, its titles, its names and its values."""
    if isinstance(schema, dict):
        return [*schema, *_texts([*schema.values()])]
    if isinstance(schema, list):
        return [text for each in schema for text in _texts(each)]
    return [schema] if isinstance(schema, str) else []


def test_no_word_is_one_of_pilots_inside() -> None:
    said = [INSTRUCTIONS, *_texts([[*words] for words in TOOLS.values()])]

    assert [text for text in said if _OF_THE_INSIDE.search(text)] == []
