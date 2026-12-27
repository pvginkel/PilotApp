"""The digest's third layer: `timeline`, the thing's parts one level down
and its gaps with their causes (`digest.DigestService`)."""

from __future__ import annotations

import uuid
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import and_, any_, func, literal, select

from app.dashboard.address import View
from app.dashboard.catalogue import Catalogue, Dimension
from app.dashboard.counts import COST
from app.dashboard.digest_figures import (
    Cause,
    FiguresLayer,
    Interval,
    Spell,
    _clipped,
    _figure,
    _length,
    _merged,
)
from app.dashboard.digest_now import _address, _array, _of, _or_none
from app.dashboard.opens import TOP
from app.dashboard.state import Value
from app.dashboard.statements_rows import LENGTH, with_names
from app.dashboard.words_state import figure, token
from app.models import CIBuild, CIWait, Item, ToolCall, Wait

CAUSES: tuple[Cause, ...] = ("hold", "ask", "wait", "ci_build")
"""A gap's causes, the first of two that cover as much of it named."""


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


class TimelineLayer(FiguresLayer):
    """Reads the thing's parts, and its gaps with their causes."""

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
        name = None if below.name is None else below.name(row)
        amount = cost.path(row)
        moment = row["at"]
        with self.bounds.read(self.db) as db:
            found = db.execute(
                with_names(
                    select(
                        value.label("key"),
                        *([] if name is None else [func.min(name).label("name")]),
                        func.min(moment).label("first"),
                        func.max(moment).label("last"),
                        func.sum(amount).label("cost"),
                    )
                    .select_from(row.source())
                    .where(*conditions)
                    .group_by(value)
                    .order_by(func.min(moment), value),
                    {"name": (below, "key")},
                    lambda parts: (parts.first, parts.key),
                ).execution_options(max_statement_length=LENGTH)
            ).all()
        said: dict[Value, tuple[int | None, str | None]] = {}
        held = below.thing
        keys = [one.key for one in found if one.key is not None]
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
                key=one.key,
                name=(below.null if one.key is None else one._mapping.get("name")),
                first=one.first,
                last=one.last,
                cost=None if one.cost is None else float(one.cost),
                round=said.get(one.key, (None, None))[0],
                outcome=said.get(one.key, (None, None))[1],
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
