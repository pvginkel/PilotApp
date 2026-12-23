"""A view's rows (F154.1, F154.3): every measure on each of the By's rows and
on the All row, with the split by the color, answered from Pilot's record at
the query down the one path — read, checked, written back as the answer's
address, planned, run under the bounds, shaped. The Rows and the Table draw
it.

- A row is a value of the By any statement reads; a measure's value on it
  none where it has no item there, and `n` its items with a value.
- A ratio is its numerator over its denominator on each row, none where the
  denominator is none or zero; a numerator with no item is 0 where it is a
  sum or a count and the denominator has items.
- The rows are in the sort the state names, else by the first measure, the
  largest first; a row with none in the column last. The rows that hold the
  focus stand before the others. At most `ROWS` are answered, with the count
  of all.
- Where every row holds the focus, as in a view drilled into the thing it is
  opened on, none is marked as holding it (`things.told_apart`).
- The color's values are those any measure that stacks holds on the All
  row, by the first one's amount there, the largest first, then by the
  next's, past `COLORS` folded into one; the token kinds in their order.
  Each row splits each measure that stacks over those values.
- A measure's `baseline` is that of its rows' values on the peers' rule
  (`things`): never a row that holds the focus, a thing still running or the
  row of none, and of the focus's role where it is a row of the By; its
  median the one the Rows draw a tick at.
- A measure refused names why, and the measure that stands in for it where
  one does, whose values it then carries.
- A threshold on the By's rows and the outlier rows' chip are judged on
  every row before any is dropped; where they keep fewer than all, the All
  row counts the rows kept, so that it counts what the chart shows (D5): a
  sum, a count, a largest value and a mean summed from them, a median, a P90
  and a measure over items answered again from them. A filter pane's and
  By's counts keep the scope before them.
- A row is marked where every mark holds: each marked threshold passes, it
  is an outlier where the outlier rows' chip marks, and it holds a row the
  marked chips on values and on each item keep, where there are any. Under
  those chips each measure that adds up has its marked part, on a row that
  is marked, and 0 on one that is not; the All row's is the sum of its
  rows'.
- A row says the By a click on it moves to, its `next` (`opens`), read for
  the rows the answer draws (`drill.rows_opening`).
- Times are instants with the engine's zone beside them, never text, which
  the page writes: the window's spans, a key of the By or of the color that
  is a time, and a row's time where its By's values have one.
- A Call's row says its conversation (`Dimension.thread`), so that a click on
  it opens the reader there.
"""

from __future__ import annotations

import re
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy.orm import Session

from app.dashboard.address import Address, AddressService, View
from app.dashboard.assembly import ratio_format
from app.dashboard.bounds import Bounds
from app.dashboard.catalogue import COUNT, Catalogue, Dimension, Format
from app.dashboard.drill import rows_opening
from app.dashboard.opens import Opens
from app.dashboard.outliers import outliers
from app.dashboard.planner import Plan, Planned, PlannedRatio, Window, plan
from app.dashboard.state import (
    OWN_COLUMNS,
    TOKEN_KIND,
    RatioKey,
    Sort,
    Value,
    WrittenRatio,
    measure_key,
    simple_key,
)
from app.dashboard.statements import Statement, adds, scanned, stacks, statements
from app.dashboard.statements_rows import Items, Marked, Scan
from app.dashboard.things import (
    Baseline,
    Peers,
    Standing,
    part_of,
    peers,
    standings,
    told_apart,
)

ROWS = 2_000
"""The rows an answer carries at most."""

COLORS = 12
"""The color's values an answer names; the rest fold into one."""

TOKEN_KIND_LABEL = "Token kind"


@dataclass(frozen=True)
class StandIn:
    """The measure answered in a refused one's place: its key as the normal
    form writes it, and its label."""

    key: str
    label: str


@dataclass(frozen=True)
class Measure:
    """A measure as the rows answer it: `key` as the normal form writes it,
    `aggregate` and `grain` none for a ratio, `refused` why where it is, and
    `stand_in` what is answered in its place, where anything is; `format`
    that of what is answered."""

    key: str
    label: str
    format: Format
    aggregate: str | None
    grain: str | None
    stacks: bool
    refused: str | None
    baseline: Baseline | None
    stand_in: StandIn | None = None


@dataclass(frozen=True)
class ColorValue:
    """A value of the color, `others` the count of values folded into it,
    0 for a value of its own; `label` none where the key is its own."""

    key: Value
    label: str | None
    total: float | None
    others: int = 0


@dataclass(frozen=True)
class Color:
    key: str
    label: str
    values: tuple[ColorValue, ...]


@dataclass(frozen=True)
class Line:
    """The All row or a row of the By: each measure's value and its items
    with one, each measure's split over the color's values, none for one
    that does not stack, and, where a chip marks a fact's rows, each
    measure's marked part, none for one that does not add up."""

    values: tuple[float | None, ...]
    n: tuple[int, ...]
    split: tuple[tuple[float, ...] | None, ...] | None
    marks: tuple[float | None, ...] | None = None


@dataclass(frozen=True)
class ByRow(Line):
    """A row of the By: `at` the instant its value is at, where the By's
    values have one (`Dimension.at`), none on the row of none; `open` the
    path of its thing's page in the app, where its value is a thing that has
    one; `next` the By a click on it moves to, none where it moves to none;
    `conversation` the one its value lies in, where the By's values lie in
    one (`Dimension.thread`), none on the row of none."""

    key: Value = None
    label: str | None = None
    at: datetime | None = None
    focus: bool = False
    marked: bool = False
    open: str | None = None
    next: str | None = None
    conversation: uuid.UUID | None = None


@dataclass(frozen=True)
class Rows:
    """A view's rows."""

    address: Address
    zone: str
    window: Window
    by: Dimension
    measures: tuple[Measure, ...]
    color: Color | None
    all: Line
    rows: tuple[ByRow, ...]
    total_rows: int
    sort: Sort


@dataclass
class _Taken:
    """What the statements give of one row."""

    values: dict[int, tuple[Any, int]] = field(default_factory=dict)
    """Each measure's value and its items with one; a scanned mean's sum,
    which `Shaper.simple` divides by them."""
    by_color: dict[int, dict[Value, Any]] = field(default_factory=dict)
    kinds: dict[int, dict[str, Any]] = field(default_factory=dict)
    name: str | None = None
    at: datetime | None = None
    thread: uuid.UUID | None = None
    axis: Any = None
    focus: bool = False
    marked: dict[int, Any] = field(default_factory=dict)
    """Each marking measure's part under the marks."""
    held: int = 0
    """The rows the marks keep."""
    judged: bool = True
    """Whether every marked threshold passes, and it is an outlier where
    the outlier rows' chip marks."""


class RowsService:
    """A view's rows, from its state as the URL writes it."""

    def __init__(
        self, db: Session, address_service: AddressService, bounds: Bounds
    ) -> None:
        self.db = db
        self.address_service = address_service
        self.bounds = bounds

    def rows(self, written: str, now: datetime | None = None) -> Rows:
        """The rows of the state `written`, its time as it stands at `now`.

        Raises:
            StateRefusedException: the state has a fault
            QueryRefusedException: a statement passed the engine's bounds
        """
        return self.answer(self.address_service.view(written), now or datetime.now(UTC))

    def answer(self, view: View, now: datetime, every: bool = False) -> Rows:
        """The rows of `view`, its time as it stands at `now`: the first
        `ROWS` of them, or with `every` all.

        Raises:
            QueryRefusedException: a statement passed the engine's bounds
        """
        found = plan(view.address.state, view.catalogue, view.weeks, now)
        with self.bounds.read(self.db, view.deadline) as db:
            shaper, _ = answered(db, found, view.catalogue, view.address)
            opens = rows_opening(
                db, view.catalogue, found, view.address.state.levels, shaper.rows
            )
        return shaper.shaped(opens, every=every)


def answered(
    db: Session, found: Plan, catalogue: Catalogue, address: Address
) -> tuple[Shaper, tuple[Value, ...]]:
    """The plan's statements run on `db` and their rows judged: the shaper
    holding the rows a threshold or the outlier rows' chip keeps, where they
    keep fewer than all with the All row of the statements over items and of
    medians answered again from them, and the standing of each thing the
    rows kept are, the focus's among them; and every value of the By the
    statements read, those dropped among them."""
    shaper = Shaper(catalogue, found, address)
    shaper.take(ran(db, statements(found, catalogue)))
    read = tuple(shaper.rows)
    kept = shaper.judge()
    if kept:
        narrowed = replace(found, rows=kept, marks=())
        for statement in statements(narrowed, catalogue):
            if isinstance(statement, Items):
                shaper.whole(statement, db.execute(statement.select).all())
    part = part_of(catalogue, catalogue.dimension(found.by))
    focus = found.focus
    shaper.standings = standings(
        db,
        part,
        {
            *shaper.rows,
            *([focus.key] if focus is not None and focus.dimension == part.key else []),
        },
    )
    return shaper, read


def ran(
    db: Session, built: Sequence[Statement]
) -> list[tuple[Statement, Sequence[Any]]]:
    return [(statement, db.execute(statement.select).all()) for statement in built]


class Shaper:
    def __init__(self, catalogue: Catalogue, found: Plan, address: Address) -> None:
        self.catalogue = catalogue
        self.plan = found
        self.address = address
        self.simples = found.simples
        self.rolled = tuple(
            index for index, planned in enumerate(self.simples) if scanned(planned)
        )
        """The measures the scans answer, whose All row the rows roll up."""
        self.rows: dict[Value, _Taken] = {}
        self.all = _Taken()
        """The All row the statements over items and of medians give."""
        self.names: dict[Value, Any] = {}
        self.standings: dict[Value, Standing] = {}
        """The standing of each thing the By's values are."""

    def take(self, answers: Sequence[tuple[Statement, Sequence[Any]]]) -> None:
        """What the statements give."""
        for statement, found in answers:
            for row in found:
                if isinstance(statement, Marked):
                    self.held(statement, row)
                elif isinstance(statement, Scan):
                    self.scanned(statement, row)
                else:
                    self.itemised(statement, row)

    def whole(self, statement: Items, found: Sequence[Any]) -> None:
        """The All row `statement` gives, of the rows kept."""
        for row in found:
            self.itemised(statement, row, whole_only=True)

    def judge(self) -> tuple[Value, ...] | None:
        """The rows judged by the thresholds and the outlier rows' chip, on
        every row before any is dropped: those that fail one that keeps
        dropped, and the All row of the statements over items and of medians
        then left to be answered again; the By's values kept, none where
        every row is."""
        found = self.plan
        if not found.judges:
            return None
        outlying: set[Value] = set()
        if found.outliers is not None:
            outlying = outliers(
                {
                    key: value
                    for key, taken in self.rows.items()
                    if (value := self.value(taken, found.measures[0])[0]) is not None
                }
            )

        def passes(taken: _Taken, marked: bool) -> bool:
            return all(
                threshold.passes(self.value(taken, threshold.measured)[0])
                for threshold in found.thresholds
                if threshold.marked == marked
            )

        kept = {
            key: taken
            for key, taken in self.rows.items()
            if passes(taken, False) and (found.outliers != "keep" or key in outlying)
        }
        for key, taken in kept.items():
            taken.judged = passes(taken, True) and (
                found.outliers != "mark" or key in outlying
            )
        if len(kept) == len(self.rows):
            return None
        self.rows = kept
        self.all = _Taken()
        return tuple(kept)

    def summed(self) -> _Taken:
        """The All row: the statements' over items and of medians, and each
        measure the scans answer, each split among them, rolled up from the
        rows."""
        whole = _Taken(values=dict(self.all.values))
        for taken in self.rows.values():
            for index in self.rolled:
                if index in taken.values:
                    whole.values[index] = _rolled(
                        self.simples[index].answered.aggregate,
                        whole.values.get(index),
                        taken.values[index],
                    )
            for index, cells in taken.by_color.items():
                into = whole.by_color.setdefault(index, {})
                for value, amount in cells.items():
                    into[value] = into.get(value, 0) + (amount or 0)
            for index, kinds in taken.kinds.items():
                totals = whole.kinds.setdefault(index, {})
                for kind, amount in kinds.items():
                    totals[kind] = _added(totals.get(kind), amount)
        return whole

    def shaped(
        self, opens: Opens, sort: Sort | None = None, every: bool = False
    ) -> Rows:
        """The rows answered, `opens` what each opens: in `sort`, else those
        that hold the focus first, in the state's sort, else by the first
        measure, the largest first; the first `ROWS` of them, or with `every`
        all."""
        whole = self.summed()
        state = self.address.state
        by = self.catalogue.dimension(self.plan.by)
        stacked = [
            stacks(planned, self.plan.color, self.catalogue)
            if isinstance(planned, Planned)
            else False
            for planned in self.plan.measures
        ]
        color = self.color(
            [
                self.simples.index(planned)
                for planned, stacks_ in zip(self.plan.measures, stacked, strict=True)
                if stacks_ and isinstance(planned, Planned)
            ],
            whole,
        )
        marking = (
            bool(self.plan.marks)
            or self.plan.outliers == "mark"
            or any(threshold.marked for threshold in self.plan.thresholds)
        )
        apart = told_apart([taken.focus for taken in self.rows.values()])
        rows = []
        for key, taken in self.rows.items():
            marked = marking and self.marked(taken)
            line = self.line(taken, color, stacked, marked)
            rows.append(
                ByRow(
                    values=line.values,
                    n=line.n,
                    split=line.split,
                    marks=line.marks,
                    key=key,
                    label=value_label(by, key, taken.name),
                    at=None if key is None else taken.at,
                    focus=apart and taken.focus,
                    marked=marked,
                    open=self.page(key),
                    next=opens.row(self.plan.by, key, state.levels),
                    conversation=taken.thread,
                )
            )
        axes = {key: one.axis for key, one in self.rows.items()}
        if sort is None:
            sort = state.sort or Sort("desc", measure_key(state.measures[0]))
            rows = _sorted(rows, sort, state.measures, axes)
            rows.sort(key=lambda row: not row.focus)
        else:
            rows = _sorted(rows, sort, state.measures, axes)
        among = peers(part_of(self.catalogue, by), self.plan.focus, self.standings)
        measures = tuple(
            self.measure(
                index,
                measured,
                stacked[index],
                among,
                [row for row in rows if among.holds(row.key, row.focus)],
            )
            for index, measured in enumerate(self.plan.measures)
        )
        total = self.line(whole, color, stacked, False)
        if total.marks is not None:
            total = replace(
                total,
                marks=tuple(
                    None
                    if part is None
                    else sum(row.marks[index] or 0.0 for row in rows if row.marks)
                    for index, part in enumerate(total.marks)
                ),
            )
        return Rows(
            address=self.address,
            zone=self.catalogue.zone,
            window=self.plan.window,
            by=by,
            measures=measures,
            color=color,
            all=total,
            rows=tuple(rows if every else rows[:ROWS]),
            total_rows=len(rows),
            sort=sort,
        )

    def page(self, key: Value) -> str | None:
        """The path of the page in the app of the thing `key` is, where it
        is one that has one."""
        standing = self.standings.get(key)
        return None if standing is None else standing.page

    def marked(self, taken: _Taken) -> bool:
        """Whether every mark holds on the row."""
        return taken.judged and (not self.plan.marks or taken.held > 0)

    # ------------------------------------------------------------ what the statements give

    def scanned(self, statement: Scan, row: Any) -> None:
        """A row of the scan, by the By, or by the By and the color, rolled
        up into the By's row."""
        mapping = row._mapping
        taken = self.rows.setdefault(mapping["b"], _Taken())
        if statement.colored:
            key = mapping["c"]
            if "c_name" in mapping:
                self.names[key] = mapping["c_name"]
            for index in statement.splits:
                taken.by_color.setdefault(index, {})[key] = mapping[f"s{index}"]
        if "b_name" in mapping:
            taken.name = _most(taken.name, mapping["b_name"])
        if "b_at" in mapping:
            taken.at = _least(taken.at, mapping["b_at"])
        if "b_thread" in mapping:
            taken.thread = mapping["b_thread"]
        if "axis" in mapping:
            taken.axis = _least(taken.axis, mapping["axis"])
        if "focus" in mapping:
            taken.focus = taken.focus or bool(mapping["focus"])
        for index in statement.measures:
            taken.values[index] = _rolled(
                self.simples[index].answered.aggregate,
                taken.values.get(index),
                (mapping[f"v{index}"], mapping[f"n{index}"]),
            )
        for index in statement.kinds:
            figure = self.catalogue.figure(self.simples[index].measure.figure)
            assert figure.kinds is not None
            taken.kinds[index] = {
                kind: mapping[f"k{index}_{kind}"] for kind in figure.kinds
            }

    def itemised(self, statement: Items, row: Any, whole_only: bool = False) -> None:
        mapping = row._mapping
        whole = mapping["g"] == 1
        if whole_only and not whole:
            return
        taken = self.all if whole else self.rows.setdefault(mapping["b"], _Taken())
        for index in statement.measures:
            taken.values[index] = (mapping[f"v{index}"], mapping[f"n{index}"])

    def held(self, statement: Marked, row: Any) -> None:
        mapping = row._mapping
        key = mapping["b"]
        if key not in self.rows:
            return
        taken = self.rows[key]
        taken.held += mapping["n"]
        for index in statement.measures:
            taken.marked[index] = mapping[f"v{index}"]

    # ------------------------------------------------------------ the color

    def color(self, stacking: Sequence[int], whole: _Taken) -> Color | None:
        """The color with the values the measures `stacking` hold on the All
        row `whole`, each measure its index among the plan's."""
        key = self.plan.color
        if key is None:
            return None
        if key == TOKEN_KIND:
            kinds = self._kinds()
            totals = whole.kinds.get(stacking[0], {}) if stacking else {}
            return Color(
                TOKEN_KIND,
                TOKEN_KIND_LABEL,
                tuple(
                    ColorValue(kind, None, _number(totals.get(kind)))
                    for kind in (kinds if stacking else ())
                ),
            )
        dimension = self.catalogue.dimension(key)
        held = [
            {
                value: _number(amount) or 0.0
                for value, amount in whole.by_color.get(index, {}).items()
            }
            for index in stacking
        ]
        amounts = {value: held[0].get(value, 0.0) for each in held for value in each}
        ordered = sorted(
            amounts,
            key=lambda value: (
                *(-each.get(value, 0.0) for each in held),
                _order(value),
            ),
        )
        kept, rest = ordered[:COLORS], ordered[COLORS:]
        if len(rest) == 1:
            kept, rest = ordered, []
        values = [
            ColorValue(
                value,
                value_label(dimension, value, self.names.get(value)),
                amounts[value],
            )
            for value in kept
        ]
        if rest:
            values.append(
                ColorValue(
                    None,
                    f"{len(rest)} other values",
                    sum(amounts[value] for value in rest),
                    others=len(rest),
                )
            )
        return Color(dimension.key, dimension.label, tuple(values))

    def _kinds(self) -> tuple[str, ...]:
        return tuple(
            dict.fromkeys(
                kind
                for figure in self.catalogue.figures
                if figure.kinds is not None
                for kind in figure.kinds
            )
        )

    # ------------------------------------------------------------ the lines

    def line(
        self,
        taken: _Taken,
        color: Color | None,
        stacked: Sequence[bool],
        marked: bool,
    ) -> Line:
        values: list[float | None] = []
        counts: list[int] = []
        splits: list[tuple[float, ...] | None] = []
        marks: list[float | None] = []
        for measured, stacks_ in zip(self.plan.measures, stacked, strict=True):
            value, n = self.value(taken, measured)
            values.append(value)
            counts.append(n)
            splits.append(
                self.split(taken, measured, color) if stacks_ and color else None
            )
            marks.append(
                (
                    _number(taken.marked.get(self.simples.index(measured))) or 0.0
                    if marked
                    else 0.0
                )
                if isinstance(measured, Planned) and adds(measured, self.catalogue)
                else None
            )
        return Line(
            tuple(values),
            tuple(counts),
            tuple(splits) if color is not None else None,
            tuple(marks) if self.plan.marks else None,
        )

    def value(
        self, taken: _Taken, measured: Planned | PlannedRatio
    ) -> tuple[float | None, int]:
        if isinstance(measured, Planned):
            return self.simple(taken, measured)
        top, _ = self.simple(taken, measured.numerator)
        bottom, n = self.simple(taken, measured.denominator)
        if (
            top is None
            and n
            and measured.numerator.answered.aggregate in ("sum", COUNT)
        ):
            top = 0.0
        if top is None or not bottom:
            return None, n
        return top / bottom, n

    def simple(self, taken: _Taken, planned: Planned) -> tuple[float | None, int]:
        index = self.simples.index(planned)
        value, n = taken.values.get(index, (None, 0))
        if not n:
            return None, n
        if index in self.rolled and planned.answered.aggregate == "mean":
            value = value / n
        return _number(value), n

    def split(
        self, taken: _Taken, measured: Planned | PlannedRatio, color: Color
    ) -> tuple[float, ...]:
        assert isinstance(measured, Planned)
        index = self.simples.index(measured)
        if color.key == TOKEN_KIND:
            kinds = taken.kinds.get(index, {})
            return tuple(
                _number(kinds.get(str(value.key))) or 0.0 for value in color.values
            )
        cells = taken.by_color.get(index, {})
        named = {value.key for value in color.values if not value.others}
        return tuple(
            _number(
                sum(amount or 0 for key, amount in cells.items() if key not in named)
            )
            or 0.0
            if value.others
            else _number(cells.get(value.key)) or 0.0
            for value in color.values
        )

    def measure(
        self,
        index: int,
        measured: Planned | PlannedRatio,
        stacks_: bool,
        among: Peers,
        peers: Sequence[ByRow],
    ) -> Measure:
        baseline = among.baseline(
            [value for row in peers if (value := row.values[index]) is not None]
        )
        if isinstance(measured, PlannedRatio):
            numerator, denominator = measured.numerator, measured.denominator
            if isinstance(measured.measure, RatioKey):
                ratio = self.catalogue.ratio(measured.measure.key)
                label, format_ = ratio.label, ratio.format
            else:
                label = measured.measure.name
                format_ = ratio_format(
                    self.catalogue, numerator.answered, denominator.answered
                )
            stood = (
                numerator.answers
                and denominator.answers
                and (numerator.stand_in or denominator.stand_in) is not None
            )
            return Measure(
                key=measure_key(measured.measure),
                label=label,
                format=format_,
                aggregate=None,
                grain=None,
                stacks=False,
                refused=numerator.refused or denominator.refused,
                baseline=baseline,
                stand_in=StandIn(
                    measure_key(
                        WrittenRatio(label, numerator.answered, denominator.answered)
                    ),
                    label,
                )
                if stood
                else None,
            )
        figure = self.catalogue.figure(measured.measure.figure)
        answered = self.catalogue.figure(measured.answered.figure)
        return Measure(
            key=measure_key(measured.measure),
            label=figure.label,
            format=answered.format,
            aggregate=measured.measure.aggregate,
            grain=measured.grain,
            stacks=stacks_,
            refused=measured.refused,
            baseline=baseline,
            stand_in=None
            if measured.stand_in is None
            else StandIn(simple_key(measured.stand_in), answered.label),
        )


def value_label(dimension: Dimension, key: Value, name: str | None) -> str | None:
    """A value's label: its closed list's name, its name in the record, or
    the dimension's label of none; none where the key is its own."""
    if key is None:
        return dimension.null
    if dimension.values is not None:
        for value in dimension.values:
            if value.code == str(key):
                return value.name
    return name


def _number(value: Decimal | float | int | None) -> float | None:
    return None if value is None else float(value)


def _rolled(
    aggregate: str, rolled: tuple[Any, int] | None, part: tuple[Any, int]
) -> tuple[Any, int]:
    """A scanned measure's value and its items with one, `rolled` so far
    and `part` taken together: the largest of a largest value, the sum of
    any other, none taken as SQL's aggregates take it."""
    if rolled is None:
        return part
    (value, n), (more, m) = rolled, part
    if aggregate == "max":
        return _most(value, more), n + m
    return _added(value, more), n + m


def _added(one: Any, other: Any) -> Any:
    """The sum of two values, none where both are none."""
    if one is None:
        return other
    if other is None:
        return one
    return one + other


def _most(one: Any, other: Any) -> Any:
    """The larger of two values, none where both are none."""
    if one is None:
        return other
    if other is None:
        return one
    return max(one, other)


def _least(one: Any, other: Any) -> Any:
    """The smaller of two values, none where both are none."""
    if one is None:
        return other
    if other is None:
        return one
    return min(one, other)


def _order(value: Value) -> tuple[bool, str]:
    return (value is None, "" if value is None else str(value))


def _natural(words: str) -> tuple[str | int, ...]:
    """`words` to sort by, case folded, each run of digits read as its
    number, so that Call 2 comes before Call 10."""
    return tuple(
        int(part) if index % 2 else part
        for index, part in enumerate(re.split(r"(\d+)", words.casefold()))
    )


def _sorted(
    rows: list[ByRow],
    sort: Sort,
    measures: Sequence[Any],
    axes: dict[Value, Any],
) -> list[ByRow]:
    """The rows in `sort`, those with none in its column last, each tie by
    its key."""
    keys = [measure_key(measure) for measure in measures]
    if sort.column in OWN_COLUMNS:

        def column(row: ByRow) -> Any:
            if sort.column == "label":
                return _natural(row.label if row.label is not None else str(row.key))
            if sort.column == "n":
                return row.n[0] if row.n else None
            axis = axes.get(row.key)
            return axis if axis is not None else row.key
    else:
        at = keys.index(sort.column)

        def column(row: ByRow) -> Any:
            return row.values[at]

    ordered = sorted(rows, key=lambda row: _order(row.key))
    known = [row for row in ordered if column(row) is not None]
    unknown = [row for row in ordered if column(row) is None]
    known.sort(key=column, reverse=sort.direction == "desc")
    return known + unknown
