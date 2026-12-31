"""The tool that says in words what a view of the dashboard shows."""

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
    Baseline,
    Named,
    ViewBy,
    as_counted,
    ask_dashboard,
)
from pilot_tools.unpackaged import Query

ROWS_DEFAULT = 10
"""The leading rows told where a call gives no number: the dashboard's own."""

_ADDRESS = (
    "The view read, as the dashboard's address writes it, `#dash/` and its"
    " state in its normal form, its time range fixed as it stood at the call:"
    " the link to give a person, on the dashboard's page in Pilot's app"
)


class ViewSpan(BaseModel):
    """A span of the time a view reads."""

    start: str | None = Field(
        description="Its start, with its offset; none where it is open"
    )
    end: str | None = Field(
        description="Its end, exclusive, with its offset; none where it is open"
    )


class Band(BaseModel):
    """A series' band at its last point: the rolling median and quartiles."""

    first: float = Field(description="The first quartile")
    median: float = Field(description="The median")
    third: float = Field(description="The third quartile")


class ViewMeasure(BaseModel):
    """A measure of the view, in the view's order."""

    key: str = Field(description="The measure as the view's state writes it")
    name: str = Field(description="Its name")
    unit: str = Field(description="What its figures are counted in")
    definition: str = Field(
        description=(
            "What it is: its figure, its aggregate over its items and the rows"
            " its filters keep, or a ratio's numerator and denominator"
        )
    )
    total: float | None = Field(
        description="Its value over every row of the view; none where it has no item"
    )
    baseline: Baseline | None = Field(
        description=(
            "The peers' median of its rows' values, the one the dashboard"
            " draws; none where no peer has a value"
        )
    )
    refused: str | None = Field(
        description=(
            "Why the view's By refuses it, where it does; its values are then its"
            " stand-in's"
        )
    )
    stand_in: str | None = Field(
        description="The measure answered in its place, as a view's state writes it"
    )
    band: Band | None = Field(
        description=(
            "A series' band at its last point; none where the view draws no band"
        )
    )


class ViewRow(BaseModel):
    """A row of the view: a value of its By, a series' point or a lane."""

    token: str = Field(description=TOKEN)
    label: str = Field(description="Its label, a time with its offset")
    at: str | None = Field(
        description=(
            "The instant its value is at, with its offset, where the By's"
            " values have one"
        )
    )
    rank: int = Field(description="Its place in the view's order, from 1")
    focus: bool = Field(
        description=(
            "Whether it holds the view's focus; false on every row where every row does"
        )
    )
    marked: bool = Field(description="Whether every mark of the view holds on it")
    values: list[float | None] = Field(
        description="Each measure's value; none where it has no item here"
    )
    times: list[float | None] = Field(
        description=(
            "Each value's multiple of its measure's median; none where either"
            " is none or the median is 0"
        )
    )
    drill: str | None = Field(
        description=(
            "The view a click on the row gives, an address as `address` is: a"
            " call's row opens the dashboard's reader on its conversation, and a"
            " point over time reads its week or its day by the finer grain, or"
            " its weekday or its hour in rows; none where the row leads nowhere"
        )
    )
    open: str | None = Field(description=OPEN)
    conversation: Named | None = Field(
        description="A call's row alone: the conversation it is of, with no text of it"
    )
    starts_at: str | None = Field(
        description=(
            "Where it lies in time, with its offset: a series' point in order"
            " its place on the axis, over time its span's start; a lane its"
            " first call"
        )
    )
    ends_at: str | None = Field(
        description=(
            "A series' point over time its span's end, exclusive; a lane its last call"
        )
    )


class ViewMarker(BaseModel):
    """A marker in range: a value first seen, or a role's model or effort changed."""

    kind: str = Field(description="What it marks")
    at: str = Field(description="Its moment, with its offset")
    label: str = Field(description="What it followed and became")


class ColorValue(BaseModel):
    """A value of the color."""

    token: str = Field(description="As `<dimension>:<key>`")
    label: str = Field(description="Its label")
    total: float | None = Field(
        description="Its amount of the color's `measure`, over every row"
    )


class ViewColor(BaseModel):
    """The color, by its largest values."""

    key: str = Field(description="A dimension's key, or `token_kind`")
    label: str = Field(description="Its label")
    measure: str | None = Field(
        description=(
            "The measure its amounts are of: the first that splits by it, or in a"
            " series where none does the one its points are colored by; none where"
            " neither is"
        )
    )
    values: list[ColorValue] = Field(
        description="Its five largest values, the largest first"
    )
    more: int = Field(description="How many values it has besides those")


class ViewInWords(BaseModel):
    """What a view of the dashboard of the projects Pilot manages shows."""

    address: str = Field(description=_ADDRESS)
    as_of: str | None = Field(description=AS_OF)
    shown: str = Field(description="The view in one line of words")
    presentation: Literal["rows", "table", "order", "time", "lanes"] = Field(
        description=(
            "How the view draws its rows: `rows` or a `table`; a series in"
            " `order` or over `time`, whose rows are its points; or `lanes`,"
            " whose rows are its lanes"
        )
    )
    scope: list[str] = Field(
        description=(
            "What the view keeps and marks, in words: its focus, its drill, its chips"
        )
    )
    window: list[ViewSpan] | None = Field(
        description="The time it reads; none for all time, empty for none of it"
    )
    by: ViewBy
    order: str = Field(description="The rows' order, in words")
    measures: list[ViewMeasure]
    rows: list[ViewRow] = Field(description="The rows asked for, in the view's order")
    total_rows: int = Field(description="The view's rows, those told and the rest")
    color: ViewColor | None = Field(
        description=(
            "The view's color, by its largest values: in lanes, the one their"
            " runs are drawn in; none where the view has none"
        )
    )
    markers: list[ViewMarker] | None = Field(
        description=(
            "A series' markers in range, of the kinds the state's `mk` names,"
            " every kind where it has none, the earliest first; none where the"
            " view draws none, as with `mk=none`"
        )
    )
    notes: list[str] = Field(
        description=(
            "What is not wrong but probably not meant: a part dropped, a thing"
            " asked for that no row holds, a filter's value that keeps no row"
            " with the nearest that would, a median over fewer than five peers"
            " or over none, a range the calls do not reach"
        )
    )
    cut: list[str] = Field(description=CUT)


def register_views(server: FastMCP, apps: Apps) -> None:
    @server.tool()
    async def query_analytics(
        ctx: ToolCall,
        state: Annotated[
            str,
            Field(
                min_length=1,
                description=(
                    "The view's state as the dashboard's address writes it after"
                    " `#dash/` (e.g. `t=qw&by=project&m=cost.sum`): one an"
                    " answer's `address` or a row's `drill` handed back, one of"
                    " those changed, or one written anew"
                ),
            ),
        ],
        things: Annotated[
            tuple[str, ...],
            Field(
                description=(
                    "Rows to tell whatever their rank, each a thing's token,"
                    " `<dimension>:<key>`. Omit for none."
                )
            ),
        ] = (),
        rows: Annotated[
            int,
            Field(
                ge=0,
                description=(
                    f"The leading rows to tell. Default: {ROWS_DEFAULT}; 0 for none."
                ),
            ),
        ] = ROWS_DEFAULT,
    ) -> Annotated[CallToolResult, ViewInWords]:
        """Read what a view of the dashboard of the projects Pilot manages
        shows, from its state, every project's work in it: rows or a table, a
        series in order or over time, or lanes. Check a state you wrote with
        it before you show it to a person, and give them the answer's
        `address`, the same view in its normal form, its time range fixed.
        Returns `{address, as_of, shown, presentation, scope, window, by,
        order, measures, rows, total_rows, color, markers, notes, cut}`: the
        view in one line of words, its scope, each measure with its
        definition, its total, the median the dashboard draws with what it is
        over and a series' band at its last point, the leading `rows` and the
        `things` asked for, each with its values, their multiple of the
        median, its rank, its `drill`, the view a click on it gives, and its
        page in Pilot's app, the color's five largest values, a series'
        markers in range, of the kinds the state's `mk` names where it has
        one, and `notes`, what is not wrong but probably not meant. A row of
        calls names its conversation, and its `drill` opens the dashboard's
        reader on it; no answer holds a transcript's text. Times have their
        offset; the answer stays within 16 KB and `cut` says what it left
        out. A state with faults is refused with every fault at once, each
        with its part as written, what is wrong, what is allowed there and
        what was probably meant, and an example of each kind of part
        refused."""
        asked: Query = {"state": state, "things": things, "rows": rows}
        return as_counted(
            await ask_dashboard(apps, ctx, "GET", "words", ViewInWords, query=asked)
        )
