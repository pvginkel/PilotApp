"""The two counts (F154.6), each answered as a task, and one attribute's
values in a view's scope, searched, answered at once (`architecture.md`
Part 1, "The routes, by what they answer").

- **The attributes' counts**, asked when By's panel opens: each
  dimension's count of values in the view's scope, none counting as one,
  under every chip, its own included, so that a drilled project reads one
  (F163.2); an order dimension its part's. Each is counted on the first
  fact that offers it: a dimension whose values are open in a statement of
  its own, so that no statement's grouping takes more temporary disk than
  the database allows one, those with a closed list together, and the
  fact's own part, which no grouping counts, with the fact's first
  statement; each statement's counts are handed on as they come.
- **The quick filters' counts and amounts**, asked with the view: each
  quick filter's count, the rows it keeps of the fact its condition is on
  or the items of its grain among them, and its figure summed over the rows
  it keeps, in the view's scope and under the quick filters that are on, so
  that one that is on narrows the others' (F162.6); one statement a fact,
  so that no query of the view groups twice for one, an each-item filter
  coarser than the call among them. One on the By's rows, the outlier rows'
  or a threshold's, counts the By's rows it keeps, judged on the rows of
  the view's first measure or of its threshold's, and its figure summed over
  them; one of those that is on narrows the others to the rows it keeps.
- **One attribute's values**, for a filter's pane: in the view's scope
  without the attribute's own chips, so that its other values show, each
  value with its rows and its cost, those whose label or key holds the
  words searched, the largest cost first, a time's in their order; at most
  `VALUES`, with the count of all.

Each counts in the scope before a threshold on the By's rows and the
outlier rows' chip (D5), `Plan.scope`, and every statement runs under the
engine's bounds. A task is answered when it is done, its reads one after
another, each statement of the attributes' counts in a read of its own, and
the quick filters' judging of the By's rows in one and their tallies in
another, so that only a read, never the task whole, is held to the engine's
timeout; a task's reads are a count's, serial and in the counts' slots, an
attribute's values a view's, those of the Calls serial (D334): PostgreSQL
estimates 200 groups of them where there are as many as Calls, so that each
worker's grouping reduces nothing and each process sorts every row to disk.
A task's reads stop once whoever asked for it is gone, the one running with
its statement and the rest unread.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy.orm import Session

from app.dashboard.address import Address, AddressService, View
from app.dashboard.bounds import Bounds, Gone
from app.dashboard.catalogue import Catalogue, Dimension, QuickFilter
from app.dashboard.facts import CALL
from app.dashboard.outliers import outliers
from app.dashboard.planner import Condition, Plan, Threshold, plan
from app.dashboard.reading import read_chip
from app.dashboard.refusal import listed, nearest, quoted
from app.dashboard.rows import Shaper, ran, value_label
from app.dashboard.state import (
    Chip,
    Measure,
    OnItems,
    OnRows,
    Outliers,
    Pin,
    Simple,
    Value,
)
from app.dashboard.statements import (
    Tally,
    attributes,
    statements,
    tallied,
    valued,
)
from app.exceptions import ValidationException

VALUES = 200
"""The values an attribute's answer carries at most."""

COST = "cost"
"""The figure a value's amount is the sum of."""


@dataclass(frozen=True)
class Count:
    """A dimension's count of values in a view's scope."""

    dimension: str
    count: int


Counted = Callable[[tuple[Count, ...], int, int], None]
"""Handed each statement's counts as they come, with the statements run so
far and the statements there are to run."""


@dataclass(frozen=True)
class QuickFilterCount:
    """A quick filter's count in a view's scope, and its figure's sum over
    what it keeps, none where it names no figure."""

    key: str
    count: int
    amount: float | None


@dataclass(frozen=True)
class AttributeValue:
    """One value of an attribute in a view's scope: `key` typed as its
    dimension reads it, `label` none where the key is its own, its rows, and
    their cost, none where the attribute's fact has no cost."""

    key: Value
    label: str | None
    count: int
    cost: float | None


@dataclass(frozen=True)
class Values:
    """An attribute's values in a view's scope, at most `VALUES` of the
    `total` that the search keeps."""

    address: Address
    zone: str
    dimension: Dimension
    values: tuple[AttributeValue, ...]
    total: int


class CountsService:
    """The two counts of a view, and an attribute's values."""

    def __init__(
        self, db: Session, address_service: AddressService, bounds: Bounds
    ) -> None:
        self.db = db
        self.address_service = address_service
        self.bounds = bounds

    def attributes(
        self,
        view: View,
        now: datetime,
        counted: Counted | None = None,
        gone: Gone | None = None,
    ) -> tuple[Count, ...]:
        """Each dimension's count of values in the view's scope, its time
        as it stands at `now`, in the catalogue's order; `counted` handed
        each statement's; stopped once `gone`.

        Raises:
            QueryRefusedException: a statement passed the engine's bounds
            ReadStoppedException: whoever asked is gone
        """
        catalogue = view.catalogue
        found = _scope(plan(view.address.state, catalogue, view.weeks, now))
        counting = _counting(catalogue)
        counts: dict[str, int] = {}
        for done, (fact, keys) in enumerate(counting, start=1):
            # Held after the first statement, a spec sees the task between
            # its first progress update and its end.
            with self.bounds.read(
                self.db,
                holdable="counts" if done > 1 else None,
                count=True,
                gone=gone,
            ) as db:
                found_row = db.execute(
                    attributes(found, catalogue, fact, keys).select
                ).one()
            part = {key: _counted(found_row, index) for index, key in enumerate(keys)}
            part.update(
                {
                    dimension.key: part[dimension.base]
                    for dimension in catalogue.dimensions
                    if dimension.base in part
                }
            )
            counts.update(part)
            if counted is not None:
                counted(
                    tuple(Count(key, count) for key, count in part.items()),
                    done,
                    len(counting),
                )
        return tuple(
            Count(dimension.key, counts.get(dimension.key, 0))
            for dimension in catalogue.dimensions
        )

    def quick_filters(
        self, view: View, now: datetime, gone: Gone | None = None
    ) -> tuple[QuickFilterCount, ...]:
        """Each quick filter's count and amount in the view's scope, under
        the quick filters that are on, its time as it stands at `now`, in
        the catalogue's order; stopped once `gone`.

        Raises:
            QueryRefusedException: a statement passed the engine's bounds
            ReadStoppedException: whoever asked is gone
        """
        catalogue = view.catalogue
        held = catalogue.quick_filters
        chips = [
            read_chip(quick_filter.condition, catalogue, view.weeks)
            for quick_filter in held
        ]
        found = _scope(plan(view.address.state, catalogue, view.weeks, now))
        with self.bounds.read(self.db, count=True, gone=gone) as db:
            judged, narrowed = _on_rows(db, view, now, held, chips)
        if narrowed is not None:
            found = replace(found, rows=tuple(narrowed))
        with self.bounds.read(self.db, count=True, gone=gone) as db:
            counted = _tallied(db, found, catalogue, held, chips, judged)
        return tuple(
            judged[index] if index in judged else counted[index]
            for index in range(len(held))
        )

    def values(
        self,
        written: str,
        dimension: str,
        search: str | None = None,
        now: datetime | None = None,
    ) -> Values:
        """The values of the attribute `dimension` in the scope of the
        state `written` without its own chips, its time as it stands at
        `now`, those whose label or key holds `search`, the case aside.

        Raises:
            StateRefusedException: the state has a fault
            ValidationException: the catalogue has no dimension `dimension`
            QueryRefusedException: a statement passed the engine's bounds
        """
        return self.values_of(
            self.address_service.view(written),
            dimension,
            search,
            now or datetime.now(UTC),
        )

    def values_of(
        self,
        view: View,
        dimension: str,
        search: str | None,
        now: datetime,
        every: bool = False,
    ) -> Values:
        """The values of the attribute `dimension` in the scope of `view`
        without its own chips, as `values` gives them; with `every`, a
        closed list's values the scope holds no row of after them, in the
        list's order, each with no rows.

        Raises:
            ValidationException: the catalogue has no dimension `dimension`
            QueryRefusedException: a statement passed the engine's bounds
        """
        catalogue = view.catalogue
        keys = [one.key for one in catalogue.dimensions]
        if dimension not in keys:
            near = nearest(dimension, keys)
            raise ValidationException(
                f'Cannot list the values of "{dimension}" because it is no '
                "dimension."
                + (f" Did you mean {listed(quoted(near), 'or')}?" if near else "")
                + ' describe_data("dimensions") lists them.'
            )
        chosen = catalogue.dimension(dimension)
        state = view.address.state
        own = replace(
            state,
            chips=tuple(
                chip
                for chip in state.chips
                if not (isinstance(chip, Pin) and chip.dimension == dimension)
            ),
        )
        found = _scope(plan(own, catalogue, view.weeks, now))
        words = (search or "").strip().casefold() or None
        closed = chosen.values is not None
        statement = valued(
            found,
            catalogue,
            chosen,
            catalogue.figure(COST),
            None if closed else words,
            None if closed else VALUES,
        )
        with self.bounds.read(
            self.db, view.deadline, serial=chosen.key == CALL.part
        ) as db:
            found_rows = db.execute(statement.select).all()
        listed_values = [
            AttributeValue(
                key=row.k,
                label=value_label(chosen, row.k, row._mapping.get("name")),
                count=row.n,
                cost=None if row._mapping.get("v") is None else float(row.v),
            )
            for row in found_rows
        ]
        if closed and every:
            costed = catalogue.figure(COST).fact == catalogue.offered(chosen.key)[0]
            held = {str(one.key) for one in listed_values}
            listed_values += [
                AttributeValue(
                    key=value.code,
                    label=value.name,
                    count=0,
                    cost=0.0 if costed else None,
                )
                for value in chosen.values or ()
                if value.code not in held
            ]
        if closed and words is not None:
            listed_values = [
                one
                for one in listed_values
                if words
                in f"{one.label or ''} {'' if one.key is None else one.key}".casefold()
            ]
        total = (
            len(listed_values) if closed else (found_rows[0].total if found_rows else 0)
        )
        return Values(
            address=view.address,
            zone=catalogue.zone,
            dimension=chosen,
            values=tuple(listed_values[:VALUES]),
            total=total,
        )


def _counting(catalogue: Catalogue) -> list[tuple[str, tuple[str, ...]]]:
    """The statements of the attributes' counts, each a fact and the
    dimensions it counts, which it is the first fact to offer: each fact's
    dimensions whose values are open one a statement, in the catalogue's
    order, then those with a closed list together, the fact's own part
    with the fact's first."""
    homes: dict[str, list[str]] = {}
    for dimension in catalogue.dimensions:
        offered = catalogue.offered(dimension.key)
        if dimension.base is None and offered:
            homes.setdefault(offered[0], []).append(dimension.key)
    counting: list[tuple[str, tuple[str, ...]]] = []
    for fact in catalogue.facts:
        keys = homes.get(fact.key, [])
        grouped = [key for key in keys if key != fact.part]
        statements = [
            [key] for key in grouped if catalogue.dimension(key).values is None
        ]
        closed = [key for key in grouped if catalogue.dimension(key).values is not None]
        if closed:
            statements.append(closed)
        if fact.part in keys:
            if statements:
                statements[0].append(fact.part)
            else:
                statements.append([fact.part])
        counting += [(fact.key, tuple(one)) for one in statements]
    return counting


def _scope(found: Plan) -> Plan:
    """The plan's scope alone: no marks, no threshold on the By's rows and
    no outlier rows' chip, its statements narrowed to no rows (D5)."""
    return replace(found, marks=(), thresholds=(), outliers=None, rows=None)


def _counted(row: Any, index: int) -> int:
    """A dimension's count from the attributes' row: grouped, its groups;
    the fact's own part, its rows with one and one for those with none."""
    mapping = row._mapping
    if f"a{index}" in mapping:
        return int(mapping[f"a{index}"])
    return int(mapping[f"n{index}"] or 0) + (1 if mapping[f"z{index}"] else 0)


def _on_rows(
    db: Session,
    view: View,
    now: datetime,
    held: Sequence[QuickFilter],
    chips: Sequence[Chip],
) -> tuple[dict[int, QuickFilterCount], set[Value] | None]:
    """The count and amount of each quick filter on the By's rows, by its
    index among `held`, and the By's values those that are on and keep hold,
    none where none such is on."""
    judged = [
        index for index, chip in enumerate(chips) if isinstance(chip, OnRows | Outliers)
    ]
    if not judged:
        return {}, None
    kept, sums = _judged(
        db,
        view,
        now,
        [held[index] for index in judged],
        [chips[index] for index in judged],
    )
    narrowed = _narrowed(
        [
            kept[place]
            for place, index in enumerate(judged)
            if held[index].key in view.address.state.quick_filters
            and not held[index].marks
        ]
    )
    answered: dict[int, QuickFilterCount] = {}
    for place, index in enumerate(judged):
        rows = kept[place] if narrowed is None else kept[place] & narrowed
        answered[index] = QuickFilterCount(
            held[index].key,
            len(rows),
            None
            if held[index].amount is None
            else _amount(sum(sums[place].get(row, 0.0) for row in rows)),
        )
    return answered, narrowed


def _tallied(
    db: Session,
    found: Plan,
    catalogue: Catalogue,
    held: Sequence[QuickFilter],
    chips: Sequence[Chip],
    judged: dict[int, QuickFilterCount],
) -> dict[int, QuickFilterCount]:
    """The count and amount of each quick filter `judged` does not hold, by
    its index among `held`: one statement a fact, each of its tallies a
    column."""
    tallies: dict[str, list[tuple[int, str, Tally]]] = {}
    for index, chip in enumerate(chips):
        if index not in judged:
            for on, role, tally in _tallies(catalogue, held[index], chip):
                tallies.setdefault(on, []).append((index, role, tally))
    taken: dict[int, dict[str, Any]] = {}
    for fact in catalogue.facts:
        mine = tallies.get(fact.key)
        if not mine:
            continue
        found_row = db.execute(
            tallied(found, catalogue, fact.key, [tally for _, _, tally in mine]).select
        ).one()
        for place, (index, role, _) in enumerate(mine):
            taken.setdefault(index, {})[role] = found_row[place]
    return {
        index: QuickFilterCount(
            held[index].key,
            int(columns["count"]),
            None if held[index].amount is None else _amount(columns["amount"]),
        )
        for index, columns in taken.items()
    }


def _tallies(
    catalogue: Catalogue, quick_filter: QuickFilter, chip: Chip
) -> list[tuple[str, str, Tally]]:
    """A quick filter's count, and its amount where it names a figure, each
    a tally on the fact it reads: a chip on values counts the rows of the
    first fact that offers its dimension, a condition on each item the
    items of its grain, or the rows, of its figure's fact."""
    if isinstance(chip, Pin):
        kept: Condition | OnItems = Condition(chip.dimension, chip.values, chip.negated)
        counted = Tally(kept)
        fact = catalogue.offered(chip.dimension)[0]
    else:
        assert isinstance(chip, OnItems)
        kept = replace(chip, marked=False)
        counted = Tally(kept, grain=chip.measure.grain)
        fact = catalogue.figure(chip.measure.figure).fact
    tallies = [(fact, "count", counted)]
    if quick_filter.amount is not None:
        tallies.append(
            (
                catalogue.figure(quick_filter.amount).fact,
                "amount",
                Tally(kept, figure=quick_filter.amount),
            )
        )
    return tallies


def _judged(
    db: Session,
    view: View,
    now: datetime,
    held: Sequence[QuickFilter],
    chips: Sequence[Chip],
) -> tuple[list[set[Value]], list[dict[Value, float]]]:
    """For each quick filter on the By's rows, the By's values it keeps in
    the view's scope, and on each of them its figure's sum: one read of the
    rows of the view's first measure, each threshold's and each figure's."""
    state = view.address.state
    asked: list[Measure] = [state.measures[0]]
    judging: list[int] = []
    summing: list[int | None] = []
    for quick_filter, chip in zip(held, chips, strict=True):
        if isinstance(chip, OnRows):
            judging.append(len(asked))
            asked.append(chip.measure)
        else:
            judging.append(0)
        if quick_filter.amount is None:
            summing.append(None)
        else:
            summing.append(len(asked))
            asked.append(Simple(quick_filter.amount, "sum"))
    found = _scope(
        plan(replace(state, measures=tuple(asked)), view.catalogue, view.weeks, now)
    )
    shaper = Shaper(view.catalogue, found, view.address)
    shaper.take(ran(db, statements(found, view.catalogue)))

    def values(at: int) -> dict[Value, float]:
        return {
            key: value
            for key, taken in shaper.rows.items()
            if (value := shaper.value(taken, found.measures[at])[0]) is not None
        }

    kept: list[set[Value]] = []
    for chip, at in zip(chips, judging, strict=True):
        if isinstance(chip, OnRows):
            threshold = Threshold(found.measures[at], chip.operator, chip.number)
            kept.append(
                {
                    key
                    for key, taken in shaper.rows.items()
                    if threshold.passes(shaper.value(taken, threshold.measured)[0])
                }
            )
        else:
            kept.append(outliers(values(at)))
    return kept, [{} if at is None else values(at) for at in summing]


def _narrowed(kept: Sequence[set[Value]]) -> set[Value] | None:
    """The By's values every one of `kept` holds, none where there are no
    sets to hold them."""
    if not kept:
        return None
    return set.intersection(*kept)


def _amount(value: Decimal | float | None) -> float:
    """A sum over what a quick filter keeps, 0 where nothing it keeps has
    the figure."""
    return 0.0 if value is None else float(value)
