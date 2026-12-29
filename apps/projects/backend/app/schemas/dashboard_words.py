"""Schemas for GET /api/projects/dashboard/words, what a view shows told in words for a
data tool (F150.17, F150.20); and for GET /api/projects/dashboard/digest, the digest of
a thing, for a data tool (F150.19).
"""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.dashboard.cap import BUDGET
from app.dashboard.digest import GAP_MIN, GAP_MIN_MOST
from app.schemas.dashboard import RowsDimensionSchema, SpanSchema, StateQuerySchema
from app.schemas.dashboard_data import NamedSchema
from app.schemas.projects import EtaSchema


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
    focus: bool = Field(
        description=(
            "Whether it holds the view's focus; false on every row where every row does"
        )
    )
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
            "its conversation; a point over time sets the time to its week or "
            "its day and steps the grain down, or keeps its weekday or its hour, "
            "in rows; null where the row drills into nothing"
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
        description="The amount of the color's `measure` on the All row"
    )


class ColorWordsSchema(BaseModel):
    """The color told in words: its largest values."""

    key: str = Field(description="A dimension's key, or `token_kind`")
    label: str
    measure: str | None = Field(
        description=(
            "The measure its amounts are of: the first that splits by it, or in a "
            "series where none does the one its points are colored by; null where "
            "neither is"
        )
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
            "A series' markers within the span of its axis, of the kinds the "
            "state's `mk` names, every kind where it has none, the earliest "
            "first; null where the view draws none, as with `mk=none`"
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
