"""Schemas for GET /api/dashboard/catalogue, what a view of the dashboard may
name, a part at a call (F154.4), with what the dashboard stores (F155); for
GET /api/dashboard/address, a view's state checked and written back in its
normal form (F159); for GET /api/dashboard/rows, a view's rows (F154.1), and
GET /api/dashboard/words, what a view shows told in words for a data tool
(F150.17, F150.20); for GET /api/dashboard/master-data, the master data a
view's state is written from, a part at a call, for a data tool (F150.21);
for GET /api/dashboard/series and its events strip, a view's series (F163.3,
F164.6); for GET /api/dashboard/lanes, a view's lanes (F164.6); for GET
/api/dashboard/items and a conversation's calls, a view's items (F165); and
for a conversation's reading in the reader, its blocks under the size rule
(F154.7, F165.7).
"""

import uuid
from datetime import date, datetime
from typing import Annotated, Literal

from pilot_collection.reading import (
    AttachmentBlockSchema,
    ImageBlockSchema,
    SyntheticBlockSchema,
    SystemBlockSchema,
    TextBlockSchema,
    ThinkingBlockSchema,
    ToolCallBlockSchema,
    ToolResultBlockSchema,
    UserBlockSchema,
)
from pydantic import BaseModel, Field

from app.dashboard.cap import BUDGET
from app.dashboard.digest import GAP_MIN, GAP_MIN_MOST
from app.schemas.projects import EtaSchema
from app.schemas.task_schema import TaskStatus

CataloguePart = Literal["dimensions", "measures", "time", "stored"]
Group = Literal["part", "attribute", "time", "order"]
Format = Literal["usd", "tokens", "count", "seconds", "share"]
Origin = Literal["pilot", "workflow", "person"]
StoredOrigin = Literal["workflow", "person"]


class CatalogueQuerySchema(BaseModel):
    """The part of the catalogue asked for."""

    part: CataloguePart = Field(
        description=(
            "`dimensions`: what a view is By, filtered on and colored by; "
            "`measures`: the facts, the figures, the aggregates, the grains "
            "and the ratios; `time`: the time ranges, the zone and the "
            "sitting's gap; `stored`: the saved views, the system's and a "
            "person's, the quick filters and the stored ratios"
        )
    )


class ValueSchema(BaseModel):
    """One value of a dimension's closed list."""

    code: str = Field(description="What a state names it by", examples=["api_error"])
    name: str = Field(description="Its label", examples=["API error"])
    line: str | None = Field(description="What it is, where its source says")
    position: int | None = Field(
        description="Its place in its list, where its source gives one"
    )
    is_error: bool | None = Field(
        description="An event kind's alone: whether an event of it counts as an error"
    )


class DimensionSchema(BaseModel):
    """What a view is By, filtered on and colored by."""

    key: str = Field(description="What a state names it by", examples=["project"])
    label: str = Field(examples=["Project"])
    group: Group = Field(
        description=(
            "A part of the work, an attribute, a time, or a part along an order"
        )
    )
    line: str = Field(description="What it is")
    null: str = Field(
        description="The label of a row with none", examples=["(No project)"]
    )
    facts: list[str] = Field(
        description="The facts that offer it, by their keys", examples=[["call"]]
    )
    values: list[ValueSchema] | None = Field(
        description="Its closed list; null where its values are open"
    )
    one: str | None = Field(
        description="A part's alone: the noun of one item of it", examples=["project"]
    )
    many: str | None = Field(
        description="A part's alone: the noun of several", examples=["projects"]
    )
    next: str | None = Field(
        description="The dimension a click on its row moves the By to"
    )
    next_null: str | None = Field(
        description="The dimension a click on the row with none moves the By to"
    )
    base: str | None = Field(
        description="An order dimension's alone: the part it puts in order"
    )
    focus: bool = Field(
        description="A part's alone: whether a view is opened on one of its values, as `f=`"
    )
    unit: Literal["day", "quota_week"] | None = Field(
        description=(
            "A time dimension's alone: the span of time one of its values is; "
            "null where its values come round again, as a weekday's and an "
            "hour's do, and no time falls on one"
        )
    )


class MarkerSchema(BaseModel):
    """A kind of marker a series draws."""

    key: str = Field(
        description="What a state's `mk=` names it by", examples=["claude_code_version"]
    )
    label: str = Field(examples=["Claude Code version"])
    line: str = Field(description="What it marks")
    dimension: str | None = Field(
        description=(
            "The dimension a value of which, first seen, it marks; null on "
            "the marker of a role's configuration, which marks where the "
            "model or the effort a role ran with changed"
        )
    )


class FactSchema(BaseModel):
    """What a measure counts or sums."""

    key: str = Field(examples=["call"])
    label: str = Field(examples=["Calls"])
    counts: str = Field(description="The figure that counts its rows")
    grain: str = Field(description="The grain one row of it is")


class FigureSchema(BaseModel):
    """A number of one row of its fact."""

    key: str = Field(description="What a measure names it by", examples=["cost"])
    label: str = Field(examples=["Cost"])
    fact: str = Field(description="Its fact's key")
    line: str = Field(description="What it is")
    format: Format = Field(description="What its number is")
    aggregate: str = Field(description="The aggregate a measure of it takes by default")
    aggregates: list[str] = Field(description="The aggregates a measure of it takes")
    token_kinds: list[str] | None = Field(
        description="The Token Kinds it splits by; null where it counts no tokens"
    )
    stacks: bool = Field(description="Whether a color may stack it")


class AggregateSchema(BaseModel):
    """How a measure takes the items of its grain together."""

    key: str = Field(examples=["median"])
    label: str = Field(examples=["Median"])
    line: str = Field(description="What it is")


class GrainSchema(BaseModel):
    """What a measure's items are: a part, or a fact's own row."""

    key: str = Field(examples=["conversation"])
    one: str = Field(description="The noun of one item", examples=["conversation"])
    many: str = Field(description="The noun of several", examples=["conversations"])
    figures: list[str] = Field(description="The figures an item of it carries")
    shows: list[str] = Field(
        description="The dimensions shown with an item that is one row of a fact"
    )


class RatioSchema(BaseModel):
    """Two measures, the first over the second."""

    key: str = Field(description="What a measure names it by, after `r:`")
    label: str = Field(examples=["Cost per call"])
    line: str | None = Field(description="What it is, where its source says")
    format: Format
    origin: Literal["workflow", "person"] | None = Field(
        description=(
            "A stored ratio's: loaded with the workflow's views, which no one "
            "edits or removes, or a person's; null for a built-in one"
        )
    )
    numerator: str = Field(
        description="A measure, as a state writes it", examples=["cost.sum"]
    )
    denominator: str = Field(
        description="A measure, as a state writes it", examples=["calls.count"]
    )


class SavedViewSchema(BaseModel):
    """A view kept under a name, for everyone: a system view, Pilot's own or
    the workflow's, or one a person saved."""

    id: uuid.UUID
    system: bool = Field(
        description="Whether it is a system view, which no one renames, replaces or removes"
    )
    origin: Origin = Field(description="Where it comes from")
    key: str | None = Field(
        description="A system view's key in its source; null for a person's"
    )
    name: str = Field(
        description="Its name, unique among the system views and among the others",
        examples=["Projects"],
    )
    address: str = Field(
        description="Its state in its normal form after `#dash/`, as it was saved",
        examples=["#dash/t=all&by=project&m=cost.sum&col=work_type"],
    )
    note: str | None = Field(description="A line of explanation shown with it")
    saved_at: datetime = Field(description="When it was last saved, or loaded")


class QuickFilterSchema(BaseModel):
    """A filter kept under a label, for everyone, that a view turns on by its
    key in `b=`."""

    id: uuid.UUID
    key: str = Field(description="What `b=` names it by", examples=["misses"])
    label: str = Field(examples=["Cache misses"])
    condition: str = Field(
        description="The chip it applies, as a view's state writes it after `c=`",
        examples=["miss:1"],
    )
    marks: bool = Field(
        description="Whether it marks what the chip keeps rather than filters to it"
    )
    amount: str | None = Field(
        description="The figure shown beside its count; null for none",
        examples=["miss_cost"],
    )
    note: str | None = Field(description="A line of explanation shown with it")
    saved_at: datetime = Field(description="When it was made")
    offered: bool = Field(
        description=(
            "Whether the catalogue offers it: false where its chip or its amount "
            "names what is gone, so that `b=` naming it drops it with a note"
        )
    )


class CustomRatioSchema(BaseModel):
    """A ratio of two measures kept under a name, for everyone: loaded with the
    workflow's views, or made by a person."""

    id: uuid.UUID
    system: bool = Field(
        description="Whether it was loaded, which no one changes or removes"
    )
    origin: StoredOrigin = Field(description="Where it comes from")
    key: str = Field(
        description=(
            "What a measure names it by, after `r:`; a person's begins `person_`, "
            "made from its first name and kept"
        ),
        examples=["person_cost_per_turn"],
    )
    name: str = Field(
        description="Its name, unique among the loaded ones and among a person's",
        examples=["Cost per turn"],
    )
    numerator: str = Field(
        description="The measure above the line, as a state writes it",
        examples=["reported_cost.sum"],
    )
    denominator: str = Field(
        description="The measure below the line, as a state writes it",
        examples=["turns.count"],
    )
    format: Format | None = Field(
        description=(
            "How its numbers are written, as the person picked it; null for a "
            "loaded one, written in the format its two measures give: a share "
            "where their figures have one format, else its numerator's"
        ),
        examples=["count"],
    )
    note: str | None = Field(description="A line of explanation shown with it")
    saved_at: datetime = Field(description="When it was last saved, or loaded")
    offered: bool = Field(
        description=(
            "Whether the catalogue offers it among the ratios: false where a side "
            "names what is gone, or a loaded one has a built-in ratio's key"
        )
    )


class TimeRangeSchema(BaseModel):
    """A time range a state names by a key."""

    key: str = Field(examples=["d7"])
    label: str = Field(examples=["Last 7 days"])
    line: str = Field(description="What it holds")


class QuotaWeekSchema(BaseModel):
    """A quota week, from one reset of the subscription's seven-day window
    to the next. It is labelled by the ISO week of its Thursday, the first
    in UTC it holds a moment of; a week cut short with no Thursday in it, by
    the date in UTC it starts on. Two weeks may share a label."""

    starts_at: datetime = Field(
        description="When it starts: its key, which a state names it by",
        examples=["2026-11-12T10:00:00Z"],
    )
    ends_at: datetime = Field(
        description=(
            "When it ends, exclusive: where the next starts, or for the running "
            "week the reset its latest reading names"
        ),
        examples=["2026-11-19T10:00:00Z"],
    )
    year: int | None = Field(
        description="The ISO year of the week it is labelled by; null with `week`",
        examples=[2026],
    )
    week: int | None = Field(
        description=(
            "The ISO week it is labelled by; null for a week labelled by `starts_on`"
        ),
        examples=[46],
    )
    starts_on: date | None = Field(
        description=(
            "The date in UTC it starts on, for a week cut short with no Thursday "
            "in it, which that date labels; null for a week labelled by `week`"
        ),
        examples=[None],
    )
    running: bool = Field(description="Whether it is the running week, the latest")


class CatalogueResponseSchema(BaseModel):
    """One part of the catalogue: the fields of the part asked for are set,
    the others null."""

    part: CataloguePart
    dimensions: list[DimensionSchema] | None = Field(
        default=None,
        description="`dimensions`: every dimension, in the catalogue's order",
    )
    markers: list[MarkerSchema] | None = Field(
        default=None, description="`dimensions`: every kind of marker"
    )
    facts: list[FactSchema] | None = Field(default=None, description="`measures`")
    figures: list[FigureSchema] | None = Field(default=None, description="`measures`")
    aggregates: list[AggregateSchema] | None = Field(
        default=None, description="`measures`"
    )
    grains: list[GrainSchema] | None = Field(default=None, description="`measures`")
    ratios: list[RatioSchema] | None = Field(
        default=None,
        description="`measures`: the built-in ratios, then the stored ones",
    )
    ranges: list[TimeRangeSchema] | None = Field(default=None, description="`time`")
    quota_weeks: list[QuotaWeekSchema] | None = Field(
        default=None,
        description=(
            "`time`: every quota week the record holds, newest first, the running "
            "one first"
        ),
    )
    zone: str | None = Field(
        default=None,
        description="`time`: the zone the day, the weekday and the hour are derived in",
        examples=["Europe/Amsterdam"],
    )
    sitting_gap_seconds: float | None = Field(
        default=None, description="`time`: the gap that ends a sitting, in seconds"
    )
    saved_views: list[SavedViewSchema] | None = Field(
        default=None,
        description=(
            "`stored`: the system views, then those a person saved, each list by name"
        ),
    )
    quick_filters: list[QuickFilterSchema] | None = Field(
        default=None,
        description="`stored`: every quick filter, in the order they were made",
    )
    custom_ratios: list[CustomRatioSchema] | None = Field(
        default=None,
        description=(
            "`stored`: every stored ratio, the loaded ones, then a person's, each "
            "list by name"
        ),
    )


class AddressQuerySchema(BaseModel):
    """A view's state to check."""

    state: str = Field(
        description=(
            "The view's state as the URL writes it after `#dash/`, `#dash/` "
            "before it or not; an entry, its focus alone (`f=<dimension>:<key>`), "
            "is filled in from the record"
        ),
        examples=["t=qw&by=project&m=cost.sum&col=none"],
    )
    fix_time: bool = Field(
        default=False,
        description=(
            "Write the time range as it stands now: a range of days as its two "
            "dates, a range of quota weeks as their keys"
        ),
    )


class AddressResponseSchema(BaseModel):
    """A view's state, read and checked."""

    address: str = Field(
        description="The view's address, its state in its normal form after `#dash/`",
        examples=["#dash/t=qw&by=project&m=cost.sum&col=none"],
    )
    look: list[str] = Field(
        description=(
            "Its look-only parts as the address writes them, which no answer "
            "of the engine reads"
        ),
        examples=[["rel=1"]],
    )
    notes: list[str] = Field(
        description="A note for each part it dropped, a quick filter or a ratio that is gone"
    )


Key = int | uuid.UUID | datetime | date | str | None
"""A value of a dimension, typed as its dimension reads it: a whole number,
an id, an instant, a date, a text; null for the row with none."""


class StateQuerySchema(BaseModel):
    """A view's state, as the URL writes it."""

    state: str = Field(
        description=(
            "The view's state as the URL writes it after `#dash/`, `#dash/` "
            "before it or not; an entry, its focus alone, is filled in from "
            "the record"
        ),
        examples=["t=qw&by=project&m=cost.sum&col=none"],
    )


class SpanSchema(BaseModel):
    """A span of the time a view reads, its end the instant before which it
    ends."""

    start: datetime | None = Field(description="Its start; null, open")
    end: datetime | None = Field(description="Its end, exclusive; null, open")


class RowsDimensionSchema(BaseModel):
    """The dimension the rows are By."""

    key: str = Field(examples=["project"])
    label: str = Field(examples=["Project"])
    group: Group


class StandInSchema(BaseModel):
    """The measure answered in a refused one's place."""

    key: str = Field(
        description="It as the view's normal form writes a measure",
        examples=["kind_cost.sum"],
    )
    label: str = Field(description="Its figure's label, or its ratio's")


class RowsMeasureSchema(BaseModel):
    """A measure as the rows answer it, in the view's order."""

    key: str = Field(
        description="The measure as the view's normal form writes it",
        examples=["cost.median.conversation"],
    )
    label: str = Field(description="Its figure's label, or its ratio's")
    format: Format = Field(description="The format of what is answered")
    aggregate: str | None = Field(description="Its aggregate; null for a ratio")
    grain: str | None = Field(
        description=(
            "The part its items are; null for its fact's own rows, and for a ratio"
        )
    )
    stacks: bool = Field(
        description="Whether it splits by the color, each row's `split` holding it"
    )
    refused: str | None = Field(
        description=(
            "Why the By refuses it, where it does: its values are its "
            "stand-in's, or null where none stands in"
        )
    )
    stand_in: StandInSchema | None = Field(
        description="The measure answered in its place, where it is refused"
    )
    median: float | None = Field(
        description=(
            "The peers' median of its rows' values: never a row holding the "
            "focus, a thing still running or the row of none, and of the "
            "focus's role where it is a row of the By; null where no peer has "
            "a value"
        )
    )
    over: str | None = Field(
        description="What the median is over, in words, null with it",
        examples=["3 ended Pilot sessions"],
    )


class ColorValueSchema(BaseModel):
    """A value of the color."""

    key: Key = Field(
        description="The value, typed as its dimension reads it; null for none, or for the values folded"
    )
    label: str | None = Field(description="Its label; null where the key is its own")
    total: float | None = Field(
        description="The first stacked measure's amount on the All row"
    )
    others: int = Field(
        description="The count of values folded into it; 0 for a value of its own"
    )


class ColorSchema(BaseModel):
    """The color the stacked measures split by."""

    key: str = Field(description="A dimension's key, or `token_kind`")
    label: str
    values: list[ColorValueSchema] = Field(
        description=(
            "Its values, by the first stacked measure's amount, the largest "
            "first, or the token kinds in their order; empty where no measure "
            "stacks"
        )
    )


class LineSchema(BaseModel):
    """The All row: each measure's value, in the view's order."""

    values: list[float | None] = Field(
        description="Each measure's value; null where it has no item here"
    )
    n: list[int] = Field(description="Each measure's items with a value here")
    split: list[list[float] | None] | None = Field(
        description=(
            "With a color, each measure's amounts over the color's values, in "
            "their order; null for a measure that does not stack"
        )
    )
    marks: list[float | None] | None = Field(
        description=(
            "Where a chip marks values or each item, each measure's part on "
            "the rows it marks, 0 on a row not marked, the All row's the sum "
            "of its rows'; null for a measure that does not add up"
        )
    )


class ByRowSchema(LineSchema):
    """A row of the By."""

    key: Key = Field(description="The By's value, typed as the By reads it")
    label: str | None = Field(
        description="Its label; null where the key is its own, as a date or a time"
    )
    at: datetime | None = Field(
        description=(
            "The instant its value is at, where the By's values have one: a "
            "Pilot session's or a Pilot turn's start, a conversation's first "
            "Call, a Call's end; null for another By and on the row of none"
        )
    )
    focus: bool = Field(description="Whether it holds the view's focus")
    marked: bool = Field(
        description=(
            "Whether every mark holds on it: each marked threshold, the "
            "outlier rows' chip where it marks, and a row a marked chip keeps"
        )
    )


class SortSchema(BaseModel):
    """The order of the rows."""

    direction: Literal["asc", "desc"]
    column: str = Field(
        description="A measure as the normal form writes it, or label, axis or n"
    )


class RowsResponseSchema(BaseModel):
    """A view's rows."""

    address: str = Field(
        description="The view's address, its state in its normal form after `#dash/`"
    )
    look: list[str] = Field(
        description="Its look-only parts as the address writes them"
    )
    notes: list[str] = Field(description="A note for each part it dropped")
    zone: str = Field(
        description="The zone the view's days, weekdays and hours are in",
        examples=["Europe/Amsterdam"],
    )
    window: list[SpanSchema] | None = Field(
        description="The time it reads; null for all time, empty for none of it"
    )
    by: RowsDimensionSchema
    measures: list[RowsMeasureSchema]
    color: ColorSchema | None
    all: LineSchema
    rows: list[ByRowSchema] = Field(
        description=(
            "The By's rows, in the sort: those a threshold or the outlier "
            "rows' chip keeps, where one does"
        )
    )
    total_rows: int = Field(description="The By's rows, those answered and the rest")
    sort: SortSchema


class WordsQuerySchema(StateQuerySchema):
    """A view's state, and the rows to tell in words: a view's rows, a
    series' points or its lanes."""

    things: list[str] = Field(
        default_factory=list,
        description=(
            "Rows to tell whatever their rank, each a token, "
            "`<dimension>:<key>`, as a state's focus writes a thing"
        ),
        examples=[["project:42"]],
    )
    rows: int = Field(
        default=10, ge=0, description="The leading rows to tell; 0 for none"
    )
    budget: int = Field(
        default=BUDGET,
        ge=1,
        le=BUDGET,
        description=(
            "The most bytes the answer takes as JSON, 16 KB at most: past it the "
            "answer cuts rows and the color's values, and says so in `cut`"
        ),
    )


class BandWordsSchema(BaseModel):
    """The band's latest value: the rolling quartiles at the last point, or
    dot, a series draws them at."""

    first: float
    median: float
    third: float


class BaselineSchema(BaseModel):
    """What a figure is set against: the peers' median and quartiles, how
    many the peers are and what they are."""

    median: float = Field(description="The median the screen draws")
    first: float = Field(description="The peers' first quartile")
    third: float = Field(description="The peers' third quartile")
    count: int = Field(description="How many the peers are")
    over: str = Field(
        description="What the peers are, in words", examples=["3 ended Pilot sessions"]
    )


class MeasureWordsSchema(BaseModel):
    """A measure told in words, in the view's order."""

    key: str = Field(
        description="The measure as the view's normal form writes it",
        examples=["cost.median.psession"],
    )
    name: str = Field(examples=["Cost (median per Pilot session)"])
    unit: str = Field(
        description="What its figures are counted in", examples=["US dollars"]
    )
    definition: str = Field(
        description=(
            "What it is: its figure, its aggregate over its items and the rows "
            "its filters keep, or a ratio's numerator and denominator"
        )
    )
    total: float | None = Field(
        description="Its value on the All row; null where it has no item"
    )
    baseline: BaselineSchema | None = Field(
        description=(
            "The peers' median of its rows' values, the one the screen draws: "
            "never a row holding the focus, a thing still running or the row "
            "of none; null where no peer has a value"
        )
    )
    refused: str | None = Field(
        description="Why the By refuses it, where it does; its values are then its stand-in's"
    )
    stand_in: str | None = Field(
        description="The measure answered in its place, as the normal form writes it"
    )
    band: BandWordsSchema | None = Field(
        description=(
            "A series' band at its last point, or dot: the rolling median and "
            "quartiles of the values before it; null where the view draws no band"
        )
    )


class NamedSchema(BaseModel):
    """A value named: its token and its label."""

    token: str = Field(
        description="As `<dimension>:<key>`", examples=["conversation:0b6f…"]
    )
    label: str = Field(examples=["code-writer · Review phase 3"])


class RowWordsSchema(BaseModel):
    """A row of the By told in words."""

    token: str = Field(
        description=(
            "The row as `<dimension>:<key>`, as `things` takes it and a state's "
            "focus writes a thing"
        ),
        examples=["project:42"],
    )
    label: str = Field(
        description="Its label, a time in the view's zone with its offset"
    )
    at: datetime | None = Field(
        description="The instant its value is at, with its offset, where the By's values have one"
    )
    rank: int = Field(description="Its place in the view's order, from 1")
    focus: bool = Field(description="Whether it holds the view's focus")
    marked: bool = Field(description="Whether every mark of the view holds on it")
    values: list[float | None] = Field(
        description="Each measure's value; null where it has no item here"
    )
    times: list[float | None] = Field(
        description=(
            "Each value's multiple of its measure's median; null where either "
            "is null or the median is 0"
        )
    )
    drill: str | None = Field(
        description=(
            "The view a click on the row gives, an address as `address` is, its "
            "time range fixed as that one's; a Call's row opens the reader on "
            "its conversation; null where the row drills into nothing"
        )
    )
    open: str | None = Field(
        description=(
            "The path of the row's page in the app, where its value is a thing "
            "that has one: a project's, a work item's session log"
        ),
        examples=["/projects/recipe-box"],
    )
    conversation: NamedSchema | None = Field(
        description="A Call's row alone: the conversation it is of, by its token "
        "and its name, with no text of it"
    )
    starts_at: datetime | None = Field(
        description=(
            "Where it lies in time, with its offset: a series' point in order its "
            "place on the axis, over time its span's start; a lane its first call"
        )
    )
    ends_at: datetime | None = Field(
        description=(
            "A series' point over time its span's end, exclusive; a lane its last call"
        )
    )


class MarkerWordsSchema(BaseModel):
    """A marker in range: where a value was first seen, or where a role's
    model or effort changed."""

    kind: str = Field(examples=["Claude Code version"])
    at: datetime = Field(description="Its moment, with its offset")
    label: str = Field(
        description="What it followed and became",
        examples=["code-writer: claude-opus-5-5 xhigh → claude-fable-5-2 high"],
    )


class ColorWordsValueSchema(BaseModel):
    """A value of the color, told in words."""

    token: str = Field(examples=["model:claude-opus-5-5"])
    label: str
    total: float | None = Field(
        description="The amount of the measure the color splits on the All row"
    )


class ColorWordsSchema(BaseModel):
    """The color told in words: its largest values."""

    key: str = Field(description="A dimension's key, or `token_kind`")
    label: str
    measure: str | None = Field(
        description="The measure its amounts are of; null where no measure splits by it"
    )
    values: list[ColorWordsValueSchema] = Field(
        description="Its five largest values, the largest first"
    )
    more: int = Field(description="How many values it has besides those")


class ViewWordsResponseSchema(BaseModel):
    """What a view shows, in words: its rows, a series' points or its lanes."""

    address: str = Field(
        description=(
            "The view read, in its normal form after `#dash/`, its time range "
            "fixed as it stood at the call: the link to give a person"
        )
    )
    as_of: datetime | None = Field(
        description=(
            "When the collector last walked, with its offset: how fresh the "
            "figures of the transcripts are; null before a first walk"
        )
    )
    shown: str = Field(
        description="The view in one line of words",
        examples=["Cost (sum) by Project, in rows, this quota week"],
    )
    presentation: Literal["rows", "table", "order", "time", "lanes"] = Field(
        description=(
            "How the view draws its rows: in rows or a table, a series in order "
            "or over time, whose rows are its points, or lanes, whose rows are "
            "its lanes"
        )
    )
    scope: list[str] = Field(
        description="What the view keeps and marks, in words: its focus, its drill, its chips"
    )
    window: list[SpanSchema] | None = Field(
        description=(
            "The time it reads, with its offset; null for all time, empty for "
            "none of it"
        )
    )
    by: RowsDimensionSchema
    order: str = Field(
        description="The rows' order, in words",
        examples=["By Cost (sum), the largest first"],
    )
    measures: list[MeasureWordsSchema]
    rows: list[RowWordsSchema] = Field(
        description="The rows asked for, in the view's order"
    )
    total_rows: int = Field(description="The view's rows, those told and the rest")
    color: ColorWordsSchema | None = Field(
        description=(
            "The view's color, by its largest values: in lanes, the one their "
            "runs are drawn in; null where the view has none"
        )
    )
    markers: list[MarkerWordsSchema] | None = Field(
        description=(
            "A series' markers within the span of its axis, the earliest first; "
            "null where the view draws none"
        )
    )
    notes: list[str] = Field(
        description=(
            "What is not wrong but probably not meant: a part dropped, a thing "
            "asked for that no row holds, a filter's value that keeps no row "
            "with the nearest that would, a median over fewer than five peers "
            "or over none, a range the calls do not reach"
        )
    )
    cut: list[str] = Field(
        description=(
            "What the answer left out to keep within its budget, in the order "
            "cut: the leading rows the things asked for did not name, then the "
            "color's values, then the markers, then the rows the things named"
        )
    )


class RollSchema(BaseModel):
    """The rolling median's and its band's length."""

    read: int = Field(description="The values with one it reads", examples=[10])
    before: int = Field(
        description="The values with one before it that it draws from",
        examples=[15],
    )


class BandSchema(BaseModel):
    """The rolling quartiles at a point or a dot."""

    first: float
    median: float
    third: float


class DotSchema(BaseModel):
    """An item of a panel's grain in a point."""

    point: int = Field(description="The point's place among the points, from 0")
    key: Key = Field(description="The item, typed as its part reads it")
    label: str | None = Field(description="Its name; null where the key is its own")
    value: float = Field(description="Its figure in the point")
    at: datetime = Field(description="Its first moment in the point")
    focus: bool = Field(description="Whether it is the view's focus")


class PanelSchema(RowsMeasureSchema):
    """A measure as a series draws it, in the view's order; its `median` the
    points', or the dots', those holding the focus left out."""

    kind: Literal["column", "point", "items"] = Field(
        description=(
            "A column per point, a sum or a count, stacked by the color; the "
            "items' dots in each point, a measure over a part's items other "
            "than the points' own; else one dot at each point, a ratio among them"
        )
    )
    outliers: list[int] = Field(
        description="The places of its outlying points, or of its dots, from 0"
    )
    band: list[BandSchema | None] | None = Field(
        description=(
            "The band at each point, or each dot, null before it draws; null "
            "where it draws none"
        )
    )
    before: int = Field(
        description="The values before the range the band read before the first"
    )
    dots: list[DotSchema] | None = Field(
        description=(
            "Its items in each point, in the points' order, then by their first "
            "moments; null where it draws no dots"
        )
    )
    cut: bool = Field(description="Whether dots past those answered were left out")


class PointSchema(ByRowSchema):
    """A point of a series, a row of the dimension it asks."""

    axis: datetime | None = Field(
        description="In order, the member's place on its axis"
    )
    starts_at: datetime | None = Field(
        description="Over time by a span of time, the point's start"
    )
    ends_at: datetime | None = Field(
        description="Over time by a span of time, the point's end, exclusive"
    )


class SightingSchema(BaseModel):
    """A marker: where a value of its kind's dimension was first seen."""

    kind: str = Field(description="Its kind's key", examples=["claude_code_version"])
    value: Key = Field(description="The value first seen", examples=["2.1.318"])
    before: Key = Field(description="The value it followed", examples=["2.1.317"])
    at: datetime = Field(description="Its first moment")


class ConfigurationSchema(BaseModel):
    """The model and the effort a role ran with."""

    model: str = Field(examples=["claude-opus-4-5"])
    effort: str | None = Field(
        description="As Claude Code wrote it; null where it wrote none",
        examples=["high"],
    )


class ShiftSchema(BaseModel):
    """A marker of a role's configuration: where a Work Unit of the role ran
    on another model or effort than the unit of the role before it, each
    unit's those of its first Call on a main thread."""

    kind: str = Field(description="Its kind's key", examples=["model"])
    role: str = Field(description="The role, as the labeller names it")
    value: ConfigurationSchema = Field(description="The configuration it ran on")
    before: ConfigurationSchema = Field(
        description="The one the role's unit before it ran on"
    )
    at: datetime = Field(
        description="When the unit's work began, else its first Call's moment"
    )


class SeriesResponseSchema(BaseModel):
    """A view's series."""

    address: str = Field(
        description="The view's address, its state in its normal form after `#dash/`"
    )
    look: list[str] = Field(
        description="Its look-only parts as the address writes them"
    )
    notes: list[str] = Field(description="A note for each part it dropped")
    zone: str = Field(
        description="The zone the view's days, weekdays and hours are in",
        examples=["Europe/Amsterdam"],
    )
    window: list[SpanSchema] | None = Field(
        description="The time it reads; null for all time, empty for none of it"
    )
    presentation: Literal["order", "time"]
    by: RowsDimensionSchema = Field(
        description="The dimension it asks: in order its order dimension, over time its grain"
    )
    roll: RollSchema
    measures: list[PanelSchema]
    color: ColorSchema | None
    all: LineSchema
    points: list[PointSchema] = Field(
        description=(
            "The dimension's values in the order of the axis, the earliest "
            "first, those a threshold or the outlier rows' chip keeps"
        )
    )
    total_points: int = Field(description="The points, those answered and the rest")
    off_axis: ByRowSchema | None = Field(
        description="The row with none, which is no point"
    )
    markers: list[SightingSchema | ShiftSchema] = Field(
        description=(
            "Within the span of the axis, by kind, each in the order first "
            "seen: a version's sightings, then a role's configuration's changes"
        )
    )


class SeenKindSchema(BaseModel):
    """A kind of event the strip holds."""

    key: str = Field(examples=["api_error"])
    label: str = Field(examples=["API error"])
    is_error: bool = Field(description="Whether an event of it counts as an error")
    total: int = Field(description="Its events over every bucket")


class BucketSchema(BaseModel):
    """A point's events."""

    key: Key = Field(description="The point's key, typed as the dimension reads it")
    counts: list[int] = Field(description="Each kind's events, in the kinds' order")
    errors: int = Field(description="Its events that count as errors")


class StripResponseSchema(BaseModel):
    """A series' events strip."""

    address: str = Field(
        description="The view's address, its state in its normal form after `#dash/`"
    )
    look: list[str] = Field(
        description="Its look-only parts as the address writes them"
    )
    notes: list[str] = Field(description="A note for each part it dropped")
    zone: str = Field(examples=["Europe/Amsterdam"])
    window: list[SpanSchema] | None = Field(
        description="The time it reads; null for all time, empty for none of it"
    )
    by: RowsDimensionSchema = Field(description="The dimension the series asks")
    kinds: list[SeenKindSchema] = Field(
        description="The kinds it holds, the errors first, each group by its count"
    )
    buckets: list[BucketSchema] = Field(description="The points that hold an event")
    refused: str | None = Field(
        description="Why it holds none, where the events lack the dimension"
    )


class RunSchema(BaseModel):
    """A run of a lane's rows: consecutive rows of one value of the runs'
    color and one thread, with no wait in it."""

    starts_at: datetime = Field(description="Its first row's moment")
    ends_at: datetime = Field(
        description=(
            "The next run's first moment, or its own last row's where a wait or "
            "the lane's end follows it"
        )
    )
    color: int = Field(
        description="Its value's place among `run_color`'s values, from 0"
    )
    conversation: uuid.UUID | None = Field(
        description=(
            "Its thread, a merged run's that of the costlier of the two it was "
            "merged from; null for a Turn standing in"
        )
    )
    n: int = Field(description="Its rows")
    cost: float | None = Field(description="Its rows' cost; null where none has one")


class RunColorValueSchema(BaseModel):
    """A value the lanes' runs are colored by."""

    key: Key = Field(
        description="The value, typed as its dimension reads it; null for none, or for the values folded"
    )
    label: str | None = Field(description="Its label; null where the key is its own")
    total: float | None = Field(description="Its runs' cost; null where none has one")
    others: int = Field(
        description="The count of values folded into it; 0 for a value of its own"
    )


class RunColorSchema(BaseModel):
    """What the lanes' runs are colored by: the view's color where it names
    one the Calls carry, else the Segment's kind."""

    key: str = Field(
        description="A dimension's key: the view's color's, else `segment_kind`",
        examples=["segment_kind"],
    )
    label: str
    values: list[RunColorValueSchema] = Field(
        description=(
            "The values the runs hold: a color's by their runs' cost, the "
            "largest first, past twelve folded into one; the Segment kinds in "
            "their list's order, none last"
        )
    )


class WaitSchema(BaseModel):
    """A gap between a lane's rows."""

    starts_at: datetime = Field(description="The moment of the row before it")
    ends_at: datetime = Field(description="The moment of the row that ends it")
    conversation: uuid.UUID | None = Field(
        description="The thread of the row that ends it; null for a Turn standing in"
    )
    call: int | None = Field(
        description="The Call that ends it; null for a Turn standing in"
    )
    past_ttl: bool = Field(
        description=(
            "Whether that Call waited past the cache's lifetime, its own wait "
            "spanning the gap"
        )
    )
    n: int = Field(description="The waits merged into it")


class EventDetailSchema(BaseModel):
    """An event's one short detail, from the fact behind it; each part null
    where its fact has none, as one not read yet."""

    qualifier: str | None = Field(
        description=(
            "A stored event's one qualifier as its source gives it: an API "
            "error's status"
        ),
        examples=["529"],
    )
    tool: str | None = Field(
        description="The tool whose output was saved, or whose use was denied",
        examples=["Bash"],
    )
    characters: int | None = Field(
        description="A saved output's full size, in characters", examples=[90000]
    )
    denial: str | None = Field(description="A denial's kind", examples=["rule"])
    command: str | None = Field(description="A failed hook's command")
    trigger: str | None = Field(description="A compaction's trigger", examples=["auto"])
    model: str | None = Field(
        description="A fallback's model: the one that answered in the asked one's place"
    )


class LaneEventSchema(BaseModel):
    """An event on a lane."""

    at: datetime
    kind: str = Field(examples=["api_error"])
    is_error: bool = Field(description="Whether its kind counts as an error")
    key: str = Field(
        description="Its key as an item: its kind and the id of the row that records it",
        examples=["api_error:12"],
    )
    conversation: uuid.UUID | None = Field(description="Its thread")
    call: int = Field(description="The Call it is held on")
    cost: float | None = Field(
        description="The cost of the Calls it is held on, a cache miss's its cost"
    )
    detail: EventDetailSchema | None = Field(
        description="Its detail; null where it holds more than one"
    )
    n: int = Field(description="The events of its kind merged into it")


class LaneSchema(ByRowSchema):
    """A lane: a row of the By that holds Calls in the window and the scope."""

    starts_at: datetime | None = Field(description="Its first row's moment")
    ends_at: datetime | None = Field(description="Its last row's moment")
    runs: list[RunSchema] = Field(description="In time order")
    waits: list[WaitSchema] = Field(description="In time order")
    events: list[LaneEventSchema] = Field(description="In time order")


class LanesResponseSchema(BaseModel):
    """A view's lanes."""

    address: str = Field(
        description="The view's address, its state in its normal form after `#dash/`"
    )
    look: list[str] = Field(
        description="Its look-only parts as the address writes them"
    )
    notes: list[str] = Field(description="A note for each part it dropped")
    zone: str = Field(examples=["Europe/Amsterdam"])
    window: list[SpanSchema] | None = Field(
        description="The time it reads; null for all time, empty for none of it"
    )
    by: RowsDimensionSchema
    measures: list[RowsMeasureSchema]
    color: ColorSchema | None
    all: LineSchema
    lanes: list[LaneSchema] = Field(
        description=(
            "The By's rows that hold Calls, the earliest first, those a "
            "threshold or the outlier rows' chip keeps"
        )
    )
    run_color: RunColorSchema
    total_lanes: int = Field(description="The lanes, those answered and the rest")
    starts_at: datetime | None = Field(description="The first lane's first moment")
    ends_at: datetime | None = Field(description="The lanes' last moment")
    weeks: list[datetime] = Field(
        description="The instants a quota week starts at within the span"
    )
    kinds: list[SeenKindSchema] = Field(
        description="The kinds of event the lanes hold, the errors first"
    )
    wait_seconds: float = Field(
        description="The gap between a lane's rows from which it is a wait"
    )
    resolution: float | None = Field(
        description=(
            "The seconds within which runs, waits and events were merged, past "
            "the bound on how many the lanes carry; null where none were"
        )
    )


class ItemColumnSchema(BaseModel):
    """A figure an item carries."""

    key: str = Field(examples=["cost"])
    label: str = Field(examples=["Cost"])
    format: Format
    kinds: list[str] | None = Field(
        description="The token kinds it splits by, where it has them"
    )


class ShownSchema(BaseModel):
    """The value of a dimension shown with an item."""

    key: Key = Field(description="The value, typed as its dimension reads it")
    label: str | None = Field(description="Its label; null where the key is its own")


class ItemSchema(BaseModel):
    """An item."""

    key: Key = Field(
        description=(
            "The item, typed as its grain reads it: an event's key is its kind "
            "and the id of the row that records it; null on a Turn standing in "
            "for its Calls"
        )
    )
    label: str | None = Field(description="Its name; null where the key is its own")
    first: datetime | None = Field(description="Its first row's moment")
    last: datetime | None = Field(description="Its last row's moment")
    values: list[float | None] = Field(
        description="Each of the grain's figures, taken together over its rows"
    )
    kinds: list[list[float] | None] = Field(
        description="Each figure's split by its token kinds, null for one without"
    )
    shown: list[ShownSchema] = Field(
        description="Each dimension the grain shows, on an item that is one row"
    )
    focus: bool = Field(description="Whether it is the view's focus")
    conversation: uuid.UUID | None = Field(
        description="An item that is one row: its thread"
    )
    session: uuid.UUID | None = Field(
        description="An item that is one row: its Session of Pilot's"
    )
    turn_seq: int | None = Field(description="An item that is one row: its Turn")
    call: int | None = Field(description="An item that is one row: its Call")
    detail: EventDetailSchema | None = Field(description="An event's detail")


class SelectedSchema(BaseModel):
    """The row of the view the items are of."""

    key: Key = Field(description="Its key, null for the row with none")


class OpenedSchema(BaseModel):
    """The item whose calls the items are."""

    grain: str = Field(examples=["conversation"])
    key: Key


class ItemsResponseSchema(BaseModel):
    """A view's items."""

    address: str = Field(
        description="The view's address, its state in its normal form after `#dash/`"
    )
    look: list[str] = Field(
        description="Its look-only parts as the address writes them"
    )
    notes: list[str] = Field(description="A note for each part it dropped")
    zone: str = Field(examples=["Europe/Amsterdam"])
    window: list[SpanSchema] | None = Field(
        description="The time it reads; null for all time, empty for none of it"
    )
    grain: GrainSchema
    by: RowsDimensionSchema = Field(
        description="The dimension the view asks its rows by"
    )
    selected: SelectedSchema | None = Field(
        description="The row the items are of; null for every row"
    )
    opened: OpenedSchema | None = Field(
        description="The item whose calls they are, where one is opened"
    )
    figures: list[ItemColumnSchema] = Field(description="What each item carries")
    shows: list[RowsDimensionSchema] = Field(
        description="The dimensions shown with an item that is one row"
    )
    items: list[ItemSchema] = Field(description="The earliest first")
    total: int = Field(description="The items, those answered and the rest")


class CallEventSchema(BaseModel):
    """An event of a call."""

    key: str = Field(examples=["api_error:12"])
    kind: str = Field(examples=["api_error"])
    label: str = Field(examples=["API error"])
    is_error: bool
    at: datetime
    detail: EventDetailSchema


class CallSchema(ItemSchema):
    """A call of a conversation."""

    position: int | None = Field(description="Its place in its file, from 1")
    in_scope: bool = Field(description="Whether the view's window and scope hold it")
    events: list[CallEventSchema] = Field(description="In time order")


class CallsResponseSchema(BaseModel):
    """A conversation's calls over all time, with no chips."""

    address: str = Field(
        description="The view's address, its state in its normal form after `#dash/`"
    )
    look: list[str] = Field(
        description="Its look-only parts as the address writes them"
    )
    notes: list[str] = Field(description="A note for each part it dropped")
    zone: str = Field(examples=["Europe/Amsterdam"])
    window: list[SpanSchema] | None = Field(
        description="The time the view reads, which `in_scope` holds a call to"
    )
    conversation: uuid.UUID
    figures: list[ItemColumnSchema] = Field(description="What each call carries")
    shows: list[RowsDimensionSchema] = Field(
        description="The dimensions shown with each call"
    )
    calls: list[CallSchema] = Field(description="In their file's order")
    total: int = Field(description="The calls, those answered and the rest")


ReaderPart = Literal["received", "sent", "after"]

ReaderBlock = Annotated[
    UserBlockSchema
    | ImageBlockSchema
    | SyntheticBlockSchema
    | AttachmentBlockSchema
    | SystemBlockSchema
    | ToolResultBlockSchema
    | TextBlockSchema
    | ThinkingBlockSchema
    | ToolCallBlockSchema,
    Field(discriminator="kind"),
]
"""A block of a conversation's reading, as its collector serves it."""


class ReadingQuerySchema(StateQuerySchema):
    """A view's state, and the batch of a conversation's calls asked."""

    batch: int | None = Field(
        default=None,
        ge=0,
        description=(
            "The batch of the calls, from 0; none, the first of `batches`, the "
            "one holding the call the state selects"
        ),
    )


class ReadingBlockQuerySchema(StateQuerySchema):
    """A view's state, and the place of one block of a conversation."""

    call: int = Field(description="The call it stands on, by its id")
    part: ReaderPart = Field(
        description=(
            "What came in before the call, what it put out, or what follows the "
            "conversation's last call"
        )
    )
    index: int = Field(ge=0, description="Its place in the part, from 0")


class ReaderBlockSchema(BaseModel):
    """A block of a conversation, cut where it is long."""

    block: ReaderBlock = Field(
        description=(
            "The block, each of its texts cut to its first 1,500 characters, "
            "the strings its tool call was given together"
        )
    )
    length: int | None = Field(
        description="Its texts' full characters where it is cut; null, whole"
    )


class ReaderCallSchema(BaseModel):
    """A call of a conversation with its blocks."""

    call: int = Field(description="The Call, by its id, as its calls name it")
    held: bool = Field(
        description="Whether the reading holds the call; one it does not has no block"
    )
    received: list[ReaderBlockSchema] = Field(
        description="What came in before it, since the call before, in order"
    )
    sent: list[ReaderBlockSchema] = Field(description="What it put out, in order")
    after: list[ReaderBlockSchema] = Field(
        description="What follows the conversation's last call, on that call alone"
    )


class PlacedBlockSchema(BaseModel):
    """A block whole, at its place."""

    call: int = Field(description="The call it stands on, by its id")
    part: ReaderPart
    index: int = Field(description="Its place in the part, from 0")
    block: ReaderBlock


class _ReaderHeadSchema(BaseModel):
    address: str = Field(
        description="The view's address, its state in its normal form after `#dash/`"
    )
    look: list[str] = Field(
        description="Its look-only parts as the address writes them"
    )
    notes: list[str] = Field(description="A note for each part it dropped")
    conversation: uuid.UUID
    status: Literal["served", "gone", "refused"] = Field(
        description=(
            "The reading served; the transcript gone from the collector's home; "
            "or the collector refused the read, could not be reached, or is not "
            "configured"
        )
    )
    why: str | None = Field(description="Why the read was refused; null otherwise")
    total: int = Field(description="The conversation's calls in the record")
    held: int = Field(description="The calls the reader holds, the first of them")
    stopped: bool = Field(
        description="Whether the reader stopped at 2,000 calls, short of `total`"
    )
    batches: list[int] = Field(
        description=(
            "The batches of 200 calls, in the order to take them: the one "
            "holding the selected call first; empty where the reading is not "
            "served"
        )
    )
    characters: int | None = Field(
        description="What the full texts add up to; null where it is not served"
    )
    whole: bool | None = Field(
        description=(
            "Whether the full texts come in one answer, at 2,000,000 characters "
            "or less; else a block's whole as it opens; null where it is not "
            "served"
        )
    )


class ReadingResponseSchema(_ReaderHeadSchema):
    """A batch of a conversation's calls, each with its blocks cut."""

    batch: int | None = Field(
        description="The batch answered; null where none is, nor any call"
    )
    calls: list[ReaderCallSchema] = Field(description="The batch's calls, in order")


class ReadingTextsResponseSchema(_ReaderHeadSchema):
    """Every block a batch cuts, whole, where the full texts come in one
    answer."""

    texts: list[PlacedBlockSchema] = Field(
        description="Empty where they do not come in one answer"
    )


class ReadingBlockResponseSchema(_ReaderHeadSchema):
    """One block of a conversation, whole."""

    block: PlacedBlockSchema | None = Field(
        description="Null where the reading is not served"
    )


class CountsQuerySchema(StateQuerySchema):
    """A view's state, and the stream the page asks its count on."""

    request_id: str | None = Field(
        None,
        description=(
            "The SSE stream the page asks on, its request id: the task is "
            "cancelled when it ends"
        ),
    )


class CountsStartedSchema(BaseModel):
    """A task started that answers a view's counts over the stream the page
    holds, to the caller alone."""

    task_id: str = Field(description="The task, as its events name it")
    status: TaskStatus = Field(description="The task's status as it starts")
    address: str = Field(
        description="The view's address, its state in its normal form after `#dash/`"
    )
    look: list[str] = Field(
        description="Its look-only parts as the address writes them"
    )
    notes: list[str] = Field(description="A note for each part it dropped")


class AttributeCountSchema(BaseModel):
    """A dimension's count of values in a view's scope."""

    dimension: str = Field(description="The dimension's key", examples=["project"])
    count: int = Field(
        description=(
            "Its values in the scope under every chip, its own included, none "
            "counting as one; an order dimension its part's"
        )
    )


class AttributeCountsSchema(BaseModel):
    """By's counts of a view: the task's result, every dimension's in the
    catalogue's order, and each progress update's `data`, a fact's as they
    are counted."""

    counts: list[AttributeCountSchema]


class QuickFilterCountSchema(BaseModel):
    """A quick filter's count in a view's scope, under the quick filters
    that are on."""

    key: str = Field(description="The quick filter's key", examples=["misses"])
    count: int = Field(
        description=(
            "What it keeps: the rows of the fact its condition is on, the items "
            "of its grain among them, or the By's rows"
        )
    )
    amount: float | None = Field(
        description=(
            "Its figure's sum over what it keeps, 0 where nothing it keeps has "
            "the figure; null where it names none"
        )
    )


class QuickFilterCountsSchema(BaseModel):
    """The quick filters' counts and amounts of a view: the task's result,
    in the catalogue's order."""

    quick_filters: list[QuickFilterCountSchema]


class ValuesQuerySchema(StateQuerySchema):
    """A view's state, the attribute whose values are listed, and the words
    they are searched by."""

    dimension: str = Field(description="The attribute's key", examples=["project"])
    search: str | None = Field(
        None,
        description="Words a value's label or key holds, the case aside",
        examples=["recipe"],
    )


class AttributeValueSchema(BaseModel):
    """One value of an attribute in a view's scope."""

    key: Key = Field(description="The value, typed as its dimension reads it")
    label: str | None = Field(
        description="Its label; null where the key is its own, as a date or a time"
    )
    count: int = Field(description="The rows of its fact that hold it")
    cost: float | None = Field(
        description="Their cost; null where its fact has no cost"
    )


class ValuesResponseSchema(BaseModel):
    """An attribute's values in a view's scope, without its own chips."""

    address: str = Field(
        description="The view's address, its state in its normal form after `#dash/`"
    )
    look: list[str] = Field(
        description="Its look-only parts as the address writes them"
    )
    notes: list[str] = Field(description="A note for each part it dropped")
    zone: str = Field(examples=["Europe/Amsterdam"])
    dimension: RowsDimensionSchema
    values: list[AttributeValueSchema] = Field(
        description=(
            "The largest cost first, else the most rows, a time's in their "
            "order; at most 200"
        )
    )
    total: int = Field(
        description="The values the search keeps, those answered and the rest"
    )


MasterDataPart = Literal["dimensions", "measures", "values", "time", "views"]


class MasterDataQuerySchema(BaseModel):
    """The part of the master data asked for, narrowed to the entries named;
    for the values, the dimension, the state whose scope they are in and the
    words they are searched by."""

    part: MasterDataPart = Field(
        description=(
            "`dimensions`: what a view is By, filtered on and colored by, and "
            "the kinds of marker; `measures`: the figures, the aggregates, the "
            "grains and the ratios; `values`: one dimension's values in a "
            "view's scope; `time`: the time ranges and the quota weeks; "
            "`views`: the saved views and the quick filters"
        )
    )
    keys: list[str] = Field(
        default_factory=list,
        description=(
            "The entries to answer, each by its key, a saved view by its name "
            "too and a value as a state writes it; every entry where none is named"
        ),
        examples=[["project", "model"]],
    )
    dimension: str | None = Field(
        default=None,
        description="`values` alone: the dimension whose values are listed",
        examples=["model"],
    )
    state: str | None = Field(
        default=None,
        description=(
            "`values` alone: the view's state whose scope the values are in, "
            "as the URL writes it after `#dash/`; all time where none is given"
        ),
        examples=["t=qw&c=project:42"],
    )
    words: str | None = Field(
        default=None,
        description="`values` alone: words a value's label or key holds, the case aside",
        examples=["opus"],
    )
    budget: int = Field(
        default=BUDGET,
        ge=1,
        le=BUDGET,
        description=(
            "The most bytes the answer takes as JSON, 16 KB at most: past it the "
            "answer cuts the part's lists, and says so in `cut`"
        ),
    )


class DataDimensionSchema(BaseModel):
    """What a view is By, filtered on and colored by."""

    key: str = Field(description="What a state names it by", examples=["project"])
    label: str = Field(examples=["Project"])
    group: Group = Field(
        description="A part of the work, an attribute, a time, or a part along an order"
    )
    definition: str = Field(description="What it is")
    focus: bool = Field(
        description=(
            "Whether a value of it is a thing, `<dimension>:<key>`, that a view "
            "opens on as `f=` and the data tools take"
        )
    )
    closed: bool = Field(
        description=(
            "Whether its values are a closed list, which a state names no other "
            "value of"
        )
    )
    base: str | None = Field(
        description="An order dimension's alone: the part it puts in order"
    )
    unit: Literal["day", "quota_week"] | None = Field(
        description=(
            "A time dimension's alone: the span of time one of its values is; "
            "null where its values come round again, as a weekday's and an "
            "hour's do"
        )
    )


class DefinedSchema(BaseModel):
    """An entry with its key, its label and what it is: a kind of marker, an
    aggregate or a time range."""

    key: str = Field(description="What a state names it by", examples=["median"])
    label: str = Field(examples=["Median"])
    definition: str = Field(description="What it is")


class DataFigureSchema(BaseModel):
    """A number of one row, which a measure takes under an aggregate at a
    grain, `<figure>.<aggregate>[.<grain>]`."""

    key: str = Field(description="What a measure names it by", examples=["cost"])
    label: str = Field(examples=["Cost"])
    definition: str = Field(description="What it is")
    unit: str = Field(description="What it is counted in", examples=["US dollars"])
    of: str = Field(description="The rows it is a number of", examples=["calls"])
    aggregate: str = Field(
        description="The aggregate a measure of it takes where it names none",
        examples=["sum"],
    )
    aggregates: list[str] = Field(description="The aggregates a measure of it takes")
    grains: list[str] = Field(description="The grains a measure of it takes")


class DataGrainSchema(BaseModel):
    """What a measure's items are: a part, or a row of its own."""

    key: str = Field(examples=["conversation"])
    one: str = Field(description="The noun of one item", examples=["conversation"])
    many: str = Field(description="The noun of several", examples=["conversations"])


class DataRatioSchema(BaseModel):
    """Two measures, the first over the second, which a measure names as
    `r:<key>`."""

    key: str = Field(examples=["overhead"])
    label: str = Field(examples=["Overhead"])
    definition: str = Field(description="What it is, and its two sides")
    unit: str = Field(description="What it is counted in", examples=["a share of 1"])
    numerator: str = Field(
        description="A measure, as a state writes it", examples=["cost.sum"]
    )
    denominator: str = Field(
        description="A measure, as a state writes it", examples=["calls.count"]
    )


class DataValueSchema(BaseModel):
    """One value of a dimension in a view's scope."""

    token: str = Field(
        description="The value as `<dimension>:<key>`, the key as a state writes it",
        examples=["model:claude-opus-4-5"],
    )
    label: str | None = Field(
        description="Its label; null where the key is its own, as a date's"
    )
    count: int = Field(
        description="The rows that hold it in the scope; 0 for a value of a "
        "closed list that none holds"
    )
    cost: float | None = Field(
        description="Their cost, in US dollars; null where its rows have no cost"
    )
    definition: str | None = Field(description="What it is, where its closed list says")


class DataQuotaWeekSchema(BaseModel):
    """A quota week, from one reset of the subscription's seven-day window
    to the next."""

    key: str = Field(
        description="What a state names it by, `t=wk,<key>`: the instant it starts",
        examples=["2026-11-12T10:00:00Z"],
    )
    label: str = Field(
        description=(
            "Its ISO week, or the date it starts on where it was cut short with "
            "no Thursday in it; two weeks may share one"
        ),
        examples=["2026-W46"],
    )
    starts_at: datetime = Field(description="When it starts, with its offset")
    ends_at: datetime = Field(description="When it ends, exclusive, with its offset")
    running: bool = Field(description="Whether it is the running week, the latest")


class DataSavedViewSchema(BaseModel):
    """A view kept under a name, for everyone."""

    name: str = Field(examples=["Projects"])
    key: str | None = Field(
        description="A system view's key; null for one a person saved"
    )
    origin: Literal["pilot", "workflow", "person"] = Field(
        description="Whose it is: Pilot's own, the workflow's or a person's"
    )
    note: str | None = Field(description="A line of explanation shown with it")
    address: str = Field(
        description="Its state in its normal form after `#dash/`, as it was saved",
        examples=["#dash/t=all&by=project&m=cost.sum&col=work_type"],
    )


class DataQuickFilterSchema(BaseModel):
    """A filter kept under a key, which a view turns on in `b=`."""

    key: str = Field(examples=["misses"])
    label: str = Field(examples=["Cache misses"])
    note: str | None = Field(description="A line of explanation shown with it")
    condition: str = Field(
        description="The chip it applies, as a state writes it after `c=`",
        examples=["miss:1"],
    )
    marks: bool = Field(
        description="Whether it marks what the chip keeps rather than filters to it"
    )
    amount: str | None = Field(
        description="The figure shown summed beside its count; null for none",
        examples=["miss_cost"],
    )
    address: str = Field(
        description="The view with it on, in its normal form after `#dash/`",
        examples=["#dash/t=qw&by=project&m=cost.sum&b=misses&col=none"],
    )


class MasterDataResponseSchema(BaseModel):
    """One part of the master data a view's state is written from: the
    fields of the part asked for are set, the others null."""

    part: MasterDataPart
    as_of: datetime | None = Field(
        description=(
            "When the collector last walked, with its offset: how fresh the "
            "values are; null before a first walk"
        )
    )
    dimensions: list[DataDimensionSchema] | None = Field(
        description="`dimensions`: in their groups, in the order a view lists them"
    )
    markers: list[DefinedSchema] | None = Field(
        description="`dimensions`: the kinds of marker a series draws, as `mk=` names them"
    )
    figures: list[DataFigureSchema] | None = Field(description="`measures`")
    aggregates: list[DefinedSchema] | None = Field(description="`measures`")
    grains: list[DataGrainSchema] | None = Field(description="`measures`")
    ratios: list[DataRatioSchema] | None = Field(
        description="`measures`: the built-in ratios, then those kept under a name"
    )
    dimension: RowsDimensionSchema | None = Field(
        description="`values`: the dimension listed"
    )
    address: str | None = Field(
        description=(
            "`values`: the view whose scope was read, in its normal form after "
            "`#dash/`, its time range fixed as it stood at the call"
        )
    )
    values: list[DataValueSchema] | None = Field(
        description=(
            "`values`: the largest cost first, else the most rows, a time's in "
            "their order, then a closed list's values none holds; at most 200"
        )
    )
    total: int | None = Field(
        description="`values`: the values the words keep, those answered and the rest"
    )
    ranges: list[DefinedSchema] | None = Field(
        description="`time`: the ranges a state names, `t=<key>`"
    )
    quota_weeks: list[DataQuotaWeekSchema] | None = Field(
        description="`time`: every quota week known, newest first"
    )
    zone: str | None = Field(
        description="`time`: the zone a range's dates, `t=c,<from>,<to>`, are read in",
        examples=["Europe/Amsterdam"],
    )
    saved_views: list[DataSavedViewSchema] | None = Field(
        description="`views`: the system views, then those a person saved, each by name"
    )
    quick_filters: list[DataQuickFilterSchema] | None = Field(
        description="`views`: in the order they were made"
    )
    notes: list[str] = Field(
        description=(
            "A note for each key that names no entry, with the nearest that "
            "would, and for each part of the values' state dropped"
        )
    )
    cut: list[str] = Field(
        description=(
            "What the answer left out to keep within its budget, in the order "
            "cut, each list from its last entry"
        )
    )


class FindQuerySchema(BaseModel):
    """The words a thing is found by, and what narrows the search."""

    words: str = Field(
        min_length=1,
        description=(
            "A name, a key, a card or a number: every word, the case aside, held "
            "by a thing's name or key, or the words a card or a number whole"
        ),
        examples=["Scale the recipes"],
    )
    kind: str | None = Field(
        default=None,
        description=(
            "The kind of thing alone, a dimension a view opens on as `f=`; every "
            "kind where none is given"
        ),
        examples=["psession"],
    )
    project: str | None = Field(
        default=None,
        description=(
            "The things of one project alone: its id, its folder, a link of the "
            "stage's to it or to a thing of it, whose folder names it, or its "
            "token; every project's where none is given"
        ),
        examples=["recipe-box"],
    )
    budget: int = Field(
        default=BUDGET,
        ge=1,
        le=BUDGET,
        description=(
            "The most bytes the answer takes as JSON, 16 KB at most: past it the "
            "answer cuts the things from the last, and says so in `cut`"
        ),
    )


class FoundThingSchema(BaseModel):
    """A thing found."""

    token: str = Field(
        description="The thing as `<dimension>:<key>`, which a view's focus and every data tool take",
        examples=["psession:0b6f…"],
    )
    kind: str = Field(
        description="The dimension it is a value of, as `kind` names it",
        examples=["psession"],
    )
    kind_name: str = Field(
        description="What it is, in words", examples=["Pilot session"]
    )
    name: str | None = Field(examples=["#12 Scale the recipes"])
    project: NamedSchema | None = Field(
        description="The project it is of; null where it is of none"
    )
    state: Literal["running", "ended"]
    first_call: datetime | None = Field(
        description="Its first call, with its offset; null where it has none"
    )
    last_call: datetime | None = Field(
        description="Its last call, with its offset; null where it has none"
    )
    cost: float | None = Field(
        description="Its calls' cost, in US dollars; null where it has none"
    )
    open: str | None = Field(
        description="The path of its page in the app; null where it has none",
        examples=["/projects/recipe-box/sessions/0b6f…"],
    )


class FoundResponseSchema(BaseModel):
    """The things the words found."""

    words: str = Field(description="The words searched")
    as_of: datetime | None = Field(
        description=(
            "When the collector last walked, with its offset: how fresh the "
            "calls are; null before a first walk"
        )
    )
    things: list[FoundThingSchema] = Field(
        description=(
            "At most 10: those the words are whole first, then by kind in the "
            "order the dimensions list them, each kind's latest begun first"
        )
    )
    total: int = Field(
        description="The things the words found, those answered and the rest"
    )
    notes: list[str] = Field(
        description="Where the words found nothing, or more than the answer holds"
    )
    cut: list[str] = Field(
        description="What the answer left out to keep within its budget"
    )


class DigestQuerySchema(BaseModel):
    """The thing a digest is of, and its sections."""

    thing: str = Field(
        min_length=1,
        description=(
            "The thing as `<dimension>:<key>`, its dimension one a view opens on, "
            "as find_work hands it back"
        ),
        examples=["psession:0b6f…"],
    )
    sections: list[Literal["now", "figures", "timeline", "problems"]] = Field(
        default_factory=list,
        description="The sections to answer; every one where none is named",
        examples=[["now"]],
    )
    gap_min: int = Field(
        default=GAP_MIN,
        ge=1,
        le=GAP_MIN_MOST,
        description="The shortest gap between two calls the timeline names, in minutes",
    )
    budget: int = Field(
        default=BUDGET,
        ge=1,
        le=BUDGET,
        description=(
            "The most bytes the answer takes as JSON, 16 KB at most: past it the "
            "answer cuts the timeline's parts and gaps, the parts far above their "
            "role's usual cost, the asks, the runs and the figures, each from its "
            "last, and says so in `cut`"
        ),
    )


class StepsSchema(BaseModel):
    """The steps a run published."""

    done: int = Field(description="How many are done")
    of: int = Field(description="How many it listed")
    in_progress: list[str] = Field(
        description="The labels of those in progress, in its list's order",
        examples=[["Review"]],
    )
    since: datetime | None = Field(
        description="When the first of those in progress began, with its offset"
    )


class RunNowSchema(BaseModel):
    """A run of the thing still going."""

    token: str = Field(
        description="The run as `<dimension>:<key>`", examples=["psession:0b6f…"]
    )
    name: str | None = Field(examples=["#12 Scale the recipes"])
    steps: StepsSchema | None = Field(
        description="The steps it published; null where it published none"
    )
    eta: EtaSchema | None = Field(
        description="The time it still takes as the app shows it; null where the app shows none"
    )
    open: str | None = Field(
        description="The path of its page in the app; null where it has none"
    )


class AskedSchema(BaseModel):
    """A document whose asks are a person's to answer."""

    document: str | None = Field(examples=["Requirements"])
    asks: int = Field(description="How many of its asks are open")
    since: datetime = Field(
        description="When the first of them came to the person, with its offset"
    )


class NowSchema(BaseModel):
    """Where the thing stands."""

    state: Literal["running", "held", "waiting", "ended"] = Field(
        description=(
            "Running; held by Pilot; waiting on a person to answer its asks; or ended"
        )
    )
    since: datetime | None = Field(
        description=(
            "Since when, with its offset: the hold's start, the first open ask's "
            "handing, the step in progress's start or the end"
        )
    )
    held: str | None = Field(
        description="The kind of hold while it is held", examples=["week_halt"]
    )
    asks: list[AskedSchema] = Field(
        description="The asks a person was handed and has not answered, by document"
    )
    runs: list[RunNowSchema] = Field(
        description="Its runs still going, the earliest begun first"
    )
    last_call: datetime | None = Field(
        description="Its last call, with its offset; null where it has none"
    )
    ended_at: datetime | None = Field(
        description="When it ended, with its offset; null while it runs"
    )
    outcome: str | None = Field(
        description="How it ended, in words; null while it runs or where nothing says",
        examples=["Done"],
    )
    address: str = Field(
        description="The view of the thing drilled into, by its parts, its time fixed"
    )


class AgainstSchema(BaseModel):
    """A figure against one set of peers."""

    baseline: BaselineSchema
    times: float | None = Field(
        description="The figure's multiple of the peers' median; null on a median of 0"
    )
    rank: int | None = Field(
        description=(
            "Its rank among the peers and it, the largest first; null where it"
            " has no value"
        )
    )
    of: int = Field(description="The peers and it")


class FigureWordsSchema(BaseModel):
    """A figure of the thing."""

    key: str = Field(
        description="The measure as a view's normal form writes it, or the time's name",
        examples=["cost.sum"],
    )
    name: str = Field(examples=["Cost (sum)"])
    unit: str = Field(
        description="What the figure is counted in", examples=["US dollars"]
    )
    definition: str
    value: float | None = Field(description="The thing's; null where it has none")
    project: AgainstSchema | None = Field(
        description=(
            "Against the peers of its project; null where none has a value, or for "
            "a project"
        )
    )
    every: AgainstSchema | None = Field(
        description="Against the peers of every project; null where none has a value"
    )


class FiguresSchema(BaseModel):
    """The thing's figures."""

    partial: bool = Field(description="Whether it still runs, so its figures grow")
    figures: list[FigureWordsSchema]
    address: str = Field(
        description="The view of the thing among its peers, its time fixed"
    )


class PartSchema(BaseModel):
    """A part of the thing one level down."""

    token: str | None = Field(
        description="The part as `<dimension>:<key>`; null for its calls in no part",
        examples=["psession:0b6f…"],
    )
    name: str | None = Field(examples=["#12 Scale the recipes"])
    start: datetime = Field(description="Its first call, with its offset")
    end: datetime = Field(description="Its last call, with its offset")
    active: float = Field(
        description=(
            "The seconds from its first call to its last, less what the thing "
            "was held or waited on a person in them"
        )
    )
    cost: float | None = Field(description="Its calls' cost in US dollars")
    round: int | None = Field(
        description="Its round among the parts that repeat it; null where none says"
    )
    outcome: str | None = Field(
        description="How it ended, in words; null while it runs or where nothing says",
        examples=["Done"],
    )


class GapSchema(BaseModel):
    """A stretch between two of the thing's calls with none in it."""

    start: datetime = Field(description="The call before it, with its offset")
    end: datetime = Field(description="The call that ended it, with its offset")
    seconds: float = Field(description="Its length")
    cause: Literal["hold", "ask", "wait", "ci_build", "unknown"] = Field(
        description=(
            "What covers the most of it: Pilot held one of the thing's sessions, "
            "an ask of it was a person's to answer, it waited on something "
            "outside, a call of it waited on a CI build; or unknown"
        )
    )
    detail: str | None = Field(
        description=(
            "The hold's kind, the ask's document, the wait's title or the build's "
            "job and number; null for unknown"
        ),
        examples=["week_halt"],
    )
    before: str | None = Field(description="The name of the part whose call ended it")


class TimelineSchema(BaseModel):
    """The thing's parts in time, and its gaps."""

    parts: list[PartSchema] = Field(description="Its parts, in the order they began")
    gap_min: int = Field(description="The shortest gap named, in minutes")
    gaps: list[GapSchema] = Field(description="Its gaps, the earliest first")
    address: str = Field(description="The view of its parts in lanes, its time fixed")


class SplitSchema(BaseModel):
    """A trouble's share of one kind or cause."""

    label: str = Field(examples=["API error"])
    count: float
    amount: float | None = Field(description="Its cost in US dollars, where it has one")


class TroubleSchema(BaseModel):
    """A kind of trouble, against the peers' median."""

    key: str = Field(examples=["misses"])
    name: str = Field(examples=["Cache misses"])
    definition: str
    count: float = Field(description="The thing's, 0 where it has none")
    median: float | None = Field(
        description="The peers' median count; null where it has no peers"
    )
    amount: float | None = Field(
        description="Its cost in US dollars; null where the trouble has none"
    )
    amount_median: float | None = Field(description="The peers' median cost")
    by: list[SplitSchema] = Field(
        description="Its count by kind or cause, the most first, where it is split"
    )


class OutlierSchema(BaseModel):
    """A part far above its role's usual cost."""

    token: str = Field(examples=["psession:0b6f…"])
    name: str | None
    role: str | None = Field(description="Its role; null where it has none")
    cost: float = Field(description="Its calls' cost in US dollars")
    against: AgainstSchema = Field(description="Against the ended parts of its role")


class ProblemsSchema(BaseModel):
    """What is out of the ordinary in the thing."""

    none: bool = Field(
        description=(
            "Whether nothing is: no trouble above its peers' median, or above "
            "none where it has no peers, and no part far above"
        )
    )
    over: str | None = Field(
        description="What the peers its troubles are set against are, in words"
    )
    troubles: list[TroubleSchema]
    outliers: list[OutlierSchema] = Field(
        description=(
            "Its parts far above their role's usual cost, by the outlier rule the "
            "dashboard draws, the furthest first, five at most"
        )
    )
    more: int = Field(description="How many more parts are far above")
    address: str = Field(description="The view of its events by kind, its time fixed")


class DigestResponseSchema(BaseModel):
    """The digest of a thing: how it goes, and its figures against its
    peers'."""

    thing: str = Field(
        description="The thing as `<dimension>:<key>`", examples=["psession:0b6f…"]
    )
    kind: str = Field(
        description="The dimension it is a value of", examples=["psession"]
    )
    kind_name: str = Field(
        description="What it is, in words", examples=["Pilot session"]
    )
    name: str | None = Field(examples=["#12 Scale the recipes"])
    project: NamedSchema | None = Field(
        description="The project it is of; null where it is of none"
    )
    as_of: datetime | None = Field(
        description=(
            "When the collector last walked, with its offset: how fresh the "
            "calls are; null before a first walk"
        )
    )
    now: NowSchema | None = Field(description="Null where it was not asked for")
    figures: FiguresSchema | None = Field(description="Null where it was not asked for")
    timeline: TimelineSchema | None = Field(
        description="Null where it was not asked for"
    )
    problems: ProblemsSchema | None = Field(
        description="Null where it was not asked for"
    )
    cut: list[str] = Field(
        description="What the answer left out to keep within its budget"
    )
