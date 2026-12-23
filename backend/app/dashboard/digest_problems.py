"""The digest's fourth layer: `problems`, the thing's troubles against
its peers, its flaky test runs and its parts far above their role's usual
cost (`digest.DigestService`)."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Any, cast

from sqlalchemy import and_, exists, func, select, union

from app.dashboard.address import View
from app.dashboard.catalogue import Catalogue, Dimension
from app.dashboard.counts import COST
from app.dashboard.digest_figures import Against, _against, _figure
from app.dashboard.digest_now import _address, _of
from app.dashboard.digest_timeline import TimelineLayer, _PartCalls
from app.dashboard.facts import WORK_UNIT
from app.dashboard.outliers import outliers
from app.dashboard.state import Simple, Value, write_value
from app.dashboard.statements_rows import LENGTH
from app.dashboard.things import Baseline, Peers, part_of, standings
from app.dashboard.words_state import figure, token
from app.models import CIWait, TestFailure, TestRun, ToolCall

OUTLYING = 5
"""How many of the parts far above their role's usual cost the problems
name, the furthest first."""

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


class ProblemsLayer(TimelineLayer):
    """Reads what is out of the ordinary in the thing."""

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
        held = [row for row in found.rows if among.holds(row.key, row.key == key)]
        own = next((row.values for row in found.rows if row.key == key), None)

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
