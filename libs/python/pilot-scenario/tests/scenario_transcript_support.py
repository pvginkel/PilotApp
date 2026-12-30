"""The helpers the scenario's transcript tests share."""

import json
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any

from pilot_scenario import Builder, HomeFile, Scenario
from pilot_scenario.script import (
    Call,
    Carried,
    Compaction,
    Launch,
    Occurrence,
    Prompt,
    Session,
    Tokens,
    ToolUse,
)

UNTIL = datetime(2026, 11, 12, 9, 30, 0, 250_000, tzinfo=UTC)


COUNTING = "6d6212072d4d5b429"


def _lines(file: HomeFile) -> list[dict[str, Any]]:
    return [json.loads(line) for line in file.content.splitlines()]


def _transcripts(builder: Builder) -> list[HomeFile]:
    return [file for file in builder.files() if file.path.endswith(".jsonl")]


def _blocks(line: dict[str, Any], kind: str) -> list[dict[str, Any]]:
    content = line.get("message", {}).get("content")
    if not isinstance(content, list):
        return []
    return [block for block in content if block["type"] == kind]


def _is_boundary(line: dict[str, Any]) -> bool:
    return bool(line["type"] == "system" and line["subtype"] == "compact_boundary")


def _shaped(shape: dict[str, Any]) -> list[dict[str, Any]]:
    """The context parts a request's shape says it sent: its system prompt's
    text and its tools' schemas as JSON, each where it sent any."""
    parts = []
    system = "".join(block["text"] for block in shape["system"])
    if system:
        parts.append({"kind": "system_prompt", "characters": len(system)})
    if shape["tools"]:
        schemas = json.dumps(shape["tools"], separators=(",", ":"))
        parts.append({"kind": "tool_schemas", "characters": len(schemas)})
    return parts


def _resumed() -> Scenario:
    """A thread two processes wrote, in a directory under no checkout,
    hosted by no environment: the second took a queued prompt, and went
    back to the first's Call."""
    return Scenario(
        name="resumed",
        people=("ada",),
        projects=(),
        kinds=(),
        units=(),
        sessions=(
            Session(
                name="resumed",
                directory="/tmp/rides",
                person="ada",
                launches=(
                    Launch(
                        versions=(("claude-code", "2.1.317"),),
                        prompts=(
                            Prompt(
                                at=0,
                                source="typed",
                                characters=20,
                                steps=(
                                    Call(
                                        at=5,
                                        name="the first",
                                        thinking=40,
                                        tokens=Tokens(input=10, output=9),
                                    ),
                                    Call(
                                        at=8,
                                        tokens=Tokens(input=4, output=2),
                                        tools=(ToolUse("Bash", "sleep 600"),),
                                        occurred=(Occurrence(9, "interrupt"),),
                                    ),
                                ),
                            ),
                        ),
                    ),
                    Launch(
                        versions=(("claude-code", "2.1.318"),),
                        prompts=(
                            Prompt(
                                at=41,
                                source="queued",
                                characters=12,
                                steps=(
                                    Call(
                                        at=50,
                                        back_to="the first",
                                        tokens=Tokens(output=3),
                                        occurred=(
                                            Occurrence(51, "api_error", detail="500"),
                                        ),
                                    ),
                                    Compaction(at=52, trigger="manual", before=900),
                                    Call(
                                        at=55,
                                        tokens=Tokens(input=6, output=1),
                                        carried=(Carried("compact_summary", 640),),
                                    ),
                                ),
                            ),
                        ),
                    ),
                ),
            ),
        ),
    )


def _killed() -> Scenario:
    """The resumed thread, its first process killed."""
    scenario = _resumed()
    session = scenario.sessions[0]
    first, later = session.launches
    killed = (replace(first, killed=True), later)
    return replace(scenario, sessions=(replace(session, launches=killed),))
