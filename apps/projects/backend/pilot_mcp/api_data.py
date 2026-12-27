"""What the four data tools answer, as the dashboard's query engine words
it (F150.16): the work found, a work digest, a view in words and the
master data, with the descriptions their fields share."""

from typing import Literal

from pydantic import BaseModel, Field

from pilot_mcp.api_projects import Eta

MasterDataPart = Literal["dimensions", "measures", "values", "time", "views"]

DigestSection = Literal["now", "figures", "timeline", "problems"]

GAP_MIN_DEFAULT = 30
ROWS_DEFAULT = 10
"""`read_work`'s shortest gap, in minutes, and `read_view`'s leading rows,
where a call gives none: their routes' own."""

_AS_OF = (
    "When Pilot last gathered the fleet's transcripts, with its offset: how"
    " fresh the figures of their calls are; none before the first time"
)

_CUT = (
    "What the answer left out to stay within 16 KB, in the order it was cut,"
    " each list from its last entry"
)

_ADDRESS = (
    "The view read, as the dashboard's address writes it, `#dash/` and its"
    " state in its normal form, its time range fixed as it stood at the call:"
    " the link to give a person, on the dashboard's page in Pilot's app"
)

_TOKEN = (
    "As its token, `<dimension>:<key>`, which `read_work`, `read_view`'s"
    " `things` and a view's focus take"
)

_OPEN = "The path of its page in Pilot's app; none where it has none"

_DEFINITION = "What it is"

_GROUP = (
    "`part`, a part of the work; `attribute`; `time`; or `order`, a part along an order"
)


class Named(BaseModel):
    """A thing or a value, by its token and its name."""

    token: str = Field(description=_TOKEN)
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


class FoundThing(BaseModel):
    """A thing the words found."""

    token: str = Field(description=_TOKEN)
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
    open: str | None = Field(description=_OPEN)


class FoundWork(BaseModel):
    """The things of the projects Pilot manages that the words found."""

    words: str = Field(description="The words searched")
    as_of: str | None = Field(description=_AS_OF)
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
    cut: list[str] = Field(description=_CUT)


class RunSteps(BaseModel):
    """The steps a run published."""

    done: int = Field(description="How many are done")
    of: int = Field(description="How many it listed")
    in_progress: list[str] = Field(
        description="The labels of those in progress, in its list's order"
    )
    since: str | None = Field(
        description=(
            "When the first of those in progress began, with its offset; none"
            " where none is"
        )
    )


class RunningRun(BaseModel):
    """A run of the thing that still goes: a work item's session or a job."""

    token: str = Field(description=_TOKEN)
    name: str | None = Field(description="Its name; none where it has none")
    steps: RunSteps | None = Field(
        description="The steps it published; none where it published none"
    )
    eta: Eta | None = Field(
        description=(
            "The time it still takes, as its badge in Pilot's app shows it; none"
            " where the app shows none, as no tool estimates"
        )
    )
    open: str | None = Field(description=_OPEN)


class OpenAsks(BaseModel):
    """A document whose asks wait on a person."""

    document: str | None = Field(description="Its title; none where it has none")
    asks: int = Field(description="How many of its asks are open")
    since: str = Field(
        description="When the first of them came to the person, with its offset"
    )


class WorkNow(BaseModel):
    """Where the thing stands."""

    state: Literal["running", "held", "waiting", "ended"] = Field(
        description=(
            "`running`; `held`, Pilot holding one of its sessions; `waiting`, on"
            " a person to answer its asks; or `ended`"
        )
    )
    since: str | None = Field(
        description=(
            "Since when, with its offset: the hold's start, the first open"
            " ask's coming to the person, the start of the step in progress or"
            " the end; none where none says"
        )
    )
    held: str | None = Field(
        description=(
            "The kind of Pilot's hold while it is held, by its code, as"
            " `week_halt`; none otherwise"
        )
    )
    asks: list[OpenAsks] = Field(
        description="The asks a person was handed and has not answered, by document"
    )
    runs: list[RunningRun] = Field(
        description="Its runs that still go, the earliest begun first"
    )
    last_call: str | None = Field(
        description="Its last call, with its offset; none where it has none"
    )
    ended_at: str | None = Field(
        description="When it ended, with its offset; none while it runs"
    )
    outcome: str | None = Field(
        description="How it ended, in words; none while it runs or where nothing says"
    )
    address: str = Field(
        description=(
            "The view of the thing drilled into, by its parts, its time range"
            " fixed: the link to give a person"
        )
    )


class Against(BaseModel):
    """A figure against one set of peers."""

    baseline: Baseline
    times: float | None = Field(
        description="The figure's multiple of the peers' median; none on a median of 0"
    )
    rank: int | None = Field(
        description=(
            "Its rank among the peers and it, the largest first; none where it"
            " has no value"
        )
    )
    of: int = Field(description="How many the peers and it are")


class WorkFigure(BaseModel):
    """A figure of the thing."""

    key: str = Field(
        description=(
            "The measure as a view's state writes it, or the time's name, as"
            " `cost.sum` or `elapsed`"
        )
    )
    name: str = Field(description="Its name")
    unit: str = Field(description="What it is counted in, as `US dollars` or `seconds`")
    definition: str = Field(description=_DEFINITION)
    value: float | None = Field(description="The thing's; none where it has none")
    project: Against | None = Field(
        description=(
            "Against the peers of its project; none where no peer has a value,"
            " and for a project"
        )
    )
    every: Against | None = Field(
        description="Against the peers of every project; none where no peer has a value"
    )


class WorkFigures(BaseModel):
    """The thing's figures, each against its peers'."""

    partial: bool = Field(
        description="Whether it still runs, so that its figures are partial and grow"
    )
    figures: list[WorkFigure]
    address: str = Field(
        description=(
            "The view of the thing among its peers, its time range fixed: the"
            " link to give a person"
        )
    )


class WorkPart(BaseModel):
    """A part of the thing one level down."""

    token: str | None = Field(
        description=(
            "As its token, `<dimension>:<key>`, which `read_work` takes; none"
            " for its calls in no part"
        )
    )
    name: str | None = Field(description="Its name; none where it has none")
    start: str = Field(description="Its first call, with its offset")
    end: str = Field(description="Its last call, with its offset")
    active: float = Field(
        description=(
            "The seconds from its first call to its last, less what the thing"
            " was held or waited on a person in them"
        )
    )
    cost: float | None = Field(description="Its calls' cost, in US dollars")
    round: int | None = Field(
        description="Its round among the parts that repeat it; none where none says"
    )
    outcome: str | None = Field(
        description="How it ended, in words; none while it runs or where nothing says"
    )


class Gap(BaseModel):
    """A stretch between two of the thing's calls with none in it."""

    start: str = Field(description="The call before it, with its offset")
    end: str = Field(description="The call that ended it, with its offset")
    seconds: float = Field(description="Its length, in seconds")
    cause: Literal["hold", "ask", "wait", "ci_build", "unknown"] = Field(
        description=(
            "What covers the most of it: `hold`, Pilot held one of the thing's"
            " sessions; `ask`, an ask of it was a person's to answer; `wait`, it"
            " waited on a card or a time; `ci_build`, a call of it waited on a"
            " CI build; or `unknown`"
        )
    )
    detail: str | None = Field(
        description=(
            "The hold's kind, the ask's document, the wait's title or the"
            " build's job and number; none for `unknown`"
        )
    )
    before: str | None = Field(
        description="The name of the part whose call ended it; none where it has none"
    )


class WorkTimeline(BaseModel):
    """The thing's parts in time, and its gaps."""

    parts: list[WorkPart] = Field(description="Its parts, in the order they began")
    gap_min: int = Field(description="The shortest gap named, in minutes")
    gaps: list[Gap] = Field(description="Its gaps, the earliest first")
    address: str = Field(
        description=(
            "The view of its parts in lanes, its time range fixed: the link to"
            " give a person"
        )
    )


class TroubleSplit(BaseModel):
    """A trouble's share of one kind or cause."""

    label: str = Field(description="The kind or the cause")
    count: float = Field(description="How many")
    amount: float | None = Field(
        description="Their cost, in US dollars; none where it has none"
    )


class Trouble(BaseModel):
    """A kind of trouble, against the peers' median."""

    key: str = Field(description="Its key, as `misses`")
    name: str = Field(description="Its name")
    definition: str = Field(description=_DEFINITION)
    count: float = Field(description="The thing's, 0 where it has none")
    median: float | None = Field(
        description="The peers' median count; none where it has no peers"
    )
    amount: float | None = Field(
        description="Its cost, in US dollars; none where the trouble has none"
    )
    amount_median: float | None = Field(
        description="The peers' median cost; none where it has none"
    )
    by: list[TroubleSplit] = Field(
        description="Its count by kind or cause, the most first, where it is split"
    )


class Outlier(BaseModel):
    """A part far above its role's usual cost."""

    token: str = Field(description=_TOKEN)
    name: str | None = Field(description="Its name; none where it has none")
    role: str | None = Field(description="Its role; none where it has none")
    cost: float = Field(description="Its calls' cost, in US dollars")
    against: Against = Field(description="Against the ended parts of its role")


class WorkProblems(BaseModel):
    """What is out of the ordinary in the thing."""

    none: bool = Field(
        description=(
            "Whether nothing is: no trouble above its peers' median, or above"
            " none where it has no peers, and no part far above"
        )
    )
    over: str | None = Field(
        description=(
            "What the peers its troubles are set against are, in words; none"
            " where it has none"
        )
    )
    troubles: list[Trouble]
    outliers: list[Outlier] = Field(
        description=(
            "Its parts far above their role's usual cost, by the outlier rule"
            " the dashboard draws, the furthest first, five at most"
        )
    )
    more: int = Field(description="How many more parts are far above")
    address: str = Field(
        description=(
            "The view of its events by kind, its time range fixed: the link to"
            " give a person"
        )
    )


class WorkDigest(BaseModel):
    """The digest of a thing of the projects Pilot manages."""

    thing: str = Field(description=_TOKEN)
    kind: str = Field(description="The dimension it is a value of")
    kind_name: str = Field(description="What it is, in words")
    name: str | None = Field(description="Its name; none where it has none")
    project: Named | None = Field(
        description="The project it is of; none where it is of none"
    )
    as_of: str | None = Field(description=_AS_OF)
    now: WorkNow | None
    figures: WorkFigures | None
    timeline: WorkTimeline | None
    problems: WorkProblems | None
    cut: list[str] = Field(description=_CUT)


class ViewSpan(BaseModel):
    """A span of the time a view reads."""

    start: str | None = Field(
        description="Its start, with its offset; none where it is open"
    )
    end: str | None = Field(
        description="Its end, exclusive, with its offset; none where it is open"
    )


class ViewBy(BaseModel):
    """A dimension, by its key, its label and its group."""

    key: str = Field(description="What a view's state names it by")
    label: str = Field(description="Its label")
    group: Literal["part", "attribute", "time", "order"] = Field(description=_GROUP)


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

    token: str = Field(description=_TOKEN)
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
    open: str | None = Field(description=_OPEN)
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
    as_of: str | None = Field(description=_AS_OF)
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
    cut: list[str] = Field(description=_CUT)


class DataDimension(BaseModel):
    """What a view is By, filtered on and colored by."""

    key: str = Field(description="What a view's state names it by")
    label: str = Field(description="Its label")
    group: Literal["part", "attribute", "time", "order"] = Field(description=_GROUP)
    definition: str = Field(description=_DEFINITION)
    focus: bool = Field(
        description=(
            "Whether a value of it is a thing, `<dimension>:<key>`, that a view"
            " opens on as `f=` and `read_work` takes"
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
    definition: str = Field(description=_DEFINITION)


class DataFigure(BaseModel):
    """A number of one row: a measure is `<figure>.<aggregate>[.<grain>]`."""

    key: str = Field(description="What a measure names it by")
    label: str = Field(description="Its label")
    definition: str = Field(description=_DEFINITION)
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
    as_of: str | None = Field(description=_AS_OF)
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
    cut: list[str] = Field(description=_CUT)
