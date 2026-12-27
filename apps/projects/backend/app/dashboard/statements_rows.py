"""The statements' first layer: a row of one fact, what keeps it and a
measure's figure on it, and the statements of a view's rows built over it
(`statements._Builder`).

- **One grouped scan per fact** a measure is answered from, grouped once,
  at the finest grouping the view takes: by the By, or by the By and the
  color where a measure stacks. It gives each measure over the fact's own
  rows as a part the process rolls up, a sum, a count or a largest value,
  a mean as its sum and its count; the split of each measure that stacks;
  the By's name, its place on its order and whether a row holds the focus.
  The process rolls the coarser rows up from it: a row of the By from its
  rows by the color, and the All row from the rows of the By, those a
  threshold or the outlier rows' chip keeps where they keep fewer.
- **One statement per fact and grain** gives the measures whose items are a
  part coarser than the fact's rows: each item's figure by the By, taken
  together as the figure says, their sum or their largest; then, over those
  few rows, an item whole across the By's rows for the All row, and the
  aggregate across the items by the By and for the All row. A median or a
  P90 of the fact's own rows is a statement of the rows alone, by the By and
  for the All row in one grouping of two sets. Each is a hashed grouping,
  never a distinct count by sort. Where a threshold or the outlier rows'
  chip keeps fewer rows, these statements alone run again, narrowed to the
  rows kept, for their All row, which no sum of the kept rows gives.
- **One marks statement per fact** the view's measures read, where a chip
  marks: by the By, the rows the marks keep, their count and each marking
  measure's part.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from sqlalchemy import (
    ColumnElement,
    Double,
    Select,
    and_,
    any_,
    cast,
    false,
    func,
    literal,
    or_,
    select,
    true,
    tuple_,
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.sql.base import ReadOnlyColumnCollection

from app.dashboard.catalogue import COUNT, Catalogue, Dimension, Figure, Row
from app.dashboard.planner import Kept, Plan, Planned, Window
from app.dashboard.state import TOKEN_KIND, Filter, Value

PERCENTILES = {"median": 0.5, "p90": 0.9}

LENGTH = 24_000
"""The bound of a statement, which carries its fact's source as SQL text,
some 2,700 characters for the Call fact, and every measure's and filter's
expressions over it."""


type Columns = ReadOnlyColumnCollection[str, Any]
"""The columns of a sub-select, by their names."""


@dataclass(frozen=True)
class Scan:
    """A fact's grouped scan, by the By, and by the color too where
    `colored`. `measures` are the indexes, among the plan's simples, of those
    it answers, each as a part the process rolls up; `splits` of those it
    splits by the color, and `kinds` of those it splits by the token kinds."""

    fact: str
    select: Select[Any]
    joins: tuple[str, ...]
    through: tuple[tuple[str, str], ...]
    measures: tuple[int, ...]
    splits: tuple[int, ...]
    kinds: tuple[int, ...]
    colored: bool


@dataclass(frozen=True)
class Items:
    """A fact's measures over the items of `grain`, a part, none being the
    fact's own rows; `measures` the indexes of those it answers."""

    fact: str
    grain: str | None
    select: Select[Any]
    joins: tuple[str, ...]
    through: tuple[tuple[str, str], ...]
    measures: tuple[int, ...]


@dataclass(frozen=True)
class Marked:
    """A fact's rows the plan's marks keep, by the By: their count, and the
    part of each measure that marks, `measures` the indexes of those."""

    fact: str
    select: Select[Any]
    joins: tuple[str, ...]
    through: tuple[tuple[str, str], ...]
    measures: tuple[int, ...]


class RowsLayer:
    """Builds what keeps a statement's rows, and the statements of a view's rows."""

    kept: Callable[[Kept | Filter], ColumnElement[bool]]
    filtered: Callable[..., ColumnElement[Any]]

    def __init__(self, found: Plan, catalogue: Catalogue, fact: str) -> None:
        self.plan = found
        self.catalogue = catalogue
        self.row = catalogue.row(catalogue.fact(fact))
        self.through: dict[str, str] = {}

    # ------------------------------------------------------------ the rows read

    def scoped(self) -> list[ColumnElement[bool]]:
        """What keeps a row: the window, the scope, and the By's values the
        plan is narrowed to."""
        scoped = [
            _in_window(self.row["at"], self.plan.window),
            *(self.kept(condition) for condition in self.plan.scope),
        ]
        rows = self.plan.rows
        if rows is not None:
            scoped.append(self.holds(self.plan.by, lambda path: _among(path, rows)))
            scoped += self.narrowed(self.by(), rows)
        return scoped

    def narrowed(
        self, dimension: Dimension, values: Sequence[Value]
    ) -> list[ColumnElement[bool]]:
        """What `dimension.narrows` asks of the rows of `values`, where the
        fact has the dimension and none of `values` is none: a superset of
        their rows, which PostgreSQL reads by an index."""
        if (
            dimension.narrows is None
            or None in values
            or self.row.fact.key not in self.catalogue.offered(dimension.key)
        ):
            return []
        array = literal(list(values), ARRAY(dimension.path(self.row).type))
        return [dimension.narrows(self.row, array)]

    def holds(
        self, key: str, matching: Callable[[ColumnElement[Any]], ColumnElement[bool]]
    ) -> ColumnElement[bool]:
        """Whether the row's value of the dimension `key` passes `matching`:
        its own where the fact has it, else through the conversations of the
        first fact that has it, among that fact's rows in the window; none
        on a fact whose rows lie in no conversation."""
        dimension = self.catalogue.dimension(key)
        offered = self.catalogue.offered(key)
        if self.row.fact.key in offered:
            return matching(dimension.path(self.row))
        if not offered or not _threaded(self.row):
            return false()
        self.through[key] = offered[0]
        home = self.catalogue.row(self.catalogue.fact(offered[0]))
        where = [
            home["transcript_id"].is_not(None),
            matching(dimension.path(home)),
            _in_window(home["at"], self.plan.window),
        ]
        conversations = (
            select(home["transcript_id"])
            .select_from(home.source())
            .where(*where)
            .correlate(None)
        )
        return func.coalesce(self.row["transcript_id"].in_(conversations), false())

    def value(self, planned: Planned, *also: ColumnElement[bool]) -> ColumnElement[Any]:
        """The measure's figure on the row, none where its filters, or
        `also`, do not keep it."""
        measure = planned.answered
        figure = self.catalogue.figure(measure.figure)
        return self.filtered(figure.path(self.row), measure.filters, *also)

    def by(self) -> Dimension:
        return self.catalogue.dimension(self.plan.by)

    # ------------------------------------------------------------ the scan

    def scan(self, answered: Sequence[int], split: Sequence[int]) -> Scan:
        by = self.by()
        color = self.plan.color
        colored = color is not None and color != TOKEN_KIND and bool(split)
        columns = [
            *self.keyed(by, color if colored else None),
            *(
                self.value(self.plan.simples[index]).label(f"v{index}")
                for index in answered
            ),
            *self.split_figures(split),
        ]
        where = self.scoped()
        inner = (
            select(*columns).select_from(self.row.source()).where(*where).subquery("r")
        )
        grouped = [inner.c.b, *([inner.c.c] if colored else [])]
        outer = [
            *grouped,
            *_carried(inner.c),
            *self.parts(inner.c, answered),
            *self.split_parts(inner.c, split),
        ]
        names = {"b_name": (by, "b")}
        if colored:
            names["c_name"] = (self.catalogue.dimension(str(color)), "c")
        statement = with_names(
            select(*outer).select_from(inner).group_by(*grouped), names
        ).execution_options(max_statement_length=LENGTH)
        return Scan(
            fact=self.row.fact.key,
            select=statement,
            joins=self.row.taken,
            through=tuple(self.through.items()),
            measures=tuple(answered),
            splits=tuple(split),
            kinds=tuple(split) if color == TOKEN_KIND else (),
            colored=colored,
        )

    def keyed(self, by: Dimension, color: str | None) -> list[ColumnElement[Any]]:
        """What places a row the scan reads: its value of the By, and of
        `color` where one is given, each with its name where the dimension
        reads it off the row, the By's start, conversation and place on its
        order where it has them, and whether the row holds the focus where
        its fact has the focus's dimension."""
        columns: list[ColumnElement[Any]] = [by.path(self.row).label("b")]
        if color is not None:
            dimension = self.catalogue.dimension(color)
            columns.append(dimension.path(self.row).label("c"))
            if dimension.name is not None:
                columns.append(dimension.name(self.row).label("c_name"))
        if by.name is not None:
            columns.append(by.name(self.row).label("b_name"))
        if by.at is not None:
            columns.append(by.at(self.row).label("b_at"))
        if by.thread is not None:
            columns.append(by.thread(self.row).label("b_thread"))
        order = ordered(self.catalogue, by)
        if order is not None and order.axis is not None:
            columns.append(order.axis(self.row).label("axis"))
        focus = self.plan.focus
        if focus is not None and self.row.fact.key in self.catalogue.offered(
            focus.dimension
        ):
            columns.append(
                (
                    self.catalogue.dimension(focus.dimension).path(self.row)
                    == focus.key
                ).label("focus")
            )
        return columns

    def split_figures(self, split: Sequence[int]) -> list[ColumnElement[Any]]:
        """The figure on a row of each measure of `split`, those the color
        splits: one a token kind where the color is the token kinds, none on
        a row outside the measure's part."""
        columns: list[ColumnElement[Any]] = []
        for index in split:
            planned = self.plan.simples[index]
            also = (
                [self.grain_of(planned).is_not(None)]
                if planned.grain is not None
                else []
            )
            if self.plan.color == TOKEN_KIND:
                figure = self.catalogue.figure(planned.answered.figure)
                assert figure.kinds is not None
                for kind, path in figure.kinds.items():
                    columns.append(
                        self.filtered(
                            path(self.row), planned.answered.filters, *also
                        ).label(f"k{index}_{kind}")
                    )
            else:
                columns.append(self.value(planned, *also).label(f"s{index}"))
        return columns

    def parts(self, rows: Columns, answered: Sequence[int]) -> list[ColumnElement[Any]]:
        """Each measure of `answered` over a group of `rows`, as its part and
        the count of the rows it has a figure on."""
        parts: list[ColumnElement[Any]] = []
        for index in answered:
            value = rows[f"v{index}"]
            parts += [
                _part(self.plan.simples[index].answered.aggregate, value).label(
                    f"v{index}"
                ),
                func.count(value).label(f"n{index}"),
            ]
        return parts

    def split_parts(
        self, rows: Columns, split: Sequence[int]
    ) -> list[ColumnElement[Any]]:
        """Each measure of `split` over a group of `rows`, by the token kinds
        where they are the color."""
        parts: list[ColumnElement[Any]] = []
        for index in split:
            measure = self.plan.simples[index].answered
            if self.plan.color == TOKEN_KIND:
                figure = self.catalogue.figure(measure.figure)
                assert figure.kinds is not None
                parts += [
                    func.sum(rows[f"k{index}_{kind}"]).label(f"k{index}_{kind}")
                    for kind in figure.kinds
                ]
            else:
                value = rows[f"s{index}"]
                parts.append(
                    (
                        func.count(value)
                        if measure.aggregate == COUNT
                        else func.sum(value)
                    ).label(f"s{index}")
                )
        return parts

    def grain_of(self, planned: Planned) -> ColumnElement[Any]:
        assert planned.grain is not None
        return self.catalogue.dimension(planned.grain).path(self.row)

    # ------------------------------------------------------------ the items

    def items(self, grain: str | None, answered: Sequence[int]) -> Items:
        simples = self.plan.simples
        b = self.by().path(self.row).label("b")
        values = [self.value(simples[index]).label(f"v{index}") for index in answered]
        where = self.scoped()
        if grain is None:
            rows = (
                select(b, *values)
                .select_from(self.row.source())
                .where(*where)
                .subquery("r")
            )
            per_item = rows
            group: ColumnElement[Any] = func.grouping(rows.c.b)
            grouping = func.grouping_sets(tuple_(rows.c.b), tuple_())
        else:
            item = self.catalogue.dimension(grain).path(self.row).label("item")
            rows = (
                select(b, item, *values)
                .select_from(self.row.source())
                .where(*where, item.is_not(None))
                .subquery("r")
            )
            figures = [
                self.catalogue.figure(simples[index].answered.figure)
                for index in answered
            ]
            first = (
                select(
                    rows.c.b,
                    rows.c.item,
                    *(
                        _within(figure, rows.c[f"v{index}"]).label(f"v{index}")
                        for figure, index in zip(figures, answered, strict=True)
                    ),
                )
                .group_by(rows.c.b, rows.c.item)
                .subquery("f")
            )
            per_item = (
                select(
                    func.grouping(first.c.b).label("g"),
                    first.c.b,
                    first.c.item,
                    *(
                        _within(figure, first.c[f"v{index}"]).label(f"v{index}")
                        for figure, index in zip(figures, answered, strict=True)
                    ),
                )
                .group_by(
                    func.grouping_sets(
                        tuple_(first.c.b, first.c.item), tuple_(first.c.item)
                    )
                )
                .subquery("i")
            )
            group = per_item.c.g
            grouping = None
        columns: list[ColumnElement[Any]] = [group.label("g"), per_item.c.b]
        for index in answered:
            value = per_item.c[f"v{index}"]
            columns += [
                _across(simples[index].answered.aggregate, value).label(f"v{index}"),
                func.count(value).label(f"n{index}"),
            ]
        statement = select(*columns).select_from(per_item)
        statement = (
            statement.group_by(grouping)
            if grouping is not None
            else statement.group_by(per_item.c.g, per_item.c.b)
        )
        return Items(
            fact=self.row.fact.key,
            grain=grain,
            select=statement.execution_options(max_statement_length=LENGTH),
            joins=self.row.taken,
            through=tuple(self.through.items()),
            measures=tuple(answered),
        )

    # ------------------------------------------------------------ the marks

    def marked(self, marking: Sequence[int]) -> Marked:
        """By the By, the rows the scope and the marks keep, and the part of
        each measure of `marking` on them."""
        simples = self.plan.simples
        columns: list[ColumnElement[Any]] = [self.by().path(self.row).label("b")]
        for index in marking:
            planned = simples[index]
            also = (
                [self.grain_of(planned).is_not(None)]
                if planned.grain is not None
                else []
            )
            columns.append(self.value(planned, *also).label(f"v{index}"))
        where = [*self.scoped(), *(self.kept(mark) for mark in self.plan.marks)]
        inner = (
            select(*columns).select_from(self.row.source()).where(*where).subquery("r")
        )
        outer: list[ColumnElement[Any]] = [inner.c.b, func.count().label("n")]
        for index in marking:
            value = inner.c[f"v{index}"]
            outer.append(
                (
                    func.count(value)
                    if simples[index].answered.aggregate == COUNT
                    else func.sum(value)
                ).label(f"v{index}")
            )
        return Marked(
            fact=self.row.fact.key,
            select=select(*outer)
            .select_from(inner)
            .group_by(inner.c.b)
            .execution_options(max_statement_length=LENGTH),
            joins=self.row.taken,
            through=tuple(self.through.items()),
            measures=tuple(marking),
        )


def with_names(
    found: Select[Any],
    names: Mapping[str, tuple[Dimension, str]],
    order: Callable[[Columns], Sequence[ColumnElement[Any]]] = lambda _: (),
) -> Select[Any]:
    """`found`, whose rows are grouped or cut to those answered, with each of
    `names`, a dimension and the column of `found` that holds its value, the
    value's name where the dimension names it by its key (`naming`): read
    once a row of `found`, over it, so that no row it grouped pays for a name
    and a sub-select keeps no plan of it from going parallel. `order` is the
    order of the rows of `found`."""
    by_key = {
        name: (dimension.naming, key)
        for name, (dimension, key) in names.items()
        if dimension.naming is not None
    }
    if not by_key:
        return found
    rows = found.subquery("unnamed")
    return select(
        *rows.c,
        *(naming(rows.c[key]).label(name) for name, (naming, key) in by_key.items()),
    ).order_by(*order(rows.c))


def ordered(catalogue: Catalogue, by: Dimension) -> Dimension | None:
    """The order dimension the By lies along: itself where it is one, else
    the first along its part."""
    if by.group == "order":
        return by
    return next(
        (
            dimension
            for dimension in catalogue.dimensions
            if dimension.group == "order" and dimension.base == by.key
        ),
        None,
    )


def _carried(rows: Columns) -> list[ColumnElement[Any]]:
    """What a group of the scan's `rows` says beside its measures, of the
    columns they have: its names, the By's start, conversation and place on
    its order, and whether one of its rows holds the focus."""
    carried: list[ColumnElement[Any]] = []
    if "c_name" in rows:
        carried.append(func.max(rows.c_name).label("c_name"))
    if "b_name" in rows:
        carried.append(func.max(rows.b_name).label("b_name"))
    if "b_at" in rows:
        carried.append(func.min(rows.b_at).label("b_at"))
    if "b_thread" in rows:
        carried.append(func.any_value(rows.b_thread).label("b_thread"))
    if "axis" in rows:
        carried.append(func.min(rows.axis).label("axis"))
    if "focus" in rows:
        carried.append(func.bool_or(rows.focus).label("focus"))
    return carried


def _within(figure: Figure, value: ColumnElement[Any]) -> ColumnElement[Any]:
    """An item's figure, its rows' taken together as the figure says."""
    return func.max(value) if figure.within == "max" else func.sum(value)


def _threaded(row: Row) -> bool:
    """Whether the fact's rows lie in a conversation, which a filter on a
    dimension of another fact falls through."""
    return "transcript_id" in row.fact.source.c


def _in_window(at: ColumnElement[Any], window: Window) -> ColumnElement[bool]:
    """Whether the instant `at` lies in the window."""
    if window is None:
        return true()
    spans = []
    for start, end in window:
        bounds = [
            *([at >= start] if start is not None else []),
            *([at < end] if end is not None else []),
        ]
        spans.append(and_(*bounds) if bounds else true())
    return or_(*spans) if spans else false()


def _among(path: ColumnElement[Any], values: Sequence[Value]) -> ColumnElement[bool]:
    """Whether the path's value is among `values`, bound as one array of the
    path's type, none among them matching a row with none."""
    known = [value for value in values if value is not None]
    matched = [
        *([path == any_(literal(known, ARRAY(path.type)))] if known else []),
        *([path.is_(None)] if len(known) < len(values) else []),
    ]
    return func.coalesce(or_(*matched), false()) if matched else false()


def _part(aggregate: str, value: ColumnElement[Any]) -> ColumnElement[Any]:
    """A scanned measure's part of its group, which rolls up: its largest
    value, its count, else its sum, a mean's divided by its count in the
    process."""
    if aggregate == "max":
        return func.max(value)
    if aggregate == COUNT:
        return func.count(value)
    return func.sum(value)


def _across(aggregate: str, value: ColumnElement[Any]) -> ColumnElement[Any]:
    if aggregate in PERCENTILES:
        return func.percentile_cont(PERCENTILES[aggregate]).within_group(
            cast(value, Double)
        )
    if aggregate == "mean":
        return func.avg(value)
    return _part(aggregate, value)
