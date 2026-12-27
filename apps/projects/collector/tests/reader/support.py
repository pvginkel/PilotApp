"""The helpers the reader's tests share."""

from pathlib import Path

from pilot_collection.publication import PublicationSchema, PublishedToolCallSchema

from pilot_collector.reader import read
from tests import support
from tests.support import (
    DIRECTORY,
    Line,
    assistant,
    attached,
    filed,
    instructions,
    linked,
    loaded,
    requesting,
    result,
    retried,
    typed,
    user,
)

INTERRUPTED = "[Request interrupted by user for tool use]"


"""Claude Code's words for the result of a tool call the person interrupted."""


SETTINGS = support.settings()


LOOM = {
    "name": "Weave",
    "description": "Weave a row of the cloth.",
    "input_schema": {"type": "object", "properties": {"row": {"type": "integer"}}},
}


"""A tool a request sends."""


def _read(projects: Path, lines: list[Line] | bytes) -> PublicationSchema:
    """The publication of a main thread's file holding `lines`."""
    return read(filed(projects, lines), SETTINGS).publication


def _tool_call(projects: Path, *lines: Line) -> PublishedToolCallSchema:
    """The one tool call of a main thread's file that holds a prompt and
    `lines`."""
    (asked,) = _tool_calls(_read(projects, [typed(0), *lines]))
    return asked


def _tool_calls(publication: PublicationSchema) -> list[PublishedToolCallSchema]:
    return [asked for call in publication.calls for asked in call.tool_calls]


def _sources(publication: PublicationSchema) -> list[str]:
    return [
        prompt.source for launch in publication.launches for prompt in launch.prompts
    ]


SPAWNING = "toolu_05"


"""The call that started the fork, of its parent's."""


FORKED = {"agentType": "fork", "description": "Try the twill", "toolUseId": SPAWNING}


"""A fork's record."""


def _forked() -> list[Line]:
    """A fork's file: the copies of its parent's lines, through the message
    that holds the call that started the fork, then its own, the first the
    call's result, which follows the message's line."""
    copies = linked(
        [
            user(0, "Weave the border."),
            instructions(
                1, loaded("Project", "Weave tight.", f"{DIRECTORY}/CLAUDE.md")
            ),
            requesting(
                4,
                "toolu_01",
                "Agent",
                {"description": "Count the heddles", "prompt": "Count them."},
                "msg_01",
            ),
            result(6, "toolu_01", "Forty heddles."),
            retried(7),
            attached(8, "date", "Today is a weaving day."),
            requesting(
                9,
                SPAWNING,
                "Agent",
                {"description": "Try the twill", "prompt": "Weave a twill."},
                "msg_02",
            ),
        ],
        "copy",
    )
    own = linked(
        [result(10, SPAWNING, "Weave a twill."), assistant(14, "msg_03", output=4)],
        "own",
    )
    return [*copies, own[0] | {"parentUuid": copies[-1]["uuid"]}, *own[1:]]
