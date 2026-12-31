"""The tool that finds a piece of work by words."""

from typing import Annotated, Literal

from mcp.server.fastmcp import FastMCP
from mcp.types import CallToolResult
from pydantic import BaseModel, Field

from pilot_tools.calls import Apps, ToolCall
from pilot_tools.tools.analytics.shared import (
    AS_OF,
    CUT,
    OPEN,
    TOKEN,
    Named,
    as_counted,
    ask_dashboard,
)
from pilot_tools.unpackaged import Query


class FoundThing(BaseModel):
    """A thing the words found."""

    token: str = Field(description=TOKEN)
    kind: str = Field(description="The dimension it is a value of, which `kind` takes")
    kind_name: str = Field(description="What it is, in words")
    name: str | None = Field(description="Its name; none where it has none")
    project: Named | None = Field(
        description="The project it is of; none where it is of none"
    )
    state: Literal["running", "ended"] = Field(
        description="Whether it still runs or has ended"
    )
    first_call: str | None = Field(
        description="Its first call, with its offset; none where it has none"
    )
    last_call: str | None = Field(
        description="Its last call, with its offset; none where it has none"
    )
    cost: float | None = Field(
        description="Its calls' cost, in US dollars; none where it has none"
    )
    open: str | None = Field(description=OPEN)


class FoundWork(BaseModel):
    """The things of the projects Pilot manages that the words found."""

    words: str = Field(description="The words searched")
    as_of: str | None = Field(description=AS_OF)
    things: list[FoundThing] = Field(
        description=(
            "At most 10: those the words name whole first, then by kind in the"
            " order the dimensions list them, each kind's latest begun first"
        )
    )
    total: int = Field(
        description="How many things the words found, those answered and the rest"
    )
    notes: list[str] = Field(
        description="Where the words found nothing, or more than the answer holds"
    )
    cut: list[str] = Field(description=CUT)


def register_found_work(server: FastMCP, apps: Apps) -> None:
    @server.tool()
    async def find_work(
        ctx: ToolCall,
        words: Annotated[
            str,
            Field(
                min_length=1,
                description=(
                    "A name, a key, a card or a number: every word, the case"
                    " aside, held by a thing's name or key, or the words a card"
                    " or a number whole"
                ),
            ),
        ],
        kind: Annotated[
            str | None,
            Field(
                min_length=1,
                description=(
                    "The one kind of thing to find, a dimension a view opens on,"
                    ' as `describe_analytics("dimensions")` marks with `focus`.'
                    " Omit for every kind."
                ),
            ),
        ] = None,
        project: Annotated[
            str | None,
            Field(
                min_length=1,
                description=(
                    "The one project whose things to find: its id, its folder, a"
                    " link of Pilot's to it or to a thing of it, or its token,"
                    " `project:<id>`. Omit for every project's."
                ),
            ),
        ] = None,
    ) -> Annotated[CallToolResult, FoundWork]:
        """Find the things of the projects Pilot manages by their name, their
        card or their number: a project, a session of Pilot's, a work item's
        run by its title or its number among its project's items, and a part
        of the work of any kind a view opens on, of one `kind` or one
        `project` where asked. It reads every project's work, whichever
        project your session works on. Returns `{words, as_of, things, total,
        notes, cut}`: at most 10 things, those the words name whole first,
        each with its `token`, `<dimension>:<key>`, which the other data
        tools take, its `kind`, its name, its project, whether it runs or
        ended, its first and last call with their offset, their cost in US
        dollars, and `open`, its page in Pilot's app; `total` counts every
        thing the words found, and `as_of` is when Pilot last gathered the
        fleet's transcripts. Refused, with what is allowed: words with
        nothing in them, a `kind` no thing is of, with the nearest, and a
        `project` no id, folder or link names."""
        asked: Query = {"words": words, "kind": kind, "project": project}
        return as_counted(
            await ask_dashboard(apps, ctx, "GET", "things", FoundWork, query=asked)
        )
