"""The tool that says what a piece of work cost, why it was slow and what went wrong. How
work stands now is said by the tool on a work item, which this one points to."""

from typing import Annotated, Literal

from mcp.server.fastmcp import FastMCP
from mcp.types import CallToolResult
from pydantic import BaseModel, Field

from pilot_tools.calls import Apps, ToolCall
from pilot_tools.tools.analytics.shared import (
    AS_OF,
    CUT,
    DEFINITION,
    TOKEN,
    Baseline,
    Named,
    as_counted,
    ask_dashboard,
)
from pilot_tools.unpackaged import Query

DigestSection = Literal["now", "figures", "timeline", "problems"]

GAP_MIN_DEFAULT = 30
"""The shortest gap named, in minutes, where a call gives none: the dashboard's own."""


class RunningRun(BaseModel):
    """A run of the thing that still goes: a work item's session or a job."""

    token: str = Field(description=TOKEN)
    name: str | None = Field(description="Its name; none where it has none")
    open: str | None = Field(
        description=(
            "The path of its page in Pilot's app, which `get_work_item` takes as"
            " its `link`; none where it has none"
        )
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
    definition: str = Field(description=DEFINITION)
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
            "As its token, `<dimension>:<key>`, which `analyze_work` takes; none"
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
    definition: str = Field(description=DEFINITION)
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

    token: str = Field(description=TOKEN)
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

    thing: str = Field(description=TOKEN)
    kind: str = Field(description="The dimension it is a value of")
    kind_name: str = Field(description="What it is, in words")
    name: str | None = Field(description="Its name; none where it has none")
    project: Named | None = Field(
        description="The project it is of; none where it is of none"
    )
    as_of: str | None = Field(description=AS_OF)
    now: WorkNow | None
    figures: WorkFigures | None
    timeline: WorkTimeline | None
    problems: WorkProblems | None
    cut: list[str] = Field(description=CUT)


def register_work_digest(server: FastMCP, apps: Apps) -> None:
    @server.tool()
    async def analyze_work(
        ctx: ToolCall,
        thing: Annotated[
            str,
            Field(
                min_length=1,
                description=(
                    "The thing as its token, `<dimension>:<key>`, as `find_work`"
                    " hands it back and a view's focus writes it (e.g."
                    " `psession:<id>`)"
                ),
            ),
        ],
        sections: Annotated[
            tuple[DigestSection, ...],
            Field(
                description=(
                    "The sections to answer, of `now`, `figures`, `timeline` and"
                    " `problems`. Omit for all four."
                )
            ),
        ] = (),
        gap_min: Annotated[
            int,
            Field(
                ge=1,
                description=(
                    "The shortest gap between two of its calls the timeline"
                    f" names, in minutes. Default: {GAP_MIN_DEFAULT}."
                ),
            ),
        ] = GAP_MIN_DEFAULT,
    ) -> Annotated[CallToolResult, WorkDigest]:
        """Read how a thing of the projects Pilot manages goes, by its token,
        as `find_work` hands it back: a project, a session of Pilot's, a work
        item's run or a part of its work, of any project. It answers how the
        work goes, why it is slow and whether there are problems, in four
        sections, all of them unless `sections` names some. `now`: where it
        stands, running, held by Pilot, waiting on a person's answer or
        ended, since when, each run that still goes with its page in Pilot's
        app, its last call, and when and how it ended. A run's steps, the time
        it still takes and its open asks are `get_work_item`'s to say, which
        takes as its `link` the `open` that a run has here or that `find_work`
        hands back. `figures`: its cost, its calls, the time from its first
        call to its last, held, waited on a person and
        active, its parts and their cost, each against the peers of its
        project and of every project, with their median, quartiles and count
        and what they are in words, a running thing's partial. `timeline`:
        its parts one level down in the order they began, and each gap
        between its calls of `gap_min` minutes or more with its cause.
        `problems`: each kind of trouble against its peers' median, and its
        parts far above their role's usual cost; `none` where nothing is out
        of the ordinary. Returns `{thing, kind, kind_name, name, project,
        as_of, now, figures, timeline, problems, cut}`, a section not asked
        for none, each section ending on its `address`, the view of it in
        the dashboard, the link to give a person. Times have their offset and
        a duration is seconds; the answer stays within 16 KB and `cut` says
        what it left out. A thing of a kind no view opens on, or a key no
        thing of its kind has, is refused with the nearest names and an
        example of a thing."""
        asked: Query = {"thing": thing, "sections": sections, "gap_min": gap_min}
        digest = await ask_dashboard(
            apps, ctx, "GET", "digest", WorkDigest, query=asked
        )
        # The dashboard tells of the open asks too, which this tool has none of, and may
        # have cut some.
        cut = [each for each in digest.cut if not each.startswith("now.asks:")]
        return as_counted(digest.model_copy(update={"cut": cut}))
