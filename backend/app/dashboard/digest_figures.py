"""The digest's second layer: `figures`, each against its peers, the
thing's times among them, and the spells it was held or waited on a person
(`digest.DigestService`)."""

from __future__ import annotations

import uuid
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Any, Literal

from sqlalchemy import any_, func, select

from app.dashboard.address import View
from app.dashboard.catalogue import Catalogue, Dimension
from app.dashboard.counts import COST
from app.dashboard.digest_now import NowLayer, _address, _array
from app.dashboard.facts import WORK_UNIT
from app.dashboard.opens import TOP
from app.dashboard.rows import Rows
from app.dashboard.search import ThingCalls, thing_calls
from app.dashboard.state import Value
from app.dashboard.things import Baseline, Peers, part_of, peers, standings
from app.dashboard.words_state import UNITS, definition, figure, named, token
from app.models import Block, Hold, Item

Cause = Literal["hold", "ask", "wait", "ci_build", "unknown"]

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
class _Read:
    """What one rows read gives the figures: each measure's value on the
    thing's row and its baseline, and the peers' values, by measure."""

    values: tuple[float | None, ...]
    baselines: tuple[Baseline | None, ...]
    peers: tuple[tuple[float, ...], ...]
    keys: tuple[Value, ...]


class FiguresLayer(NowLayer):
    """Reads the thing's figures against its peers, and its spells."""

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
        every_read = _read(every, among, key)
        project_read = None if own_project is None else _read(own_project, among, key)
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


def _read(found: Rows, among: Peers, thing: Value) -> _Read:
    """The values of `thing` on its row of `found`, its peers' values and each
    measure's baseline over them."""
    own = next((row for row in found.rows if row.key == thing), None)
    held = [row for row in found.rows if among.holds(row.key, row.key == thing)]
    values = tuple(
        tuple(value for row in held if (value := row.values[index]) is not None)
        for index in range(len(found.measures))
    )
    return _Read(
        values=tuple(own.values) if own is not None else (None,) * len(found.measures),
        baselines=tuple(among.baseline(peers) for peers in values),
        peers=values,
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


def _span(calls: ThingCalls | None) -> Interval | None:
    """A thing's first Call to its last, none where it has no Call."""
    if calls is None or calls.first is None or calls.last is None:
        return None
    return (calls.first, calls.last)
