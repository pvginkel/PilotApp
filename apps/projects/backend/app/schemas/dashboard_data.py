"""Schemas for GET /api/projects/dashboard/master-data, the master data a view's state
is written from, a part at a call, for a data tool (F150.21); and for GET
/api/projects/dashboard/things, things found by words, for a data tool (F150.18).
"""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.dashboard.cap import BUDGET
from app.schemas.dashboard import Group, RowsDimensionSchema


class NamedSchema(BaseModel):
    """A value named: its token and its label."""

    token: str = Field(
        description="As `<dimension>:<key>`", examples=["conversation:0b6f…"]
    )
    label: str = Field(examples=["code-writer · Review phase 3"])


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
