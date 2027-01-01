"""Schemas for GET /api/projects/ui/dashboard/catalogue, what a view of the dashboard
may name, a part at a call (F154.4), with what the dashboard stores (F155); for
GET /api/projects/ui/dashboard/address, a view's state checked and written back in its
normal form (F159); for GET /api/projects/ui/dashboard/rows, a view's rows (F154.1); for
POST /api/projects/ui/dashboard/counts/attributes and /counts/quick-filters, the two
counts (F154.6), each started as a task; and for GET /api/projects/ui/dashboard/values,
one attribute's values for a filter's pane.
"""

import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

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
        description=(
            "The dimension a click on its row moves the By to; a time's whose "
            "value is a span of it, the finer grain a click on its point over "
            "time steps down to"
        )
    )
    next_null: str | None = Field(
        description="The dimension a click on the row with none moves the By to"
    )
    next_held: str | None = Field(
        description=(
            "The dimension a click on its row moves the By to in place of "
            "`next`, where the row's value holds one of it in the view's time, "
            "as a project holds units of the widest kind of work: each row's "
            "own `next` says which; null where every row takes `next`"
        )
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
        description=(
            "The dimensions shown with an item that is one row of a fact, a part "
            "among them where the items listed lie in several of its values"
        )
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
            "The peers' median of its rows' values: never a row marked as "
            "holding the focus, a thing still running or the row of none, and "
            "of the focus's role where it is a row of the By; null where no "
            "peer has a value"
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
        description=(
            "The first stacked measure's amount on the All row; in a series where "
            "none stacks, that of its `colored_by`"
        )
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
            "stacks, but in a series whose points are colored"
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
    focus: bool = Field(
        description=(
            "Whether it holds the view's focus; false on every row where every row does"
        )
    )
    marked: bool = Field(
        description=(
            "Whether every mark holds on it: each marked threshold, the "
            "outlier rows' chip where it marks, and a row a marked chip keeps"
        )
    )
    next: str | None = Field(
        description=(
            "The By a click on it moves to, in the view's time whatever the "
            "view's chips keep; null on a Call's row and on a span of time, a "
            "series' point over time, where a click moves the By to none"
        ),
        examples=["psession"],
    )
    conversation: uuid.UUID | None = Field(
        description=(
            "A Call's row: its conversation, which a click on it reads; null for "
            "another By and on the row of the Turns standing in for their Calls"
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
            "The By's rows, those a threshold or the outlier rows' chip keeps, "
            "where one does: the rows holding the focus first, then in the sort"
        )
    )
    total_rows: int = Field(description="The By's rows, those answered and the rest")
    sort: SortSchema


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


class CountsQuerySchema(StateQuerySchema):
    """A view's state, and the id the page asks its count with."""

    request_id: str | None = Field(
        None,
        description=(
            "An id that the page drew: the task's events go on Core's channel "
            "`projects/page-<request_id>/tasks` too. Where the app holds an SSE "
            "stream with this request id, the task is cancelled when that ends"
        ),
    )


class CountsStartedSchema(BaseModel):
    """A task started that answers a view's counts by its events, which go to
    the caller alone."""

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
