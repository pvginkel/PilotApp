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
  them and it; the time to its last Call is set against the peers' too. A
  running thing's figures are partial.
- Each section ends on its `address`, its time fixed (`address.fixed`).
  Times are in the catalogue's zone with their offset, a duration a number
  of seconds, a figure rounded to four significant digits. An answer is
  16 KB at most (`cap`), aimed at some 6 KB: past its budget it cuts the
  asks, the runs and the figures, each from its last, and names each cut.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Collection, Iterable, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from typing import Any, Literal, cast, get_args
from zoneinfo import ZoneInfo

from sqlalchemy import ARRAY, func, literal, select
from sqlalchemy.orm import Session

from app.dashboard.address import AddressService, View, fixed
from app.dashboard.bounds import Bounds
from app.dashboard.cap import Cut, within
from app.dashboard.catalogue import Catalogue, Dimension
from app.dashboard.counts import COST
from app.dashboard.facts import WORK_UNIT
from app.dashboard.reading import TOP
from app.dashboard.refusal import Fault, refused_thing
from app.dashboard.rows import Rows, RowsService
from app.dashboard.search import thing_calls
from app.dashboard.state import PREFIX, Value, write
from app.dashboard.statements import LENGTH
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
from app.models import Block, Hold, Item, ProgressStep, Work
from app.models import Session as AgentSession
from app.models.reference import ProgressState, SessionState
from app.services.step_estimate import StepEstimates
from app.services.walk_service import latest_walk_end
from app.services.working_on import unanswered

Section = Literal["now", "figures"]
SECTIONS: tuple[Section, ...] = get_args(Section)
"""The sections a digest holds, each by default."""

SESSION = "psession"
"""The part of Pilot's Sessions, of which a run is one."""

ON_THE_MOVE = (SessionState.STARTING, SessionState.RUNNING)
"""The states of a Session whose turn goes on, which no ask waits on."""

FIGURES = ("cost.sum", "calls.count", "miss_cost.sum", "r:rework_share", "ctx.max")
"""The measures every thing's figures read, in the order the answer gives
them, its parts' after the Calls'."""

Interval = tuple[datetime, datetime]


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
    their median, and its rank among them and it, the largest first."""

    baseline: Baseline
    times: float | None
    rank: int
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
    ) -> Digest:
        """The digest of `thing`, `<dimension>:<key>`, at `now`: the
        `sections` asked for, all of them where none is.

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
        walked = latest_walk_end(self.db)
        sessions = self.sessions(catalogue, part, focus.key)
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
                span=None
                if calls is None or calls.first is None or calls.last is None
                else (calls.first, calls.last),
                at=now,
            )
            if "figures" in asked
            else None,
        )

    # ------------------------------------------------------------ the thing

    def sessions(
        self, catalogue: Catalogue, part: Dimension, key: Value
    ) -> tuple[uuid.UUID, ...]:
        """The Sessions of the thing: its own where it is one, those a
        project works, else those its Calls ran in."""
        if part.key == SESSION:
            assert isinstance(key, uuid.UUID)
            return (key,)
        if part.key == TOP:
            return tuple(
                self.db.scalars(
                    select(AgentSession.id).where(AgentSession.project_id == key)
                )
            )
        row = catalogue.row(catalogue.fact(catalogue.figure(COST).fact))
        path = part.path(row)
        conditions = [path == key]
        if part.narrows is not None:
            assert part.thing is not None
            conditions.append(
                part.narrows(row, literal([key], ARRAY(part.thing.key.type)))
            )
        session = row["session_id"]
        with self.bounds.read(self.db) as db:
            return tuple(
                db.scalars(
                    select(session)
                    .select_from(row.source())
                    .where(*conditions, session.is_not(None))
                    .distinct()
                    .execution_options(max_statement_length=LENGTH)
                )
            )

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
            catalogue, part, sessions, span, among, every_read, project_read, at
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
        sessions: Sequence[uuid.UUID],
        span: Interval | None,
        among: Peers,
        every: _Read,
        project: _Read | None,
        at: datetime,
    ) -> list[FigureWords]:
        """The time from the thing's first Call to its last against its
        peers', and of it the time held, the time waited on a person and the
        active time that leaves."""
        elapsed = None if span is None else (span[1] - span[0]).total_seconds()
        with self.bounds.read(self.db) as db:
            spans = thing_calls(db, catalogue, part, every.keys)
        lengths = {
            key: (one.last - one.first).total_seconds()
            for key, one in spans.items()
            if one.first is not None and one.last is not None
        }

        def against(read: _Read | None) -> Against | None:
            if read is None:
                return None
            values = [lengths[key] for key in read.keys if key in lengths]
            return _against(elapsed, among.baseline(values), values)

        held = self.held(sessions, span, at)
        waited = self.waited(sessions, part, span, at)
        busy = _length(_merged([*held, *waited]))
        return [
            FigureWords(
                key="elapsed",
                name="Elapsed",
                unit=UNITS["seconds"],
                definition="From its first Call to its last.",
                value=_figure(elapsed),
                project=against(project),
                every=against(every),
            ),
            FigureWords(
                key="held",
                name="Held",
                unit=UNITS["seconds"],
                definition=(
                    "The time between its first Call and its last that Pilot "
                    "held one of its Sessions."
                ),
                value=_figure(_length(held)) if span else None,
            ),
            FigureWords(
                key="waited_on_person",
                name="Waited on a person",
                unit=UNITS["seconds"],
                definition=(
                    "The time between its first Call and its last that an ask "
                    "of it was a person's to answer."
                ),
                value=_figure(_length(waited)) if span else None,
            ),
            FigureWords(
                key="active",
                name="Active",
                unit=UNITS["seconds"],
                definition=(
                    "The time from its first Call to its last, less what was "
                    "held or waited on a person."
                ),
                value=None if elapsed is None else _figure(elapsed - busy),
            ),
        ]

    def held(
        self, sessions: Sequence[uuid.UUID], span: Interval | None, at: datetime
    ) -> list[Interval]:
        """The time `sessions` were held within `span`, merged."""
        if span is None:
            return []
        found = self.db.execute(
            select(Hold.started_at, func.coalesce(Hold.ended_at, at)).where(
                Hold.session_id.in_(sessions),
                Hold.started_at < span[1],
                func.coalesce(Hold.ended_at, at) > span[0],
            )
        ).all()
        return _merged(_clipped(found, span))

    def waited(
        self,
        sessions: Sequence[uuid.UUID],
        part: Dimension,
        span: Interval | None,
        at: datetime,
    ) -> list[Interval]:
        """The time an ask of the thing's was a person's to answer within
        `span`, merged: from its handing to its answer or its close."""
        if span is None:
            return []
        until = func.coalesce(Block.answered_at, Block.done_at, at)
        of = (
            Item.project_id.in_(
                select(AgentSession.project_id).where(AgentSession.id.in_(sessions))
            )
            if part.key == TOP
            else Item.created_by_session_id.in_(sessions)
        )
        found = self.db.execute(
            select(Block.handed_at, until)
            .select_from(Block)
            .join(Item, Item.id == Block.document_id)
            .where(of, Block.handed_at < span[1], until > span[0])
        ).all()
        return _merged(_clipped(found, span))


def capped(digest: Digest, budget: int, size: Callable[[Digest], int]) -> Digest:
    """`digest` within `budget` bytes as `size` measures it: the asks cut
    first, then the runs, then the figures, each from its last, each cut
    named."""
    return within(
        digest,
        budget,
        size,
        (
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
    larger = sum(1 for one in values if value is not None and one > value)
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
        rank=larger + 1,
        of=baseline.count + 1,
    )


def _address(view: View, at: datetime) -> str:
    """The address of `view` with its time fixed as it stands at `at`."""
    state = view.address.state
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
