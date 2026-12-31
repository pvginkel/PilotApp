"""What the tools on the dashboard's data share: the call that each makes, how an answer
reaches a session, and what more than one is asked with or answers."""

from typing import Literal

from mcp.server.fastmcp.exceptions import ToolError
from mcp.types import CallToolResult, TextContent
from pydantic import BaseModel, Field

from pilot_tools.calls import Apps, ToolCall
from pilot_tools.unpackaged import Query

AS_OF = (
    "When Pilot last gathered the fleet's transcripts, with its offset: how"
    " fresh the figures of their calls are; none before the first time"
)

CUT = (
    "What the answer left out to stay within 16 KB, in the order it was cut,"
    " each list from its last entry"
)

TOKEN = (
    "As its token, `<dimension>:<key>`, which `analyze_work`, `query_analytics`'s"
    " `things` and a view's focus take"
)

OPEN = "The path of its page in Pilot's app; none where it has none"

DEFINITION = "What it is"

GROUP = (
    "`part`, a part of the work; `attribute`; `time`; or `order`, a part along an order"
)


class Named(BaseModel):
    """A thing or a value, by its token and its name."""

    token: str = Field(description=TOKEN)
    label: str = Field(description="Its name")


class Baseline(BaseModel):
    """What a figure is set against: its peers' median, quartiles and count."""

    median: float = Field(description="The peers' median, the one the dashboard draws")
    first: float = Field(description="The peers' first quartile")
    third: float = Field(description="The peers' third quartile")
    count: int = Field(description="How many the peers are")
    over: str = Field(
        description=(
            "What the peers are, in words, as `3 ended Pilot sessions`: the"
            " ended things of its kind, and of its role where it has one, never"
            " the thing itself, one still running or the row of none"
        )
    )


class ViewBy(BaseModel):
    """A dimension, by its key, its label and its group."""

    key: str = Field(description="What a view's state names it by")
    label: str = Field(description="Its label")
    group: Literal["part", "attribute", "time", "order"] = Field(description=GROUP)


async def ask_dashboard[Answer: BaseModel](
    apps: Apps,
    tool_call: ToolCall,
    method: Literal["GET", "PUT"],
    what: str,
    shape: type[Answer],
    *,
    query: Query | None = None,
    body: object = None,
) -> Answer:
    """What the dashboard answers at an address of its own, `what`.

    Raises:
        ToolError: the dashboard refuses it, in its own words, or there is no answer.
    """
    try:
        return await apps.answer(
            tool_call,
            lambda call: apps.unpackaged.ask(
                call,
                method,
                f"/api/projects/dashboard/{what}",
                shape,
                query=query,
                body=body,
            ),
        )
    except ToolError as error:
        # The dashboard sends an agent on to this tool by its name in the set that
        # Projects serves itself.
        words = str(error).replace('describe_data("', 'describe_analytics("')
        raise ToolError(words) from error


def as_counted(answer: BaseModel) -> CallToolResult:
    """An answer whose text is compact JSON, which is how the dashboard counts the bytes
    that it keeps an answer within. The SDK would indent it."""
    return CallToolResult(
        content=[TextContent(type="text", text=answer.model_dump_json())],
        structuredContent=answer.model_dump(mode="json"),
    )
