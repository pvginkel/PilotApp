"""The catalogue: what a view of the dashboard may name (F154.4), and how each
name reads Pilot's record (F154.3).

It is assembled, never written down (`assembly.assemble`): from Pilot's code
what is Pilot's own or the collector's fact, and from the record's rows the
vocabularies. Every entry is a row of one of the shapes here, whichever
source gave it, so a source that declares more adds rows and no shape.

- A **fact** is what a measure counts or sums: its `source` a table of the
  record or a union of a few, one row a thing that happened.
- A **join** reaches one table from a fact's row, many rows to one, so that a
  row is never lost or doubled. A **path** is an expression over one row: the
  fact's own columns (`Row[...]`) and the tables its joins reach (`Row.to`).
  A fact offers what every column its path reads is on.
- A **dimension** is what a view is By, filtered on and colored by: a part
  of the work, an attribute, a time, or a part along an order.
- A **figure** is a number of one fact's row; a view's measure is a figure
  under an aggregate at a grain. A **grain** is any part, or a fact's own row.
- A **ratio** is two measures, each as a view's state writes it.
- A **marker** is a kind of line a series draws where a dimension's value
  was first seen, or where a role's configuration changed as it ran.

From the stored configuration come the custom ratios, among the ratios, and
the quick filters, each offered where what it names reads.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any, Literal

from sqlalchemy import ColumnElement, FromClause, Select

Group = Literal["part", "attribute", "time", "order"]
RatioOrigin = Literal["workflow", "person"]
Format = Literal["usd", "tokens", "count", "seconds", "share"]
Within = Literal["sum", "max"]


class Unreachable(Exception):
    """A path read a column its fact's rows do not have."""

    def __init__(self, fact: str, column: str) -> None:
        super().__init__(f"The fact {fact} has no column {column}")
        self.fact = fact
        self.column = column


@dataclass(frozen=True)
class Fact:
    """What a measure counts or sums. `source` is its rows, with `at` the
    moment of each; `counts` the figure that counts them; `part` the part
    one row is, none where a row is no part of the work, and `shows` then
    the dimensions shown with one row."""

    key: str
    label: str
    one: str
    many: str
    source: FromClause
    counts: str
    part: str | None = None
    shows: tuple[str, ...] = ()


@dataclass(frozen=True)
class Join:
    """One table a fact's row reaches, many rows to one. `on` reads the row
    it starts from, and takes the joins before it by reading them."""

    key: str
    table: FromClause
    on: Callable[[Row], ColumnElement[bool]]


class Row:
    """One row of a fact as a path reads it. Reading a join's table takes the
    join, and the joins it starts from before it."""

    def __init__(self, fact: Fact, joins: Mapping[str, Join]) -> None:
        self.fact = fact
        self._joins = joins
        self._taken: dict[str, ColumnElement[bool]] = {}

    def __getitem__(self, column: str) -> ColumnElement[Any]:
        """A column of the fact's own row."""
        if column not in self.fact.source.c:
            raise Unreachable(self.fact.key, column)
        return self.fact.source.c[column]

    def to(self, key: str) -> FromClause:
        """The table the join `key` reaches from this row."""
        if key not in self._taken:
            on = self._joins[key].on(self)
            self._taken[key] = on
        return self._joins[key].table

    @property
    def taken(self) -> tuple[str, ...]:
        """The joins read so far, each after those it starts from."""
        return tuple(self._taken)

    def source(self) -> FromClause:
        """The fact's rows with the joins read so far, a row kept where a
        join reaches nothing."""
        source = self.fact.source
        for key, on in self._taken.items():
            source = source.outerjoin(self._joins[key].table, on)
        return source


Path = Callable[[Row], ColumnElement[Any]]

Naming = Callable[[ColumnElement[Any]], ColumnElement[Any]]
"""A value's name from its key alone, a sub-select on the values' own
tables: a statement reads it once a value, over the rows it has grouped, never
once a row of its fact (`statements_rows.with_names`)."""

Narrows = Callable[[Row, ColumnElement[Any]], ColumnElement[bool]]
"""A condition on a fact's own columns that every row of the values given,
one array, passes."""


@dataclass(frozen=True)
class Start:
    """Where each value of a part, or of a part along its order, starts by
    itself. `path` reads it from a row, none where the row's value has none;
    `key` and `at` are a value and its start on the values' own table, which
    an index on `at` reads latest first, `kept` the rows of that table that
    are the dimension's values; `whole` the facts on whose rows every value
    has a start, none for every fact."""

    path: Path
    key: ColumnElement[Any]
    at: ColumnElement[Any]
    kept: ColumnElement[bool] | None = None
    whole: tuple[str, ...] | None = None

    def whole_on(self, fact: str) -> bool:
        """Whether every value with rows of `fact` has a start."""
        return self.whole is None or fact in self.whole


@dataclass(frozen=True)
class Thing:
    """Where a part's things are, a view's focus and a data tool's `thing`,
    `<dimension>:<key>`: `key` a thing's key on their own table, `kept` the
    rows of that table that are the part's things; `ended` whether one has
    ended, and `role` its role where the part's things have one, which the
    peers of a thing share (`peers`); `page` the path of its page in the
    app, none where it has none.

    A thing is found by words (`search`): `name` its name, `at` when it
    began, `texts` what else holds the words it is found by, `card` its
    card and `number` its number, each found whole; `project` the project
    it is of, where its own table says, none where its Calls say.

    A thing that ended says when and how (`digest`): `ended_at` its end,
    `outcome` how it ended in words, none where its part says nothing of
    either; `round` its round among the things that repeat it, where its
    part counts them."""

    key: ColumnElement[Any]
    ended: ColumnElement[bool]
    name: ColumnElement[Any]
    at: ColumnElement[Any]
    kept: ColumnElement[bool] | None = None
    role: ColumnElement[Any] | None = None
    page: ColumnElement[Any] | None = None
    texts: tuple[ColumnElement[Any], ...] = ()
    card: ColumnElement[Any] | None = None
    number: ColumnElement[Any] | None = None
    project: ColumnElement[Any] | None = None
    ended_at: ColumnElement[Any] | None = None
    outcome: ColumnElement[Any] | None = None
    round: ColumnElement[Any] | None = None


@dataclass(frozen=True)
class Value:
    """One value of a dimension's closed list: a row of a vocabulary of the
    record, or a value Pilot's code declares. `line` says what it is and
    `position` is its place in its list, where its source gives them;
    `is_error` whether an event of the kind counts as an error, on an event
    kind alone."""

    code: str
    name: str
    line: str | None = None
    position: int | None = None
    is_error: bool | None = None


@dataclass(frozen=True)
class Dimension:
    """What a view is By, filtered on and colored by. `path` is its key over
    one row and `name` its label there, where the key is an id, or `naming`
    its label from the key, where no join of the row's holds it, and `named`
    then every value as `key` with its label as `name`, for a read that names
    them all; `null` the label of a row with none. `values` is its closed
    list, none where its values are open.

    A part has the nouns of one and of many, as a grain is named; `next` is
    the By a click on its row moves to and `next_null` the one from the row
    with none; `next_held` the one in place of `next` for a value that holds
    one of it in the view's time (`opens`). A time whose value is a span of it
    has as its `next` the finer grain a click on its point over time steps
    down to. An order dimension is a part along an axis: `base` the part,
    `axis` each member's place.
    """

    key: str
    label: str
    group: Group
    line: str
    path: Path
    name: Path | None = None
    naming: Naming | None = None
    named: Select[Any] | None = None
    null: str = "(None)"
    values: tuple[Value, ...] | None = None
    one: str | None = None
    many: str | None = None
    next: str | None = None
    next_null: str | None = None
    next_held: str | None = None
    base: str | None = None
    axis: Path | None = None
    figures: tuple[str, ...] = ()
    shows: tuple[str, ...] = ()
    """A part's alone: the figures an item of it carries and, on an item
    that is one row of a fact, the dimensions shown with it."""
    thing: Thing | None = None
    """A part's alone: where its things are, where a view is opened on one
    of its values, the piece of work a state's `f=` names."""
    unit: Literal["day", "quota_week"] | None = None
    """A time dimension's alone: the span of time one of its values is, a
    day in the zone or a quota week; none where its values come round
    again, as the weekday and the hour do, and no time falls on one."""
    at: Path | None = None
    """A part's alone: the instant one of its values is at, the same on
    every row of it, which its row of the By carries beside its name."""
    thread: Path | None = None
    """A part's alone: the conversation one of its values lies in, the same
    on every row of it, which its row of the By carries as it does `at`."""
    start: Start | None = None
    """A part's or an order's: where each of its values starts by itself, by
    which a series finds its values before its range, latest first; none
    where its values have no start of their own."""
    narrows: Narrows | None = None
    """A part's or an order's: a condition on the fact's own columns that
    every row of the values given passes, which PostgreSQL reads by an index
    where the path reads another table, so that a read narrowed to a few
    values reads only their rows."""

    @property
    def focus(self) -> bool:
        """Whether a view is opened on one of its values: a part with
        things."""
        return self.thing is not None


@dataclass(frozen=True)
class Figure:
    """A number of one row of its fact. `within` is how an item takes its
    rows together, their sum or their largest; `aggregate` the aggregate a
    measure of it takes where it names none. `kinds` is the figure split by
    Token Kind, a path each, on a figure that counts tokens; `stacks` whether
    a color may stack it. `stands_for` is the figure of another fact this one
    stands in for under a By that fact has not: a measure of that figure
    refused there is answered by one of this, as cost by kind stands in for
    cost By a kind of work."""

    key: str
    label: str
    fact: str
    line: str
    format: Format
    path: Path
    within: Within = "sum"
    aggregate: str = "sum"
    kinds: Mapping[str, Path] | None = None
    stacks: bool = True
    stands_for: str | None = None


@dataclass(frozen=True)
class Aggregate:
    """How a measure takes the items of its grain together."""

    key: str
    label: str
    line: str


@dataclass(frozen=True)
class Grain:
    """What a measure's items are: a part, or a fact's own row. `figures`
    are those an item of it carries, whichever facts they are of, and `shows`
    the dimensions shown with an item that is one row of a fact, a part among
    them where the items listed lie in several of its values."""

    key: str
    one: str
    many: str
    figures: tuple[str, ...]
    shows: tuple[str, ...]


@dataclass(frozen=True)
class Ratio:
    """Two measures, each as a view's state writes it (F155.4), the first
    over the second. A built-in one names nothing of a workflow and has no
    `origin`; a stored one's is the Origin of its row, and its `line` its
    note, where it has one."""

    key: str
    label: str
    line: str | None
    format: Format
    numerator: str
    denominator: str
    origin: RatioOrigin | None = None


@dataclass(frozen=True)
class QuickFilter:
    """A chip everyone turns on with a click, kept under a key: `condition`
    the chip as a view's state writes it, with no mark; `marks` whether it
    marks what the chip keeps rather than filters to it; `amount` the
    figure shown beside its count, none for none."""

    key: str
    label: str
    condition: str
    marks: bool = False
    amount: str | None = None
    note: str | None = None


@dataclass(frozen=True)
class Marker:
    """A kind of marker a series draws, under the view's scope: a line where
    a value of `dimension` was first seen, each value after the first; with
    no dimension, where a role's configuration changed as it ran (F154.4):
    a Work Unit's model and effort, those of its first Call on a main
    thread, other than those of the unit of the same role before it."""

    key: str
    label: str
    line: str
    dimension: str | None = None


@dataclass(frozen=True)
class TimeRange:
    """A time range a view's state names by a key: the last `count` of
    `unit`, the running one included, ending `back` of them before it; no
    unit, all time. A day is the zone's."""

    key: str
    label: str
    line: str
    unit: Literal["day", "quota_week"] | None = None
    count: int = 1
    back: int = 0


COUNT = "count"
"""The aggregate that counts a grain's items, which only a fact's counting
figure takes."""


@dataclass(frozen=True)
class Catalogue:
    """Everything a view may name, as one assembly gave it. `zone` is the
    zone the day, the weekday and the hour are derived in, and `sitting_gap`
    the gap that ends a sitting (DB decision 80.3)."""

    zone: str
    sitting_gap: timedelta
    facts: tuple[Fact, ...]
    joins: tuple[Join, ...]
    dimensions: tuple[Dimension, ...]
    figures: tuple[Figure, ...]
    aggregates: tuple[Aggregate, ...]
    ratios: tuple[Ratio, ...]
    ranges: tuple[TimeRange, ...]
    quick_filters: tuple[QuickFilter, ...] = ()
    markers: tuple[Marker, ...] = ()
    _joins: Mapping[str, Join] = field(init=False, repr=False, compare=False)
    _offered: Mapping[str, tuple[str, ...]] = field(
        init=False, repr=False, compare=False
    )

    def __post_init__(self) -> None:
        for kind, entries in (
            ("fact", self.facts),
            ("join", self.joins),
            ("dimension", self.dimensions),
            ("figure", self.figures),
            ("aggregate", self.aggregates),
            ("ratio", self.ratios),
            ("time range", self.ranges),
            ("quick filter", self.quick_filters),
            ("marker", self.markers),
        ):
            keys = [entry.key for entry in entries]
            twice = sorted({key for key in keys if keys.count(key) > 1})
            if twice:
                raise ValueError(f"The catalogue holds the {kind} {twice[0]} twice")
        object.__setattr__(self, "_joins", {join.key: join for join in self.joins})
        object.__setattr__(
            self,
            "_offered",
            {
                dimension.key: tuple(
                    fact.key for fact in self.facts if self._reads(fact, dimension)
                )
                for dimension in self.dimensions
            },
        )

    def _reads(self, fact: Fact, dimension: Dimension) -> bool:
        row = self.row(fact)
        try:
            for path in (
                dimension.path,
                dimension.name,
                dimension.axis,
                dimension.at,
                dimension.thread,
            ):
                if path is not None:
                    path(row)
        except Unreachable:
            return False
        return True

    def row(self, fact: Fact, *joins: Join) -> Row:
        """A row of `fact` for paths to read, each of `joins` in place of the
        catalogue's of its key."""
        return Row(fact, {**self._joins, **{join.key: join for join in joins}})

    def fact(self, key: str) -> Fact:
        return _one(self.facts, key)

    def dimension(self, key: str) -> Dimension:
        return _one(self.dimensions, key)

    def figure(self, key: str) -> Figure:
        return _one(self.figures, key)

    def ratio(self, key: str) -> Ratio:
        return _one(self.ratios, key)

    def offered(self, dimension: str) -> tuple[str, ...]:
        """The facts that offer the dimension, those whose rows every column
        its paths read is on, in the facts' order."""
        return self._offered[dimension]

    def aggregates_of(self, figure: Figure) -> tuple[str, ...]:
        """The aggregates a measure of the figure takes: every one on its
        fact's counting figure, every one but the count on another."""
        counts = self.fact(figure.fact).counts == figure.key
        return tuple(
            aggregate.key
            for aggregate in self.aggregates
            if counts or aggregate.key != COUNT
        )

    def grains_of(self, figure: Figure) -> tuple[str, ...]:
        """The grains a measure of the figure takes, in the grains' order:
        its fact's own row, and every part its fact offers."""
        fact = self.fact(figure.fact)
        return tuple(
            grain.key
            for grain in self.grains
            if grain.key == fact.key
            or (grain.key in self._offered and fact.key in self._offered[grain.key])
        )

    @property
    def grains(self) -> tuple[Grain, ...]:
        """Every part, and the own row of a fact whose row is no part."""
        parts = tuple(
            Grain(
                part.key,
                part.one or part.key,
                part.many or part.key,
                part.figures,
                part.shows,
            )
            for part in self.dimensions
            if part.group == "part"
        )
        own = tuple(
            Grain(fact.key, fact.one, fact.many, (), fact.shows)
            for fact in self.facts
            if fact.part is None
        )
        return parts + own


def _one[Entry: (Fact, Dimension, Figure, Ratio)](
    entries: tuple[Entry, ...], key: str
) -> Entry:
    for entry in entries:
        if entry.key == key:
            return entry
    raise KeyError(key)
