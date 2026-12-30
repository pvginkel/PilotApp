"""The tool that lists a project's items."""

from typing import Annotated, Literal

from mcp.server.fastmcp import FastMCP
from pydantic import BaseModel, ConfigDict, Field

from pilot_tools.calls import Apps, ToolCall
from pilot_tools.tools.shared import (
    PAGED,
    LimitHit,
    Offset,
    ProjectRef,
    Sparing,
    TotalCount,
    in_utc,
    page_of,
)

ItemKind = Literal[
    "opening",
    "decision",
    "confirmation",
    "question",
    "action",
    "notice",
    "document",
    "review",
    "archive_question",
    "work",
    "card_wait",
    "timed_wait",
    "debrief_notice",
]

_LIMIT = 100
_MOST = 1000


class ListedItem(Sparing):
    """An item of a project; a field with nothing to say is left out."""

    model_config = ConfigDict(populate_by_name=True)

    seq: int = Field(description="Its number among the project's items")
    kind: str = Field(description="Its kind, a code of `reference.json`'s `item_kinds`")
    title: str | None = Field(default=None, description="Its title")
    path: str | None = Field(
        default=None,
        description=(
            "Its file, a path `read_file` takes; left out for an item with no"
            " file, a work item and a wait among them"
        ),
    )
    created_at: str = Field(description="When it was added, in UTC")
    done_cause: str | None = Field(
        default=None,
        description=(
            "How it came to be done: `answered`, `marked`, `settled`,"
            " `turn_ended`, `finished`, `cancelled` or `withdrawn`; left out"
            " while it is open"
        ),
    )
    for_: str | None = Field(
        default=None,
        alias="for",
        description="The handle of the person it is for; left out for one for no one",
    )
    urgent: bool = Field(
        default=False, description="True for an urgent item; left out otherwise"
    )


class Items(BaseModel):
    """A page of a project's items."""

    model_config = PAGED

    items: list[ListedItem] = Field(
        description="A row per item, in the order they were added"
    )
    total_count: TotalCount
    limit_hit: LimitHit


def register_items(server: FastMCP, apps: Apps) -> None:
    @server.tool()
    async def list_items(
        ctx: ToolCall,
        project: ProjectRef,
        open: Annotated[
            bool,
            Field(
                description=(
                    "True, the default, for the open items alone; false for"
                    " every item, the done ones included"
                )
            ),
        ] = True,
        kind: Annotated[
            ItemKind | None,
            Field(description="The one kind of item to list. Omit for every kind."),
        ] = None,
        offset: Offset = 0,
        limit: Annotated[
            int,
            Field(
                ge=1,
                description=(
                    f"Maximum items to return. Default: {_LIMIT}, max:"
                    f" {_MOST} — a larger ask is clamped to the max."
                ),
            ),
        ] = _LIMIT,
    ) -> Items:
        """List the items of a project Pilot manages, by its id, its folder or
        a link, in the order they were added: the index of its `timeline.json`.
        It lists the open items alone unless `open` is false. Returns `{items,
        totalCount, limitHit}`: an item has its `seq`, its number among the
        project's items, its `kind`, its `title`, its `path`, the file
        `read_file` takes, `created_at`, `done_cause`, `for` and `urgent`, and
        a field with nothing to say is left out: an open item has no `done_cause`, an item with no file no
        `path`. `totalCount` counts every item the call lists and `limitHit`
        says whether more remain past this page (page on with `offset`). A
        project no id, folder or link names is refused."""
        listed = await apps.answer(
            ctx,
            lambda call: apps.projects.items(call, project, open_only=open, kind=kind),
        )
        page, more = page_of(listed.items, offset, limit, _MOST)
        return Items(
            items=[
                ListedItem(
                    seq=item.number,
                    kind=item.kind,
                    title=item.title,
                    path=item.path,
                    created_at=in_utc(item.created_at),
                    done_cause=item.done_cause,
                    for_=item.person,
                    urgent=item.urgent,
                )
                for item in page
            ],
            total_count=len(listed.items),
            limit_hit=more,
        )
