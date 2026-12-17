"""The digest of a thing, for a data tool (F150.19): `read_work`'s route of
its own over the engine the screen reads, which no control of the screen
calls, for a thing of any part, `<dimension>:<key>` as a view's focus names
it, under the rules every data tool's answer holds to.

- The thing is read as the entry `f=<thing>` is: a part with no things, or a
  key no thing of its part has, is refused as a focus is, every fault named
  with the nearest names, and the entry's view is `now`'s address, the thing
  drilled into By its parts.
- **`now`**: running, held or waiting on a person, or ended, and since when:
  the kind of its open Hold, the asks handed to a person and still open,
  each document's; each run of it still going, a Pilot session of Pilot's
  with its own steps, how many are done, those in progress and since when,
  and the time it still takes as the app's badge words it (`WorkEstimate`),
  no more; its last Call; and for a thing that ended, when and how.
- A thing's Sessions are its own where it is one, a project's those it
  works, and any other thing's those its Calls ran in; its asks are those
  of the items its Sessions put, a project's those of its items.
- **`figures`**: cost, Calls, the time from its first Call to its last, the
  time held and waited on a person in it and the active time that leaves;
  its parts one level down, each kind's count and cost per part, the
  labeller's own measures, the rework share, the misses' cost and its peak
  context. Each figure the engine reads is a measure of a view By the
  thing's part opened on it, over all time, read twice: among every
  project's things and among those of its project. Its baseline is the
  peers' rule (`things`), its multiple of their median and its rank among
  them and it; its times, from its first Call to its last, held, waited on
  a person and active, are set against the peers' own, each peer's read as
  the thing's is. A running thing's figures are partial.
- **`timeline`**: its parts one level down in the order they began, each
  from its first Call to its last, with the active time in it, its cost,
  and its round and how it ended where its part says; and every gap of
  `gap_min` minutes or more between two of its Calls, with its cause: the
  hold, the ask, the wait of Pilot's or the CI build whose spells, added up
  within it, cover the most of it, else unknown, and the part that ended
  it. Its address is its parts in lanes.
- **`problems`**: each kind of trouble the thing's part has measures for,
  its count, and its cost where it has one, against the median of the
  peers among every project's, the events and the misses split by their
  kind or cause; the flaky test runs, counted alike; and its parts far
  above their role's usual cost by the outlier rule the screen draws
  (`outliers`), judged among the ended parts of their role, the furthest
  first. `none` where no trouble is above its peers' median, or above none
  where it has no peers, and no part is far above. Its address is its
  events by kind.
- Each section ends on its `address`, its time fixed (`address.fixed`).
  Times are in the catalogue's zone with their offset, a duration a number
  of seconds, a figure rounded to four significant digits. An answer is
  16 KB at most (`cap`), aimed at some 6 KB: past its budget it cuts the
  timeline's parts and gaps, the parts far above, the asks, the runs and
  the figures, each from its last, and names each cut.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from typing import Any, Literal, cast, get_args
from zoneinfo import ZoneInfo

from sqlalchemy import (
    ARRAY,
    ColumnElement,
    and_,
    any_,
    exists,
    func,
    literal,
    select,
    union,
)
from sqlalchemy.orm import Session

from app.dashboard.address import AddressService, View, fixed
from app.dashboard.bounds import Bounds
from app.dashboard.cap import Cut, within
from app.dashboard.catalogue import Catalogue, Dimension, Row
from app.dashboard.counts import COST
from app.dashboard.facts import WORK_UNIT
from app.dashboard.outliers import outliers
from app.dashboard.reading_measures import TOP
from app.dashboard.refusal import Fault, refused_thing
from app.dashboard.rows import Rows, RowsService
from app.dashboard.search import ThingCalls, thing_calls
from app.dashboard.state import PREFIX, Simple, State, Value, write, write_value
from app.dashboard.statements_rows import LENGTH
from app.dashboard.things import Baseline, Peers, part_of, peers, standings
from app.dashboard.words import (
    UNITS,
    Named,
    definition,
    figure,
    named,
    token,
)
from app.exceptions import StateRefusedException
from app.models import (
    Block,
    CIBuild,
    CIWait,
    Hold,
    Item,
    ProgressStep,
    TestFailure,
    TestRun,
    ToolCall,
    Wait,
    Work,
)
from app.models import Session as AgentSession
from app.models.reference import ProgressState, SessionState
from app.services.step_estimate import StepEstimates
from app.services.walk_service import latest_walk_end
from app.services.working_on_reading import unanswered

Section = Literal["now", "figures", "timeline", "problems"]
SECTIONS: tuple[Section, ...] = get_args(Section)
"""The sections a digest holds, each by default."""

GAP_MIN = 30
"""The shortest gap between two Calls the timeline names, in minutes, where
none is asked for."""

GAP_MIN_MOST = timedelta.max // timedelta(minutes=1)
"""The longest shortest gap that may be asked for, in minutes: the most a
duration holds."""

OUTLYING = 5
"""How many of the parts far above their role's usual cost the problems
name, the furthest first."""

Cause = Literal["hold", "ask", "wait", "ci_build", "unknown"]

SESSION = "psession"
"""The part of Pilot's Sessions, of which a run is one."""

ON_THE_MOVE = (SessionState.STARTING, SessionState.RUNNING)
"""The states of a Session whose turn goes on, which no ask waits on."""

FIGURES = ("cost.sum", "calls.count", "miss_cost.sum", "r:rework_share", "ctx.max")
"""The measures every thing's figures read, in the order the answer gives
them, its parts' after the Calls'."""

TIMES = (
    ("elapsed", "Elapsed", "From its first Call to its last."),
    (
        "held",
        "Held",
        "The time between its first Call and its last that Pilot held one of "
        "its Sessions.",
    ),
    (
        "waited_on_person",
        "Waited on a person",
        "The time between its first Call and its last that an ask of it was a "
        "person's to answer.",
    ),
    (
        "active",
        "Active",
        "The time from its first Call to its last, less what was held or "
        "waited on a person.",
    ),
)
"""The times of a thing's figures: each key, name and definition."""

Interval = tuple[datetime, datetime]

CAUSES: tuple[Cause, ...] = ("hold", "ask", "wait", "ci_build")
"""A gap's causes, the first of two that cover as much of it named."""

EVENT_KIND = "event_kind"
"""The dimension the events are split by."""

_Split = tuple[str, tuple[str, ...]]
"""A trouble's split: the dimension, and its count's measure and its
cost's, where it has one."""

TROUBLES: tuple[tuple[str, str, str | None, _Split | None], ...] = (
    ("error_events", "error_events.sum", None, (EVENT_KIND, ("error_events.sum",))),
    ("failed_turns", "failed_turns.sum", None, None),
    (
        "misses",
        "misses.sum",
        "miss_cost.sum",
        ("miss_cause", ("misses.sum", "miss_cost.sum")),
    ),
    ("past_ttl", "past_ttl.sum", None, None),
    ("compactions", "compactions.sum", None, None),
    ("rewinds", "rewinds.sum", None, None),
)
"""The troubles every thing's part with their facts has: each key, its
count's measure, its cost's where it has one, and its split where it has
one."""

_Trouble = tuple[str, str, str, str, str | None, _Split | None]


@dataclass(frozen=True)
class Eta:
    """The time a run still takes as the app's badge words it, and the
    running step's kind."""

    line: str
    kind: str | None


@dataclass(frozen=True)
class Steps:
    """The steps a run published: how many are done of how many, the labels
    of those in progress in its list's order, and when the first of them
    began."""

    done: int
    of: int
    in_progress: tuple[str, ...]
    since: datetime | None


@dataclass(frozen=True)
class RunNow:
    """A run of the thing still going: its token and name, its steps, its
    time left and its page in the app."""

    token: str
    name: str | None
    steps: Steps | None
    eta: Eta | None
    open: str | None


@dataclass(frozen=True)
class Asked:
    """A document whose asks are a person's to answer: its title, how many
    are open and when the first of them came to the person."""

    document: str | None
    asks: int
    since: datetime


@dataclass(frozen=True)
class Now:
    """Where a thing stands: `state`, and `since` when; `held` its open
    Hold's kind; `asks` those handed to a person and still open; `runs` its
    runs still going; its last Call; and for one that ended, when and how."""

    state: Literal["running", "held", "waiting", "ended"]
    since: datetime | None
    held: str | None
    asks: tuple[Asked, ...]
    runs: tuple[RunNow, ...]
    last_call: datetime | None
    ended_at: datetime | None
    outcome: str | None
    address: str


@dataclass(frozen=True)
class Against:
    """A figure against one set of peers: their baseline, its multiple of
    their median, and its rank among them and it, the largest first, none
    where it has no value."""

    baseline: Baseline
    times: float | None
    rank: int | None
    of: int


@dataclass(frozen=True)
class FigureWords:
    """A figure of the thing: its key, a measure's as the normal form writes
    it, its name, the unit it is in and its definition; its value, and it
    against its project's peers and every project's, where they are read."""

    key: str
    name: str
    unit: str
    definition: str
    value: float | None
    project: Against | None = None
    every: Against | None = None


@dataclass(frozen=True)
class Figures:
    """A thing's figures, `partial` while it runs, and the address of the
    thing among every project's peers."""

    partial: bool
    figures: tuple[FigureWords, ...]
    address: str


@dataclass(frozen=True)
class Spell:
    """A stretch in which a thing's work stood still for one cause: Pilot
    held one of its Sessions, `detail` the hold's kind; an ask of it was a
    person's to answer, its document's title; it waited on something
    outside, its wait's title; or a Call of it waited on a CI build, its job
    and number."""

    start: datetime
    end: datetime
    cause: Cause
    detail: str | None


@dataclass(frozen=True)
class Part:
    """A part of the thing one level down: its token, none for its Calls in
    no part, its name, its first and last Call, the active time between
    them, its cost, and its round and how it ended where its part says."""

    token: str | None
    name: str | None
    start: datetime
    end: datetime
    active: float
    cost: float | None
    round: int | None = None
    outcome: str | None = None


@dataclass(frozen=True)
class Gap:
    """A stretch between two of the thing's Calls with none in it: its
    length in seconds, its cause and what it is, and the name of the part
    whose Call ended it."""

    start: datetime
    end: datetime
    seconds: float
    cause: Cause
    detail: str | None
    before: str | None


@dataclass(frozen=True)
class Timeline:
    """The thing's parts in the order they began, its gaps of `gap_min`
    minutes or more, and the address of its parts in lanes."""

    parts: tuple[Part, ...]
    gap_min: int
    gaps: tuple[Gap, ...]
    address: str


@dataclass(frozen=True)
class Split:
    """A trouble's share of one kind or cause: its label, its count and its
    cost where the trouble has one."""

    label: str
    count: float
    amount: float | None = None


@dataclass(frozen=True)
class Trouble:
    """A kind of trouble: its key, its name and its definition; the thing's
    count and the peers' median count; its cost and the peers' median cost
    where it has one; and its split by kind or cause where it has one."""

    key: str
    name: str
    definition: str
    count: float
    median: float | None
    amount: float | None = None
    amount_median: float | None = None
    by: tuple[Split, ...] = ()


@dataclass(frozen=True)
class Outlier:
    """A part far above its role's usual cost: its token, name and role,
    its cost, and it against the ended parts of its role."""

    token: str
    name: str | None
    role: str | None
    cost: float
    against: Against


@dataclass(frozen=True)
class Problems:
    """What is out of the ordinary in the thing: `none` where nothing is;
    `over` what the peers its troubles are set against are, none where it
    has none; its troubles; its parts far above their role's usual cost,
    the first `OUTLYING`, and how many more there are; and the address of
    its events by kind."""

    none: bool
    over: str | None
    troubles: tuple[Trouble, ...]
    outliers: tuple[Outlier, ...]
    more: int
    address: str


@dataclass(frozen=True)
class Digest:
    """The digest of a thing: its token, its part's key and noun, its name
    and its project, and the sections asked for, none for one not asked."""

    thing: str
    kind: str
    kind_name: str
    name: str | None
    project: Named | None
    as_of: datetime | None
    now: Now | None
    figures: Figures | None
    timeline: Timeline | None = None
    problems: Problems | None = None
    cut: tuple[str, ...] = ()


@dataclass(frozen=True)
class _Read:
    """What one rows read gives the figures: each measure's value on the
    thing's row and its baseline, and the peers' values, by measure."""

    values: tuple[float | None, ...]
    baselines: tuple[Baseline | None, ...]
    peers: tuple[tuple[float, ...], ...]
    keys: tuple[Value, ...]


class DigestService:
    """The digest of a thing of any part."""

    def __init__(
        self,
        db: Session,
        address_service: AddressService,
        rows_service: RowsService,
        step_estimates: StepEstimates,
        bounds: Bounds,
    ) -> None:
        self.db = db
        self.address_service = address_service
        self.rows_service = rows_service
        self.step_estimates = step_estimates
        self.bounds = bounds

    def read(
        self,
        thing: str,
        sections: Collection[Section] = SECTIONS,
        now: datetime | None = None,
        gap_min: int = GAP_MIN,
    ) -> Digest:
        """The digest of `thing`, `<dimension>:<key>`, at `now`: the
        `sections` asked for, all of them where none is, its timeline naming
        the gaps of `gap_min` minutes or more.

        Raises:
            StateRefusedException: the thing is no thing: its part has no
                things, or no thing of it has its key
            QueryRefusedException: a statement passed the engine's bounds
        """
        now = now or datetime.now(UTC)
        asked = set(sections or SECTIONS)
        if "&" in thing:
            raise refused_thing(
                [
                    Fault(
                        part=f"f={thing}",
                        kind="thing",
                        wrong="a thing is one token and no other part of a view's state",
                    )
                ]
            )
        try:
            entry = self.address_service.view(f"f={thing}", now=now)
        except StateRefusedException as error:
            raise refused_thing(error.faults) from error
        catalogue = entry.catalogue
        focus = entry.address.state.focus
        assert focus is not None
        part = catalogue.dimension(focus.dimension)
        held = part.thing
        assert held is not None
        zone = ZoneInfo(catalogue.zone)
        own = self.db.execute(
            select(
                held.name,
                held.ended,
                _or_none(held.project),
                _or_none(held.ended_at),
                _or_none(held.outcome),
            ).where(held.key == focus.key)
        ).one()
        with self.bounds.read(self.db) as db:
            calls = thing_calls(db, catalogue, part, [focus.key]).get(focus.key)
        project: uuid.UUID | None = (
            own[2] if own[2] is not None else (None if calls is None else calls.project)
        )
        span = _span(calls)
        walked = latest_walk_end(self.db)
        sessions = self.sessions(catalogue, part, focus.key)
        parts = (
            self.parts(catalogue, part, focus.key)
            if asked & {"timeline", "problems"}
            else []
        )
        return Digest(
            thing=token(part, focus.key),
            kind=part.key,
            kind_name=part.one or part.label,
            name=own[0],
            project=None if project is None else self.project(catalogue, project),
            as_of=None if walked is None else walked.astimezone(zone),
            now=self.now(
                entry,
                part,
                focus.key,
                sessions,
                ended=bool(own[1]),
                ended_at=own[3],
                outcome=own[4],
                last_call=None if calls is None else calls.last,
                at=now,
            )
            if "now" in asked
            else None,
            figures=self.figures(
                entry,
                part,
                focus.key,
                sessions,
                project=project,
                partial=not own[1],
                span=span,
                at=now,
            )
            if "figures" in asked
            else None,
            timeline=self.timeline(
                entry, part, focus.key, sessions, parts, span, gap_min, now
            )
            if "timeline" in asked
            else None,
            problems=self.problems(entry, part, focus.key, parts, now)
            if "problems" in asked
            else None,
        )

    # ------------------------------------------------------------ the thing

    def sessions(
        self, catalogue: Catalogue, part: Dimension, key: Value
    ) -> tuple[uuid.UUID, ...]:
        """The Sessions of the thing: its own where it is one, those a
        project works, else those its Calls ran in."""
        return self.sessions_of(catalogue, part, [key]).get(key, ())

    def sessions_of(
        self, catalogue: Catalogue, part: Dimension, keys: Sequence[Value]
    ) -> dict[Value, tuple[uuid.UUID, ...]]:
        """The Sessions of each thing of `part` among `keys`, by its key, as
        `sessions` reads one thing's."""
        if part.key == SESSION:
            return {key: (cast(uuid.UUID, key),) for key in keys}
        found: dict[Value, list[uuid.UUID]] = {key: [] for key in keys}
        if part.key == TOP:
            listed = select(AgentSession.project_id, AgentSession.id).where(
                AgentSession.project_id == any_(_array(keys, AgentSession.project_id))
            )
            for project, run in self.db.execute(listed):
                found[project].append(run)
            return {key: tuple(sessions) for key, sessions in found.items()}
        row = catalogue.row(catalogue.fact(catalogue.figure(COST).fact))
        path = part.path(row)
        session = row["session_id"]
        conditions = _of(part, row, keys)
        with self.bounds.read(self.db) as db:
            ran: Sequence[Any] = db.execute(
                select(path, session)
                .select_from(row.source())
                .where(*conditions, session.is_not(None))
                .distinct()
                .execution_options(max_statement_length=LENGTH)
            ).all()
        for key, one in ran:
            found[key].append(one)
        return {key: tuple(sessions) for key, sessions in found.items()}

    def project(self, catalogue: Catalogue, project: uuid.UUID) -> Named:
        projects = catalogue.dimension(TOP)
        thing = projects.thing
        assert thing is not None
        name = self.db.execute(select(thing.name).where(thing.key == project))
        return Named(token(projects, project), name.scalar_one())

    # ------------------------------------------------------------ now

    def now(
        self,
        entry: View,
        part: Dimension,
        key: Value,
        sessions: Sequence[uuid.UUID],
        *,
        ended: bool,
        ended_at: datetime | None,
        outcome: str | None,
        last_call: datetime | None,
        at: datetime,
    ) -> Now:
        """Where the thing stands at `at`."""
        catalogue = entry.catalogue
        zone = ZoneInfo(catalogue.zone)
        runs = () if ended else self.runs(catalogue, sessions, at)
        hold = (
            None
            if ended
            else self.db.execute(
                select(Hold.kind_code, Hold.started_at)
                .where(Hold.session_id.in_(sessions), Hold.ended_at.is_(None))
                .order_by(Hold.started_at)
                .limit(1)
            ).first()
        )
        asks = () if ended else self.asks(part, key, sessions)
        state: Literal["running", "held", "waiting", "ended"]
        since: datetime | None
        if ended:
            state, since = "ended", ended_at
        elif hold is not None:
            state, since = "held", hold[1]
        elif asks and not self.on_the_move(sessions):
            state, since = "waiting", min(one.since for one in asks)
        else:
            state = "running"
            since = min(
                (run.steps.since for run in runs if run.steps and run.steps.since),
                default=None,
            )
        return Now(
            state=state,
            since=_in(since, zone),
            held=None if hold is None else hold[0].value,
            asks=tuple(replace(one, since=one.since.astimezone(zone)) for one in asks),
            runs=tuple(
                replace(
                    run,
                    steps=None
                    if run.steps is None
                    else replace(run.steps, since=_in(run.steps.since, zone)),
                )
                for run in runs
            ),
            last_call=_in(last_call, zone),
            ended_at=_in(ended_at, zone) if ended else None,
            outcome=outcome if ended else None,
            address=_address(entry, at),
        )

    def runs(
        self, catalogue: Catalogue, sessions: Sequence[uuid.UUID], at: datetime
    ) -> tuple[RunNow, ...]:
        """The runs among `sessions` still going, the earliest begun first:
        each a Work's Session, with its steps and its time left."""
        part = catalogue.dimension(SESSION)
        thing = part.thing
        assert thing is not None
        found = self.db.execute(
            select(thing.key, thing.name, _or_none(thing.page))
            .join(Work, Work.id == thing.key)
            .where(thing.key.in_(sessions), ~thing.ended)
            .order_by(thing.at, thing.key)
        ).all()
        ids = [row[0] for row in found]
        steps = self.steps(ids)
        estimates = self.step_estimates.of(self.db, ids, at)
        return tuple(
            RunNow(
                token=token(part, row[0]),
                name=row[1],
                steps=steps.get(row[0]),
                eta=None
                if row[0] not in estimates
                else Eta(estimates[row[0]].line, estimates[row[0]].kind),
                open=row[2],
            )
            for row in found
        )

    def steps(self, work_ids: Sequence[uuid.UUID]) -> dict[uuid.UUID, Steps]:
        """The steps each run published, a run with none left out."""
        if not work_ids:
            return {}
        listed: dict[uuid.UUID, list[ProgressStep]] = {}
        for step in self.db.scalars(
            select(ProgressStep)
            .where(ProgressStep.work_id.in_(work_ids))
            .order_by(ProgressStep.work_id, ProgressStep.position)
        ):
            listed.setdefault(step.work_id, []).append(step)
        return {
            work_id: Steps(
                done=sum(step.state_code == ProgressState.DONE for step in each),
                of=len(each),
                in_progress=tuple(
                    step.label
                    for step in each
                    if step.state_code == ProgressState.ACTIVE
                ),
                since=min(
                    (
                        step.started_at
                        for step in each
                        if step.state_code == ProgressState.ACTIVE
                        and step.started_at is not None
                    ),
                    default=None,
                ),
            )
            for work_id, each in listed.items()
        }

    def asks(
        self, part: Dimension, key: Value, sessions: Sequence[uuid.UUID]
    ) -> tuple[Asked, ...]:
        """The asks a person was handed and has not answered, by document:
        of the items the thing's Sessions put, a project's of its items."""
        of = (
            Item.project_id == key
            if part.key == TOP
            else Item.created_by_session_id.in_(sessions)
        )
        found = self.db.execute(
            select(Item.title, func.count(Block.id), func.min(Block.handed_at))
            .select_from(Block)
            .join(Item, Item.id == Block.document_id)
            .where(
                of, Item.done_at.is_(None), Block.handed_at.is_not(None), unanswered()
            )
            .group_by(Item.id, Item.title)
            .order_by(func.min(Block.handed_at), Item.id)
        ).all()
        return tuple(Asked(row[0], row[1], cast(datetime, row[2])) for row in found)

    def on_the_move(self, sessions: Sequence[uuid.UUID]) -> bool:
        """Whether a turn of one of `sessions` goes on."""
        return (
            self.db.scalar(
                select(AgentSession.id)
                .where(
                    AgentSession.id.in_(sessions),
                    AgentSession.state_code.in_(ON_THE_MOVE),
                )
                .limit(1)
            )
            is not None
        )

    # ------------------------------------------------------------ figures

    def figures(
        self,
        entry: View,
        part: Dimension,
        key: Value,
        sessions: Sequence[uuid.UUID],
        *,
        project: uuid.UUID | None,
        partial: bool,
        span: Interval | None,
        at: datetime,
    ) -> Figures:
        """The thing's figures, each against its project's peers and every
        project's, its Calls' span and what of it was held and waited on a
        person."""
        catalogue = entry.catalogue
        written = f"f={token(part, key)}"
        always, own = _measures(catalogue, part)
        measures = "&".join(f"m={one}" for one in [*always, *own])
        base = f"t=all&by={part.key}&{measures}"
        every_view = self.address_service.view(f"{base}&{written}", now=at)
        every = self.rows_service.answer(every_view, at, every=True)
        own_project = (
            None
            if project is None or part.key == TOP
            else self.rows_service.answer(
                self.address_service.view(
                    f"{base}&c={TOP}:{project}&{written}", now=at
                ),
                at,
                every=True,
            )
        )
        among = self.peers(catalogue, every, part, key)
        every_read = _read(every, among)
        project_read = None if own_project is None else _read(own_project, among)
        state = every_view.address.state
        found: list[FigureWords] = []
        for index, measure in enumerate(state.measures):
            value = every_read.values[index]
            if value is None and index >= len(always):
                continue
            found.append(
                FigureWords(
                    key=every.measures[index].key,
                    name=named(catalogue, measure),
                    unit=UNITS[every.measures[index].format],
                    definition=definition(catalogue, measure),
                    value=_figure(value),
                    project=None
                    if project_read is None
                    else _against(
                        value,
                        project_read.baselines[index],
                        project_read.peers[index],
                    ),
                    every=_against(
                        value, every_read.baselines[index], every_read.peers[index]
                    ),
                )
            )
        found[2:2] = self.times(
            catalogue, part, key, sessions, span, among, every_read, project_read, at
        )
        return Figures(
            partial=partial, figures=tuple(found), address=_address(every_view, at)
        )

    def peers(
        self, catalogue: Catalogue, found: Rows, part: Dimension, key: Value
    ) -> Peers:
        """The peers among the rows `found` of `part`, the thing's role's."""
        state = found.address.state
        keys = {row.key for row in found.rows} | {key}
        return peers(
            part_of(catalogue, part), state.focus, standings(self.db, part, keys)
        )

    def times(
        self,
        catalogue: Catalogue,
        part: Dimension,
        thing: Value,
        sessions: Sequence[uuid.UUID],
        span: Interval | None,
        among: Peers,
        every: _Read,
        project: _Read | None,
        at: datetime,
    ) -> list[FigureWords]:
        """The time from the thing's first Call to its last, and of it the
        time held, the time waited on a person and the active time that
        leaves, each against its peers' own."""
        with self.bounds.read(self.db) as db:
            spans = {
                key: interval
                for key, one in thing_calls(db, catalogue, part, every.keys).items()
                if (interval := _span(one)) is not None
            }
        held_by = self.sessions_of(catalogue, part, list(spans))
        held_by[thing] = tuple(sessions)
        if span is not None:
            spans[thing] = span
        spells = self.spells(part, held_by, spans, at)
        figures: dict[str, dict[Value, float]] = {
            "elapsed": {},
            "held": {},
            "waited_on_person": {},
            "active": {},
        }
        for key, (start, end) in spans.items():
            each = spells.get(key, [])
            elapsed = (end - start).total_seconds()
            figures["elapsed"][key] = elapsed
            figures["held"][key] = _length(
                _merged((one.start, one.end) for one in each if one.cause == "hold")
            )
            figures["waited_on_person"][key] = _length(
                _merged((one.start, one.end) for one in each if one.cause == "ask")
            )
            figures["active"][key] = elapsed - _length(
                _merged((one.start, one.end) for one in each)
            )

        def against(
            read: _Read | None, values: Mapping[Value, float]
        ) -> Against | None:
            if read is None:
                return None
            peers = [values[key] for key in read.keys if key in values]
            return _against(values.get(thing), among.baseline(peers), peers)

        return [
            FigureWords(
                key=key,
                name=name,
                unit=UNITS["seconds"],
                definition=line,
                value=_figure(figures[key].get(thing)),
                project=against(project, figures[key]),
                every=against(every, figures[key]),
            )
            for key, name, line in TIMES
        ]

    def spells(
        self,
        part: Dimension,
        sessions: Mapping[Value, Sequence[uuid.UUID]],
        spans: Mapping[Value, Interval],
        at: datetime,
    ) -> dict[Value, list[Spell]]:
        """The stretches each thing among `spans` was held, or an ask of it
        was a person's to answer, within its span, by its key: a Hold of
        one of its `sessions`, and an ask of the items they put, a
        project's of its items, from its handing to its answer or its
        close."""
        if not spans:
            return {}
        first = min(one[0] for one in spans.values())
        last = max(one[1] for one in spans.values())
        owners: dict[Any, list[Value]] = {}
        for key, each in sessions.items():
            if key in spans:
                for one in each:
                    owners.setdefault(one, []).append(key)
        found: dict[Value, list[Spell]] = {}

        def add(
            keys: Sequence[Value], start: datetime, end: datetime, spell: Spell
        ) -> None:
            for key in keys:
                clipped = _clipped([(start, end)], spans[key])
                found.setdefault(key, []).extend(
                    replace(spell, start=one[0], end=one[1]) for one in clipped
                )

        until = func.coalesce(Hold.ended_at, at)
        for session, kind, start, end in self.db.execute(
            select(Hold.session_id, Hold.kind_code, Hold.started_at, until).where(
                Hold.session_id == any_(_array(list(owners), Hold.session_id)),
                Hold.started_at < last,
                until > first,
            )
        ):
            add(owners[session], start, end, Spell(start, end, "hold", kind.value))
        answered = func.coalesce(Block.answered_at, Block.done_at, at)
        owner = Item.project_id if part.key == TOP else Item.created_by_session_id
        among = list(spans) if part.key == TOP else list(owners)
        asked: Sequence[Any] = self.db.execute(
            select(owner, Item.title, Block.handed_at, answered)
            .select_from(Block)
            .join(Item, Item.id == Block.document_id)
            .where(
                owner == any_(_array(among, owner)),
                Block.handed_at < last,
                answered > first,
            )
        ).all()
        for asker, title, handed, until_then in asked:
            add(
                [asker] if part.key == TOP else owners[asker],
                handed,
                until_then,
                Spell(handed, until_then, "ask", title),
            )
        return found

    # ------------------------------------------------------------ timeline

    def parts(
        self, catalogue: Catalogue, part: Dimension, key: Value
    ) -> list[_PartCalls]:
        """The thing's Calls by its parts one level down, in the order they
        began, with the round and the outcome of each part that has them."""
        if part.next is None:
            return []
        below = catalogue.dimension(part.next)
        cost = catalogue.figure(COST)
        row = catalogue.row(catalogue.fact(cost.fact))
        conditions = _of(part, row, [key])
        value = below.path(row)
        name = below.name(row) if below.name is not None else literal(None)
        amount = cost.path(row)
        moment = row["at"]
        with self.bounds.read(self.db) as db:
            found = db.execute(
                select(
                    value,
                    func.min(name),
                    func.min(moment),
                    func.max(moment),
                    func.sum(amount),
                )
                .select_from(row.source())
                .where(*conditions)
                .group_by(value)
                .order_by(func.min(moment), value)
                .execution_options(max_statement_length=LENGTH)
            ).all()
        said: dict[Value, tuple[int | None, str | None]] = {}
        held = below.thing
        keys = [one[0] for one in found if one[0] is not None]
        if held is not None and keys:
            rounds: Sequence[Any] = self.db.execute(
                select(
                    held.key, held.ended, _or_none(held.round), _or_none(held.outcome)
                ).where(held.key == any_(_array(keys, held.key)))
            ).all()
            for one, ended, round_, outcome in rounds:
                said[one] = (round_, outcome if ended else None)
        return [
            _PartCalls(
                key=one[0],
                name=one[1] if one[0] is not None else below.null,
                first=one[2],
                last=one[3],
                cost=None if one[4] is None else float(one[4]),
                round=said.get(one[0], (None, None))[0],
                outcome=said.get(one[0], (None, None))[1],
            )
            for one in found
        ]

    def timeline(
        self,
        entry: View,
        part: Dimension,
        key: Value,
        sessions: Sequence[uuid.UUID],
        parts: Sequence[_PartCalls],
        span: Interval | None,
        gap_min: int,
        at: datetime,
    ) -> Timeline:
        """The thing's parts in the order they began, each with the active
        time in it, and its gaps of `gap_min` minutes or more with their
        causes."""
        catalogue = entry.catalogue
        zone = ZoneInfo(catalogue.zone)
        spells = (
            []
            if span is None
            else self.spells(part, {key: sessions}, {key: span}, at).get(key, [])
        )
        busy = _merged((one.start, one.end) for one in spells)
        below = None if part.next is None else catalogue.dimension(part.next)
        listed = tuple(
            Part(
                token=None
                if below is None or one.key is None
                else token(below, one.key),
                name=one.name,
                start=one.first.astimezone(zone),
                end=one.last.astimezone(zone),
                active=figure(
                    (one.last - one.first).total_seconds()
                    - _length(_clipped(busy, (one.first, one.last)))
                ),
                cost=_figure(one.cost),
                round=one.round,
                outcome=one.outcome,
            )
            for one in parts
        )
        names = {one.key: one.name for one in parts}
        gaps = self.gaps(catalogue, part, key, sessions, spells, names, gap_min, at)
        state = replace(entry.address.state, presentation="lanes")
        return Timeline(
            parts=listed,
            gap_min=gap_min,
            gaps=tuple(gaps),
            address=_address(entry, at, state),
        )

    def gaps(
        self,
        catalogue: Catalogue,
        part: Dimension,
        key: Value,
        sessions: Sequence[uuid.UUID],
        spells: Sequence[Spell],
        names: Mapping[Value, str | None],
        gap_min: int,
        at: datetime,
    ) -> list[Gap]:
        """The stretches of `gap_min` minutes or more between two of the
        thing's Calls, the earliest first, each with the cause whose spells
        cover the most of it (`_cause`) and the name of the part whose Call
        ended it, among `names` by its key."""
        cost = catalogue.figure(COST)
        row = catalogue.row(catalogue.fact(cost.fact))
        conditions = _of(part, row, [key])
        moment = row["at"]
        value = (
            catalogue.dimension(part.next).path(row)
            if part.next is not None
            else literal(None)
        )
        ordered = (
            select(
                moment.label("at"),
                value.label("part"),
                func.lag(moment).over(order_by=moment).label("before"),
            )
            .select_from(row.source())
            .where(*conditions)
            .subquery("ordered")
        )
        with self.bounds.read(self.db) as db:
            found: Sequence[Any] = db.execute(
                select(ordered.c.before, ordered.c.at, ordered.c.part)
                .where(ordered.c.at - ordered.c.before >= timedelta(minutes=gap_min))
                .order_by(ordered.c.at)
                .execution_options(max_statement_length=LENGTH)
            ).all()
        if not found:
            return []
        zone = ZoneInfo(catalogue.zone)
        first = min(one[0] for one in found)
        last = max(one[1] for one in found)
        causes = [
            *spells,
            *self.waits(part, key, sessions, first, last, at),
            *self.builds(catalogue, part, key, first, last, at),
        ]
        gaps: list[Gap] = []
        for start, end, before in found:
            cause = _cause(causes, (start, end))
            gaps.append(
                Gap(
                    start=start.astimezone(zone),
                    end=end.astimezone(zone),
                    seconds=figure((end - start).total_seconds()),
                    cause="unknown" if cause is None else cause.cause,
                    detail=None if cause is None else cause.detail,
                    before=names.get(before),
                )
            )
        return gaps

    def waits(
        self,
        part: Dimension,
        key: Value,
        sessions: Sequence[uuid.UUID],
        first: datetime,
        last: datetime,
        at: datetime,
    ) -> list[Spell]:
        """The waits of Pilot's on something outside it that the thing's
        Sessions put, a project's of its items, open between `first` and
        `last`: from the wait's adding to its close."""
        closed = func.coalesce(Item.done_at, at)
        of = (
            Item.project_id == key
            if part.key == TOP
            else Item.created_by_session_id
            == any_(_array(sessions, Item.created_by_session_id))
        )
        return [
            Spell(start, end, "wait", title)
            for title, start, end in self.db.execute(
                select(Item.title, Item.created_at, closed)
                .join(Wait, Wait.id == Item.id)
                .where(of, Item.created_at < last, closed > first)
            )
        ]

    def builds(
        self,
        catalogue: Catalogue,
        part: Dimension,
        key: Value,
        first: datetime,
        last: datetime,
        at: datetime,
    ) -> list[Spell]:
        """The CI builds a Call of the thing waited on between `first` and
        `last`: from the tool call's request to its return."""
        row = catalogue.row(catalogue.fact(catalogue.figure(COST).fact))
        conditions = _of(part, row, [key])
        calls = (
            select(row["transcript_id"].label("thread"), row["call_id"].label("call"))
            .select_from(row.source())
            .where(*conditions)
            .subquery("calls")
        )
        returned = func.coalesce(ToolCall.returned_at, at)
        with self.bounds.read(self.db) as db:
            return [
                Spell(start, end, "ci_build", f"{job} #{number}")
                for job, number, start, end in db.execute(
                    select(CIBuild.job, CIBuild.number, ToolCall.requested_at, returned)
                    .select_from(calls)
                    .join(
                        ToolCall,
                        and_(
                            ToolCall.transcript_id == calls.c.thread,
                            ToolCall.call_id == calls.c.call,
                        ),
                    )
                    .join(CIWait, CIWait.tool_call_id == ToolCall.id)
                    .join(CIBuild, CIBuild.id == CIWait.ci_build_id)
                    .where(ToolCall.requested_at < last, returned > first)
                    .execution_options(max_statement_length=LENGTH)
                )
            ]

    # ------------------------------------------------------------ problems

    def problems(
        self,
        entry: View,
        part: Dimension,
        key: Value,
        parts: Sequence[_PartCalls],
        at: datetime,
    ) -> Problems:
        """What is out of the ordinary in the thing: each trouble against
        the peers' median among every project's, and its parts far above
        their role's usual cost."""
        catalogue = entry.catalogue
        asked = _troubles(catalogue, part)
        measures = [one for trouble in asked for one in trouble[3:5] if one is not None]
        found = self.rows_service.answer(
            self.address_service.view(
                f"t=all&by={part.key}&"
                + "&".join(f"m={one}" for one in measures)
                + f"&f={token(part, key)}",
                now=at,
            ),
            at,
            every=True,
        )
        among = self.peers(catalogue, found, part, key)
        held = [row for row in found.rows if among.holds(row.key, row.focus)]
        own = next((row.values for row in found.rows if row.focus), None)

        def counted(measure: str) -> tuple[float, float | None]:
            """The thing's figure of `measure`, none counted as 0, and the
            peers' median, a peer with none counted as 0."""
            at_ = measures.index(measure)
            value = 0.0 if own is None else own[at_] or 0.0
            peers = [row.values[at_] or 0.0 for row in held]
            return figure(value), _median(among.baseline(peers))

        troubles: list[Trouble] = []
        for trouble_key, name, line, count, amount, split in asked:
            value, median = counted(count)
            costed = None if amount is None else counted(amount)
            troubles.append(
                Trouble(
                    key=trouble_key,
                    name=name,
                    definition=line,
                    count=value,
                    median=median,
                    amount=None if costed is None else costed[0],
                    amount_median=None if costed is None else costed[1],
                    by=self.split(entry, split, at) if split and value else (),
                )
            )
        flaky = self.flaky(catalogue, part, [key, *(row.key for row in held)])
        troubles.append(
            Trouble(
                key="flaky_test_runs",
                name="Flaky test runs",
                definition=(
                    "Its test runs in which a test failed and then passed on a "
                    "later attempt."
                ),
                count=flaky.get(key, 0),
                median=_median(
                    among.baseline([float(flaky.get(row.key, 0)) for row in held])
                ),
            )
        )
        far = self.outlying(catalogue, part, parts, at)
        return Problems(
            none=not far and not any(_above(one) for one in troubles),
            over=among.words(len(held)) if held else None,
            troubles=tuple(troubles),
            outliers=tuple(far[:OUTLYING]),
            more=max(0, len(far) - OUTLYING),
            address=_address(
                entry,
                at,
                replace(
                    entry.address.state,
                    by=EVENT_KIND,
                    measures=(Simple("events", "count"), Simple("error_events", "sum")),
                ),
            ),
        )

    def split(self, entry: View, split: _Split, at: datetime) -> tuple[Split, ...]:
        """A trouble of the thing split by `split`'s dimension, its rows
        with any of it, the most first."""
        dimension, measures = split
        state = replace(
            entry.address.state,
            by=dimension,
            measures=tuple(_simple(one) for one in measures),
            sort=None,
        )
        found = self.rows_service.answer(
            self.address_service.view(_address(entry, at, state), now=at),
            at,
            every=True,
        )
        by = found.by
        return tuple(
            Split(
                label=row.label
                if row.label is not None
                else (by.null if row.key is None else write_value(row.key)),
                count=figure(row.values[0]),
                amount=None if len(row.values) < 2 else _figure(row.values[1]),
            )
            for row in sorted(found.rows, key=lambda one: -(one.values[0] or 0))
            if row.values[0]
        )

    def flaky(
        self, catalogue: Catalogue, part: Dimension, keys: Sequence[Value]
    ) -> dict[Value, int]:
        """How many flaky test runs each thing among `keys` has, by its key:
        a run in which a test failed and then passed, run by a tool call of
        one of its Calls, by a CI build one of them waited on, or by one of
        its Work Units where its part has them."""
        row = catalogue.row(catalogue.fact(catalogue.figure(COST).fact))
        conditions = _of(part, row, keys)
        path = part.path(row)
        calls = (
            select(
                path.label("thing"),
                row["transcript_id"].label("thread"),
                row["call_id"].label("call"),
            )
            .select_from(row.source())
            .where(*conditions)
            .subquery("calls")
        )
        tool_call = and_(
            ToolCall.transcript_id == calls.c.thread, ToolCall.call_id == calls.c.call
        )
        runs = [
            select(calls.c.thing, TestRun.id)
            .select_from(calls)
            .join(ToolCall, tool_call)
            .join(
                TestRun,
                and_(
                    TestRun.transcript_id == ToolCall.transcript_id,
                    TestRun.tool_call_id == ToolCall.id,
                ),
            ),
            select(calls.c.thing, TestRun.id)
            .select_from(calls)
            .join(ToolCall, tool_call)
            .join(CIWait, CIWait.tool_call_id == ToolCall.id)
            .join(TestRun, TestRun.ci_build_id == CIWait.ci_build_id),
        ]
        if WORK_UNIT.key in catalogue.offered(part.key):
            units = catalogue.row(catalogue.fact(WORK_UNIT.key))
            unit_conditions = _of(part, units, keys)
            unit = part.path(units)
            runs.append(
                select(unit, TestRun.id)
                .select_from(units.source())
                .join(TestRun, TestRun.work_unit_id == units["work_unit_id"])
                .where(*unit_conditions)
            )
        every = union(*runs).subquery("runs")
        thing, run = every.c
        flaky = exists().where(TestFailure.test_run_id == run, TestFailure.flaky)
        with self.bounds.read(self.db) as db:
            found: Sequence[Any] = db.execute(
                select(thing, func.count(run))
                .where(flaky)
                .group_by(thing)
                .execution_options(max_statement_length=LENGTH)
            ).all()
        return dict(cast(Sequence[tuple[Value, int]], found))

    def outlying(
        self,
        catalogue: Catalogue,
        part: Dimension,
        parts: Sequence[_PartCalls],
        at: datetime,
    ) -> list[Outlier]:
        """The thing's parts whose cost is an outlier among the ended parts
        of their role, every project's, by the rule the screen draws, the
        furthest above their median first."""
        costs = {
            one.key: one.cost
            for one in parts
            if one.key is not None and one.cost is not None
        }
        if part.next is None or not costs:
            return []
        below = catalogue.dimension(part.next)
        found = self.rows_service.answer(
            self.address_service.view(f"t=all&by={below.key}&m={COST}.sum", now=at),
            at,
            every=True,
        )
        values = {
            row.key: row.values[0]
            for row in found.rows
            if row.key is not None and row.values[0] is not None
        }
        held = standings(self.db, below, set(values) | set(costs))
        kind = part_of(catalogue, below)
        names = {one.key: one.name for one in parts}
        far: list[Outlier] = []
        for one, cost in costs.items():
            standing = held.get(one)
            role = None if standing is None else standing.role
            among = Peers(kind, held, role)
            peers = [
                value
                for other, value in values.items()
                if among.holds(other, other == one)
            ]
            judged: dict[Value, float] = dict(enumerate(peers))
            judged[None] = cost
            against = _against(cost, among.baseline(peers), peers)
            if None in outliers(judged) and against is not None:
                far.append(
                    Outlier(
                        token=token(below, one),
                        name=names[one],
                        role=role,
                        cost=figure(cost),
                        against=against,
                    )
                )
        return sorted(far, key=lambda one: -(one.against.times or 0))


def capped(digest: Digest, budget: int, size: Callable[[Digest], int]) -> Digest:
    """`digest` within `budget` bytes as `size` measures it: the timeline's
    parts cut first, then its gaps, the parts far above their role's usual
    cost, the asks, the runs and the figures, each from its last, each cut
    named."""
    return within(
        digest,
        budget,
        size,
        (
            Cut(
                lambda one: 0 if one.timeline is None else len(one.timeline.parts),
                lambda one, count: _timeline_cut(one, "parts", count, budget),
            ),
            Cut(
                lambda one: 0 if one.timeline is None else len(one.timeline.gaps),
                lambda one, count: _timeline_cut(one, "gaps", count, budget),
            ),
            Cut(
                lambda one: 0 if one.problems is None else len(one.problems.outliers),
                lambda one, count: _outliers_cut(one, count, budget),
            ),
            Cut(
                lambda one: 0 if one.now is None else len(one.now.asks),
                lambda one, count: _now_cut(one, "asks", count, budget),
            ),
            Cut(
                lambda one: 0 if one.now is None else len(one.now.runs),
                lambda one, count: _now_cut(one, "runs", count, budget),
            ),
            Cut(
                lambda one: 0 if one.figures is None else len(one.figures.figures),
                lambda one, count: _figures_cut(one, count, budget),
            ),
        ),
    )


def _timeline_cut(
    digest: Digest, field: Literal["parts", "gaps"], count: int, budget: int
) -> Digest:
    timeline = digest.timeline
    assert timeline is not None
    listed: tuple[Any, ...] = getattr(timeline, field)
    return replace(
        digest,
        timeline=replace(timeline, parts=timeline.parts[:-count])
        if field == "parts"
        else replace(timeline, gaps=timeline.gaps[:-count]),
        cut=(
            *digest.cut,
            f"timeline.{field}: the last {count} of {len(listed)}, past the "
            f"answer's {budget} bytes",
        ),
    )


def _outliers_cut(digest: Digest, count: int, budget: int) -> Digest:
    problems = digest.problems
    assert problems is not None
    listed = problems.outliers
    return replace(
        digest,
        problems=replace(problems, outliers=listed[:-count]),
        cut=(
            *digest.cut,
            f"problems.outliers: the last {count} of {len(listed)}, past the "
            f"answer's {budget} bytes",
        ),
    )


def _now_cut(
    digest: Digest, field: Literal["asks", "runs"], count: int, budget: int
) -> Digest:
    now = digest.now
    assert now is not None
    listed: tuple[Any, ...] = getattr(now, field)
    return replace(
        digest,
        now=replace(now, asks=now.asks[:-count])
        if field == "asks"
        else replace(now, runs=now.runs[:-count]),
        cut=(
            *digest.cut,
            f"now.{field}: the last {count} of {len(listed)}, past the answer's "
            f"{budget} bytes",
        ),
    )


def _figures_cut(digest: Digest, count: int, budget: int) -> Digest:
    assert digest.figures is not None
    listed = digest.figures.figures
    return replace(
        digest,
        figures=replace(digest.figures, figures=listed[:-count]),
        cut=(
            *digest.cut,
            f"figures: the last {count} of {len(listed)}, past the answer's "
            f"{budget} bytes",
        ),
    )


def _measures(catalogue: Catalogue, part: Dimension) -> tuple[list[str], list[str]]:
    """The measures of a thing's figures: every thing's, then its parts one
    level down, their count and cost per part; and apart the labeller's own
    measures, where its part has units."""
    found = list(FIGURES)
    units = WORK_UNIT.key in catalogue.offered(part.key)
    below = part.next
    if below is not None:
        counted = (
            "units"
            if units and WORK_UNIT.key in catalogue.offered(below)
            else catalogue.fact(catalogue.figure(COST).fact).counts
        )
        found += [f"{counted}.count.{below}", f"cost.mean.{below}"]
    if not units:
        return found, []
    counting = catalogue.fact(WORK_UNIT.key).counts
    return found, [
        f"{one.key}.sum"
        for one in catalogue.figures
        if one.fact == WORK_UNIT.key and one.key != counting
    ]


def _read(found: Rows, among: Peers) -> _Read:
    """The thing's values on its row of `found`, each measure's baseline and
    the peers' values."""
    focus = next((row for row in found.rows if row.focus), None)
    held = [row for row in found.rows if among.holds(row.key, row.focus)]
    return _Read(
        values=tuple(focus.values)
        if focus is not None
        else (None,) * len(found.measures),
        baselines=tuple(measure.baseline for measure in found.measures),
        peers=tuple(
            tuple(value for row in held if (value := row.values[index]) is not None)
            for index in range(len(found.measures))
        ),
        keys=tuple(row.key for row in held),
    )


def _against(
    value: float | None, baseline: Baseline | None, values: Iterable[float]
) -> Against | None:
    """`value` against its peers' `values` and their `baseline`; none where
    they have none."""
    if baseline is None:
        return None
    return Against(
        baseline=replace(
            baseline,
            median=figure(baseline.median),
            first=figure(baseline.first),
            third=figure(baseline.third),
        ),
        times=None
        if value is None or not baseline.median
        else round(value / baseline.median, 2),
        rank=None if value is None else sum(1 for one in values if one > value) + 1,
        of=baseline.count + 1,
    )


def _address(view: View, at: datetime, state: State | None = None) -> str:
    """The address of `view`, or of `state` read as it was, with its time
    fixed as it stands at `at`."""
    state = state or view.address.state
    time = fixed(state.time, view.catalogue, view.weeks, at)
    return PREFIX + write(replace(state, time=time))


def _clipped(found: Iterable[Any], span: Interval) -> list[Interval]:
    return [
        (max(start, span[0]), min(end, span[1]))
        for start, end in found
        if start is not None
        and end is not None
        and min(end, span[1]) > max(start, span[0])
    ]


def _cause(spells: Iterable[Spell], gap: Interval) -> Spell | None:
    """The spell that names `gap`'s cause: of the cause whose spells, added
    up within the gap and those that overlap counted once, cover the most of
    it, the first in `CAUSES` of two that cover as much, the spell of it that
    covers the most, the first of two; none where no spell covers it."""
    covering: dict[Cause, list[tuple[float, Spell]]] = {}
    for one in spells:
        if covered := _length(_clipped([(one.start, one.end)], gap)):
            covering.setdefault(one.cause, []).append((covered, one))
    if not covering:
        return None
    cause = max(
        covering,
        key=lambda kind: (
            _length(
                _merged(_clipped(((s.start, s.end) for _, s in covering[kind]), gap))
            ),
            -CAUSES.index(kind),
        ),
    )
    return max(covering[cause], key=lambda one: one[0])[1]


def _merged(intervals: Iterable[Interval]) -> list[Interval]:
    """The intervals with those that overlap joined."""
    merged: list[Interval] = []
    for start, end in sorted(intervals):
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged


def _length(intervals: Iterable[Interval]) -> float:
    return sum((end - start).total_seconds() for start, end in intervals)


def _figure(value: float | None) -> float | None:
    return None if value is None else figure(value)


def _in(moment: datetime | None, zone: ZoneInfo) -> datetime | None:
    return None if moment is None else moment.astimezone(zone)


def _or_none(column: Any) -> Any:
    return literal(None) if column is None else column


@dataclass(frozen=True)
class _PartCalls:
    """A part's Calls within the thing: its key and name, their first and
    last moment and cost, and its round and outcome where it has them."""

    key: Value
    name: str | None
    first: datetime
    last: datetime
    cost: float | None
    round: int | None
    outcome: str | None


def _troubles(catalogue: Catalogue, part: Dimension) -> list[_Trouble]:
    """The troubles a thing of `part` has measures for: those of `TROUBLES`
    whose fact offers the part, and the parts done again where its parts
    one level down are work units."""
    offered = catalogue.offered(part.key)
    found: list[_Trouble] = []
    for key, count, amount, split in TROUBLES:
        counted = catalogue.figure(count.split(".")[0])
        if counted.fact in offered:
            found.append((key, counted.label, f"{counted.line}.", count, amount, split))
    below = part.next
    if (
        below is not None
        and WORK_UNIT.key in offered
        and WORK_UNIT.key in catalogue.offered(below)
    ):
        found.append(
            (
                "rework",
                "Parts done again",
                "Its parts one level down that are work done again, of any rework "
                "kind, and the cost of the work done again in it.",
                f"units.count.{below}(rework=1)",
                f"{COST}.sum(rework=1)",
                None,
            )
        )
    return found


def _simple(written: str) -> Simple:
    figure_, aggregate = written.split(".")
    return Simple(figure_, aggregate)


def _median(baseline: Baseline | None) -> float | None:
    return None if baseline is None else figure(baseline.median)


def _above(trouble: Trouble) -> bool:
    """Whether a trouble is out of the ordinary: above its peers' median,
    or above none where it has no peers."""
    return trouble.count > (trouble.median or 0)


def _of(part: Dimension, row: Row, keys: Sequence[Value]) -> list[ColumnElement[bool]]:
    """The conditions that keep the rows of the things of `part` among
    `keys`, a part's `narrows` among them."""
    thing = part.thing
    assert thing is not None
    held = _array(keys, thing.key)
    conditions = [part.path(row) == any_(held)]
    if part.narrows is not None:
        conditions.append(part.narrows(row, held))
    return conditions


def _array(keys: Iterable[Any], column: Any) -> Any:
    """`keys` as one array of `column`'s type."""
    return literal(list(keys), ARRAY(column.type))


def _span(calls: ThingCalls | None) -> Interval | None:
    """A thing's first Call to its last, none where it has no Call."""
    if calls is None or calls.first is None or calls.last is None:
        return None
    return (calls.first, calls.last)
