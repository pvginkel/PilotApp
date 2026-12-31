"""The tool that describes the data: what a view's state is written from."""

from typing import Annotated, Literal

from mcp.server.fastmcp import FastMCP
from mcp.types import CallToolResult
from pydantic import BaseModel, Field

from pilot_tools.calls import Apps, ToolCall
from pilot_tools.tools.analytics.shared import (
    AS_OF,
    CUT,
    DEFINITION,
    GROUP,
    ViewBy,
    as_counted,
    ask_dashboard,
)
from pilot_tools.unpackaged import Query

MasterDataPart = Literal["dimensions", "measures", "values", "time", "views"]


class DataDimension(BaseModel):
    """What a view is By, filtered on and colored by."""

    key: str = Field(description="What a view's state names it by")
    label: str = Field(description="Its label")
    group: Literal["part", "attribute", "time", "order"] = Field(description=GROUP)
    definition: str = Field(description=DEFINITION)
    focus: bool = Field(
        description=(
            "Whether a value of it is a thing, `<dimension>:<key>`, that a view"
            " opens on as `f=` and `analyze_work` takes"
        )
    )
    closed: bool = Field(
        description=(
            "Whether its values are a closed list, which a state names no other value"
            " of"
        )
    )
    base: str | None = Field(
        description="An order dimension's alone: the part it puts in order"
    )
    unit: Literal["day", "quota_week"] | None = Field(
        description=(
            "A time dimension's alone: the span one of its values is; none"
            " where its values come round again, as a weekday's and an hour's do"
        )
    )


class Defined(BaseModel):
    """An entry by its key, its label and what it is."""

    key: str = Field(description="What a view's state names it by")
    label: str = Field(description="Its label")
    definition: str = Field(description=DEFINITION)


class DataFigure(BaseModel):
    """A number of one row: a measure is `<figure>.<aggregate>[.<grain>]`."""

    key: str = Field(description="What a measure names it by")
    label: str = Field(description="Its label")
    definition: str = Field(description=DEFINITION)
    unit: str = Field(description="What it is counted in")
    of: str = Field(description="The rows it is a number of")
    aggregate: str = Field(
        description="The aggregate a measure of it takes where it names none"
    )
    aggregates: list[str] = Field(description="The aggregates a measure of it takes")
    grains: list[str] = Field(description="The grains a measure of it takes")


class DataGrain(BaseModel):
    """What a measure's items are: a part, or a row of its own."""

    key: str = Field(description="What a measure names it by")
    one: str = Field(description="The noun of one item")
    many: str = Field(description="The noun of several")


class DataRatio(BaseModel):
    """Two measures, the first over the second, which a measure names `r:<key>`."""

    key: str = Field(description="What a measure names it by, after `r:`")
    label: str = Field(description="Its label")
    definition: str = Field(description="What it is, and its two sides")
    unit: str = Field(description="What it is counted in")
    numerator: str = Field(description="A measure, as a view's state writes it")
    denominator: str = Field(description="A measure, as a view's state writes it")


class DataValue(BaseModel):
    """One value of a dimension in a view's scope."""

    token: str = Field(
        description=(
            "The value as `<dimension>:<key>`, the key as a view's state writes it"
        )
    )
    label: str | None = Field(
        description="Its label; none where the key is its own, as a date's"
    )
    count: int = Field(
        description=(
            "The rows that hold it in the scope; 0 for a value of a closed list"
            " that none holds"
        )
    )
    cost: float | None = Field(
        description="Their cost, in US dollars; none where its rows have no cost"
    )
    definition: str | None = Field(
        description="What it is, where its closed list says; none otherwise"
    )


class DataQuotaWeek(BaseModel):
    """A quota week, from one reset of the subscription's weekly window to the next."""

    key: str = Field(
        description=(
            "What a view's state names it by, `t=wk,<key>`: the instant it starts"
        )
    )
    label: str = Field(
        description=(
            "Its ISO week, or the date it starts on where it was cut short with"
            " no Thursday in it; two weeks may share one"
        )
    )
    starts_at: str = Field(description="When it starts, with its offset")
    ends_at: str = Field(description="When it ends, exclusive, with its offset")
    running: bool = Field(description="Whether it is the running week, the latest")


class DataSavedView(BaseModel):
    """A view kept under a name, for everyone."""

    name: str = Field(description="Its name")
    key: str | None = Field(
        description=(
            "A view of Pilot's or the workflow's own key; none for one a person saved"
        )
    )
    origin: Literal["pilot", "workflow", "person"] = Field(
        description="Whose it is: Pilot's own, the workflow's or a person's"
    )
    note: str | None = Field(description="A line of explanation shown with it")
    address: str = Field(
        description=(
            "Its address, `#dash/` and its state in its normal form, as it was saved"
        )
    )


class DataQuickFilter(BaseModel):
    """A filter kept under a key, which a view turns on in `b=`."""

    key: str = Field(description="What `b=` names it by")
    label: str = Field(description="Its label")
    note: str | None = Field(description="A line of explanation shown with it")
    condition: str = Field(
        description="The chip it applies, as a view's state writes it after `c=`"
    )
    marks: bool = Field(
        description="Whether it marks what the chip keeps rather than filters to it"
    )
    amount: str | None = Field(
        description="The figure shown summed beside its count; none for none"
    )
    address: str = Field(
        description="The view with it on, `#dash/` and its state in its normal form"
    )


class MasterData(BaseModel):
    """One part of the master data a view's state is written from."""

    part: MasterDataPart = Field(description="The part answered")
    as_of: str | None = Field(description=AS_OF)
    dimensions: list[DataDimension] | None = Field(
        description="`dimensions`: in their groups, in the order a view lists them"
    )
    markers: list[Defined] | None = Field(
        description=(
            "`dimensions`: the kinds of marker a series draws, as `mk=` names them"
        )
    )
    figures: list[DataFigure] | None = Field(description="`measures`: the figures")
    aggregates: list[Defined] | None = Field(description="`measures`: the aggregates")
    grains: list[DataGrain] | None = Field(description="`measures`: the grains")
    ratios: list[DataRatio] | None = Field(
        description="`measures`: the ratios built in, then those kept under a name"
    )
    dimension: ViewBy | None = Field(description="`values`: the dimension listed")
    address: str | None = Field(
        description=(
            "`values`: the view whose scope was read, `#dash/` and its state in"
            " its normal form, its time range fixed as it stood at the call"
        )
    )
    values: list[DataValue] | None = Field(
        description=(
            "`values`: the largest cost first, else the most rows, a time's in"
            " their order, then a closed list's values none holds; at most 200"
        )
    )
    total: int | None = Field(
        description="`values`: the values the words keep, those answered and the rest"
    )
    ranges: list[Defined] | None = Field(
        description="`time`: the ranges a view's state names, `t=<key>`"
    )
    quota_weeks: list[DataQuotaWeek] | None = Field(
        description="`time`: every quota week known, newest first"
    )
    zone: str | None = Field(
        description="`time`: the zone a range's dates, `t=c,<from>,<to>`, are read in"
    )
    saved_views: list[DataSavedView] | None = Field(
        description=(
            "`views`: Pilot's own and the workflow's, then those a person saved, each"
            " by name"
        )
    )
    quick_filters: list[DataQuickFilter] | None = Field(
        description="`views`: in the order they were made"
    )
    notes: list[str] = Field(
        description=(
            "A note for each key that names no entry, with the nearest that"
            " would, and for each part of the values' state dropped"
        )
    )
    cut: list[str] = Field(description=CUT)


def register_master_data(server: FastMCP, apps: Apps) -> None:
    @server.tool()
    async def describe_analytics(
        ctx: ToolCall,
        part: Annotated[
            MasterDataPart,
            Field(
                description=(
                    "`dimensions`, `measures`, `values`, `time` or `views`: the"
                    " one part to answer"
                )
            ),
        ],
        keys: Annotated[
            tuple[str, ...],
            Field(
                description=(
                    "The entries to answer, each by its key, a saved view by its"
                    " name too and a value as a view's state writes it. Omit for"
                    " every entry."
                )
            ),
        ] = (),
        dimension: Annotated[
            str | None,
            Field(
                min_length=1,
                description="`values` alone: the dimension whose values to list",
            ),
        ] = None,
        state: Annotated[
            str | None,
            Field(
                min_length=1,
                description=(
                    "`values` alone: the view's state whose scope the values are"
                    " in, as the dashboard's address writes it after `#dash/`."
                    " Omit for all time."
                ),
            ),
        ] = None,
        words: Annotated[
            str | None,
            Field(
                min_length=1,
                description=(
                    "`values` alone: words a value's label or key holds, the case aside"
                ),
            ),
        ] = None,
    ) -> Annotated[CallToolResult, MasterData]:
        """Describe the data of the projects Pilot manages that a view's state
        is written from, one part at a call, so that you write a state from
        what is there now. `dimensions`: what a view is By, filtered on and
        colored by, each defined, `focus` where its values are things
        `analyze_work` reads, and the kinds of marker a series draws. `measures`:
        the figures with the aggregates and grains each takes, the
        aggregates, the grains and the ratios, each defined. `values`: one
        `dimension`'s values in the scope of a view's `state`, all time where
        none is given, searched by `words`, each as a token with how many
        rows hold it and their cost. `time`: the ranges a state names and the
        quota weeks, each by its key. `views`: the saved views and the quick
        filters, each with its address. `keys` narrows a part to the entries
        named. Returns `{part, as_of, …, notes, cut}`, the fields of the part
        asked for set and every other part's none: `notes` names a key that
        names nothing, with the nearest that would, and `cut` what the answer
        left out to stay within 16 KB. Refused, with what is allowed: the
        values with no dimension or one there is not, a `dimension`, `state`
        or `words` on another part, and a `state` with faults, every fault
        named."""
        asked: Query = {
            "part": part,
            "keys": keys,
            "dimension": dimension,
            "state": state,
            "words": words,
        }
        return as_counted(
            await ask_dashboard(
                apps, ctx, "GET", "master-data", MasterData, query=asked
            )
        )
