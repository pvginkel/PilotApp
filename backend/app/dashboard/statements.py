"""The statements of a view's rows (`architecture.md` Part 1, "What SQL does
and what the process does"), built from a plan.

The counts read, each one statement of one fact: **the attributes'
counts**, each dimension's count of values, none counting as one, by a
grouping of the rows on each, a grouping set apiece, the fact's own row
counted by its rows; **the quick filters' tally**, a column for each count
and amount a quick filter takes there, the rows it keeps or the items of its
grain among them, by a grouping set of the items apiece, and its figure
summed over those rows; and **a dimension's values**, each with the count of
its rows and its figure's sum, searched by their name or their key. None is
a distinct count, which PostgreSQL takes by a sort.

A condition on each item reads its figure over each item's rows of all
time, its own filters keeping them: on a fact's own rows the row's figure,
on a part the items whose figure, taken together as it says, passes. The
By's values a plan is narrowed to are one array, bound once whatever their
number.

A measure adds up where its figure stacks and its aggregate is a sum, or a
count of its fact's rows. It stacks where it adds up and the color is a
dimension its fact has, or the token kinds and the figure has them; it marks
where it adds up. Each row a measure reads carries its figure where the
measure's own filters keep the row, else none, so that every aggregate over
it ignores the row.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Any

from sqlalchemy import (
    ColumnElement,
    FromClause,
    Select,
    Text,
    and_,
    case,
    cast,
    exists,
    false,
    func,
    literal,
    not_,
    or_,
    select,
    true,
    tuple_,
)
from sqlalchemy.dialects.postgresql import ARRAY

from app.dashboard.assembly import EVENT_KIND
from app.dashboard.catalogue import COUNT, Catalogue, Dimension, Figure, Marker, Start
from app.dashboard.facts import CALL, OWN_THREAD
from app.dashboard.planner import Kept, Plan, Planned, Window, sides, written
from app.dashboard.state import TOKEN_KIND, Filter, OnItems, Value
from app.dashboard.statements_charts import Read
from app.dashboard.statements_items import ItemsLayer
from app.dashboard.statements_rows import (
    LENGTH,
    Columns,
    Items,
    Marked,
    Scan,
    _among,
    _in_window,
    _threaded,
    _within,
    with_names,
)
from app.models import Call, Launch

SCANNED = ("sum", COUNT, "max", "mean")
"""The aggregates the grouped scan takes over its fact's own rows, each
rolled up exactly from a finer grouping to a coarser one: a sum, a count and
a largest value as they are, a mean as its sum and its count."""


ATTRIBUTES_LENGTH = 2 * LENGTH
"""The bound of the attributes' counts, which carry a path for every
dimension a fact is the first to offer: some 15,000 characters for the Call
fact's under no chip, with six Work Unit Kinds declared."""


Statement = Scan | Items | Marked


@dataclass(frozen=True)
class Tally:
    """A column of a fact's tally of the quick filters: the rows `kept`
    keeps counted, or their items of `grain`, or `figure` summed over them."""

    kept: Kept
    grain: str | None = None
    figure: str | None = None


def scanned(planned: Planned) -> bool:
    """Whether the grouped scan answers the measure: an aggregate of
    `SCANNED` over its fact's own rows."""
    return planned.grain is None and planned.answered.aggregate in SCANNED


def adds(planned: Planned, catalogue: Catalogue) -> bool:
    """Whether the measure adds up over the rows: a sum, or a count of its
    fact's rows, of a figure that stacks, answered."""
    measure = planned.answered
    if not planned.answers or not catalogue.figure(measure.figure).stacks:
        return False
    return measure.aggregate == "sum" or (
        measure.aggregate == COUNT and planned.grain is None
    )


def stacks(planned: Planned, color: str | None, catalogue: Catalogue) -> bool:
    """Whether the measure splits by the color."""
    if color is None or not adds(planned, catalogue):
        return False
    if color == TOKEN_KIND:
        figure = catalogue.figure(planned.answered.figure)
        return figure.kinds is not None and planned.answered.aggregate == "sum"
    return planned.fact in catalogue.offered(color)


def statements(found: Plan, catalogue: Catalogue) -> tuple[Statement, ...]:
    """The statements of the plan's rows, the scans first, then the items',
    then the marks', each fact in the catalogue's order."""
    simples = found.simples
    viewed = {side.measure for measured in found.measures for side in sides(measured)}
    scans: list[Statement] = []
    items: list[Statement] = []
    marked: list[Statement] = []
    for fact in catalogue.facts:
        mine = [
            index
            for index, planned in enumerate(simples)
            if planned.fact == fact.key and planned.answers
        ]
        if not mine:
            continue
        shown = [index for index in mine if simples[index].measure in viewed]
        if found.marks and shown:
            marked.append(
                _Builder(found, catalogue, fact.key).marked(
                    [index for index in shown if adds(simples[index], catalogue)]
                )
            )
        scanning = [index for index in mine if scanned(simples[index])]
        split = [
            index for index in mine if stacks(simples[index], found.color, catalogue)
        ]
        scans.append(_Builder(found, catalogue, fact.key).scan(scanning, split))
        grains = dict.fromkeys(
            simples[index].grain for index in mine if index not in scanning
        )
        for grain in grains:
            answered = [
                index
                for index in mine
                if index not in scanning and simples[index].grain == grain
            ]
            items.append(_Builder(found, catalogue, fact.key).items(grain, answered))
    return (*scans, *items, *marked)


def described(found: Plan, catalogue: Catalogue) -> list[dict[str, Any]]:
    """Each statement as the file of states holds it: its fact, the part its
    items are, its groupings by the dimensions' keys, the joins it reads and
    each dimension it reads through another fact's conversations."""
    entries = []
    for statement in statements(found, catalogue):
        entry: dict[str, Any] = {"fact": statement.fact}
        if isinstance(statement, Marked):
            entry["marks"] = True
            groupings = [[found.by]]
        elif isinstance(statement, Scan):
            groupings = [
                [found.by, str(found.color)] if statement.colored else [found.by]
            ]
        else:
            if statement.grain is not None:
                entry["items"] = statement.grain
            groupings = [[found.by], []]
        entry["grouping"] = groupings
        entry["joins"] = list(statement.joins)
        if statement.through:
            entry["through"] = dict(statement.through)
        entries.append(entry)
    return entries


def read_described(read: Read) -> dict[str, Any]:
    """One of a presentation's reads as the file of states holds it: its
    fact, the joins it reads and each dimension it reads through another
    fact's conversations."""
    entry: dict[str, Any] = {"fact": read.fact, "joins": list(read.joins)}
    if read.through:
        entry["through"] = dict(read.through)
    return entry


class _Builder(ItemsLayer):
    """One statement's expressions over one row of its fact. The row's
    source is taken once every expression over it is built: it joins only
    what was read before it."""

    def kept(self, condition: Kept | Filter) -> ColumnElement[bool]:
        """Whether the row passes `condition`."""
        if isinstance(condition, OnItems):
            return self.each(condition)
        values = condition.values
        matched = self.holds(condition.dimension, lambda path: _matches(path, values))
        return not_(matched) if condition.negated else matched

    def each(self, chip: OnItems) -> ColumnElement[bool]:
        """Whether the row passes a condition on each item: its own figure,
        on its fact's own rows; else whether its item is among those that
        pass, on the item's part where the fact has it; else through the
        conversations of the rows that pass, among the figure's fact's rows
        in the window."""
        measure = chip.measure
        figure = self.catalogue.figure(measure.figure)
        home = _Builder(self.plan, self.catalogue, figure.fact)
        if measure.grain is None:
            if self.row.fact.key == figure.fact:
                matched = _past(
                    self.filtered(figure.path(self.row), measure.filters), chip
                )
            else:
                passing = _past(
                    home.filtered(figure.path(home.row), measure.filters), chip
                )
                matched = self.conversations(home, passing, written(chip))
            return not_(matched) if chip.negated else matched
        part = self.catalogue.dimension(measure.grain)
        item = part.path(home.row)
        value = _within(figure, home.filtered(figure.path(home.row), measure.filters))
        items = (
            select(item)
            .select_from(home.row.source())
            .where(item.is_not(None))
            .group_by(item)
            .having(_past(value, chip))
            .correlate(None)
        )
        if self.row.fact.key in self.catalogue.offered(part.key):
            matched = func.coalesce(part.path(self.row).in_(items), false())
        else:
            other = _Builder(self.plan, self.catalogue, figure.fact)
            matched = self.conversations(
                other, part.path(other.row).in_(items), written(chip)
            )
        return not_(matched) if chip.negated else matched

    def conversations(
        self, home: _Builder, passing: ColumnElement[bool], key: str
    ) -> ColumnElement[bool]:
        """Whether the row's conversation holds a row of `home`'s fact in
        the window that `passing` keeps; none where either fact's rows lie
        in no conversation."""
        if not (_threaded(self.row) and _threaded(home.row)):
            return false()
        self.through[key] = home.row.fact.key
        where = [
            home.row["transcript_id"].is_not(None),
            passing,
            _in_window(home.row["at"], self.plan.window),
        ]
        conversations = (
            select(home.row["transcript_id"])
            .select_from(home.row.source())
            .where(*where)
            .correlate(None)
        )
        return func.coalesce(self.row["transcript_id"].in_(conversations), false())

    def filtered(
        self,
        path: ColumnElement[Any],
        filters: Sequence[Filter],
        *also: ColumnElement[bool],
    ) -> ColumnElement[Any]:
        conditions = [*(self.kept(one) for one in filters), *also]
        if not conditions:
            return path
        return case((and_(*conditions), path))

    # ------------------------------------------------------------ the counts

    def attributes(self, keys: Sequence[str]) -> Read:
        """One row: for each of `keys`, `a<index>` its count of values among
        the rows; the fact's own part `n<index>`, its rows with one, and
        `z<index>`, whether any has none."""
        own = self.row.fact.part
        columns = [
            self.catalogue.dimension(key).path(self.row).label(f"a{index}")
            for index, key in enumerate(keys)
        ]
        where = self.scoped()
        rows = (
            select(*columns).select_from(self.row.source()).where(*where).subquery("r")
        )
        grouped = [index for index, key in enumerate(keys) if key != own]
        owned = [index for index, key in enumerate(keys) if key == own]
        inner: list[ColumnElement[Any]] = [
            func.grouping(rows.c[f"a{index}"]).label(f"g{index}") for index in grouped
        ]
        for index in owned:
            value = rows.c[f"a{index}"]
            inner += [
                func.count(value).label(f"n{index}"),
                func.bool_or(value.is_(None)).label(f"z{index}"),
            ]
        sets = [tuple_(rows.c[f"a{index}"]) for index in grouped]
        if owned:
            sets.append(tuple_())
        groups = (
            select(*inner)
            .select_from(rows)
            .group_by(func.grouping_sets(*sets))
            .subquery("g")
        )
        whole = and_(true(), *(groups.c[f"g{index}"] == 1 for index in grouped))
        outer: list[ColumnElement[Any]] = [
            func.count().filter(groups.c[f"g{index}"] == 0).label(f"a{index}")
            for index in grouped
        ]
        for index in owned:
            outer += [
                func.max(groups.c[f"n{index}"]).filter(whole).label(f"n{index}"),
                func.bool_or(groups.c[f"z{index}"]).filter(whole).label(f"z{index}"),
            ]
        return self.read(select(*outer).select_from(groups), ATTRIBUTES_LENGTH)

    def tallied(self, tallies: Sequence[Tally]) -> Read:
        """One row: for each tally, `t<index>` its count or its sum."""
        columns: list[ColumnElement[Any]] = []
        for index, tally in enumerate(tallies):
            kept = self.kept(tally.kept)
            if tally.figure is not None:
                path = self.catalogue.figure(tally.figure).path(self.row)
                columns.append(case((kept, path)).label(f"t{index}"))
            elif tally.grain is not None:
                item = self.catalogue.dimension(tally.grain).path(self.row)
                columns += [
                    kept.label(f"k{index}"),
                    case((kept, item)).label(f"t{index}"),
                ]
            else:
                columns.append(kept.label(f"t{index}"))
        where = self.scoped()
        rows = (
            select(*columns).select_from(self.row.source()).where(*where).subquery("r")
        )
        items = [
            index
            for index, tally in enumerate(tallies)
            if tally.figure is None and tally.grain is not None
        ]
        inner: list[ColumnElement[Any]] = []
        for index in items:
            inner += [
                func.grouping(rows.c[f"t{index}"]).label(f"g{index}"),
                rows.c[f"k{index}"],
                rows.c[f"t{index}"],
            ]
        for index, tally in enumerate(tallies):
            if index in items:
                continue
            value = rows.c[f"t{index}"]
            inner.append(
                (
                    func.sum(value)
                    if tally.figure is not None
                    else func.count().filter(value)
                ).label(f"t{index}")
            )
        sets = [
            tuple_(),
            *(tuple_(rows.c[f"k{index}"], rows.c[f"t{index}"]) for index in items),
        ]
        groups = (
            select(*inner)
            .select_from(rows)
            .group_by(func.grouping_sets(*sets))
            .subquery("g")
        )
        whole = and_(true(), *(groups.c[f"g{index}"] == 1 for index in items))
        outer = [
            (
                func.count().filter(groups.c[f"g{index}"] == 0, groups.c[f"k{index}"])
                if index in items
                else func.max(groups.c[f"t{index}"]).filter(whole)
            ).label(f"t{index}")
            for index in range(len(tallies))
        ]
        return self.read(select(*outer).select_from(groups))

    def valued(
        self,
        dimension: Dimension,
        figure: Figure | None,
        search: str | None,
        most: int | None,
    ) -> Read:
        """By each value of the dimension among the rows, `n` its rows and
        `v` its figure's sum, with its `name` where it has one; those whose
        name or key holds `search`, the case aside; in the order of their
        keys for a time, else the largest sum first, then the most rows;
        with the count of all as `total`, at most `most`."""
        columns: list[ColumnElement[Any]] = [dimension.path(self.row).label("k")]
        if dimension.name is not None:
            columns.append(dimension.name(self.row).label("name"))
        if figure is not None:
            columns.append(figure.path(self.row).label("v"))
        where = self.scoped()
        rows = (
            select(*columns).select_from(self.row.source()).where(*where).subquery("r")
        )
        grouped: list[ColumnElement[Any]] = [rows.c.k, func.count().label("n")]
        if "name" in rows.c:
            grouped.append(func.max(rows.c.name).label("name"))
        if "v" in rows.c:
            grouped.append(func.sum(rows.c.v).label("v"))
        statement = select(*grouped).group_by(rows.c.k)
        names = {"name": (dimension, "k")}

        def order(of: Columns) -> list[ColumnElement[Any]]:
            placed = of.k.asc().nulls_last()
            if dimension.group == "time":
                return [placed]
            costly = [of.v.desc().nulls_last()] if "v" in of else []
            return [*costly, of.n.desc(), placed]

        if search is None:
            values = statement.subquery("v")
        else:
            # Searched by their names, every value is named, over all time in
            # one read of all there are and over a window each by a read of
            # its own; else only the values answered are.
            searched = statement.subquery("s")
            source: FromClause = searched
            words: ColumnElement[str] = cast(searched.c.k, Text)
            if "name" in searched.c:
                words = func.concat(searched.c.name, " ", words)
            elif dimension.named is not None and self.plan.window is None:
                # Read once and hashed: the planner takes the values for some
                # two hundred, and would read a relation of its own again for
                # each.
                named = dimension.named.cte("named").prefix_with("MATERIALIZED")
                source = searched.outerjoin(named, named.c.key == searched.c.k)
                words = func.concat(named.c.name, " ", words)
            elif dimension.naming is not None:
                words = func.concat(dimension.naming(searched.c.k), " ", words)
            values = (
                select(*searched.c)
                .select_from(source)
                .where(func.strpos(func.lower(words), search.casefold()) > 0)
                .subquery("v")
            )
        return self.read(
            with_names(
                select(*values.c, func.count().over().label("total"))
                .order_by(*order(values.c))
                .limit(most),
                names,
                order,
            )
        )


def spans(found: Plan, catalogue: Catalogue, fact: str) -> Read:
    """By the By, the first and last moment of its rows of `fact` that the
    plan reads."""
    return _Builder(found, catalogue, fact).spans()


def waits(found: Plan, catalogue: Catalogue, fact: str, least: float) -> Read:
    """The rows of `fact` the plan reads that come `least` seconds or more
    after the one before them of their value of the By, each with that
    one's moment, by the By and in time order."""
    return _Builder(found, catalogue, fact).waits(least)


def runs(
    found: Plan,
    catalogue: Catalogue,
    fact: str,
    dimension: Dimension,
    least: float,
    first: float,
    room: int,
) -> Read:
    """By the By, the runs of the rows of `fact` the plan reads, in time
    order: each stretch of consecutive rows of one value of `dimension` and
    one thread with no gap of `least` seconds or more in it, from its first
    moment to the next run's first, or to its own last where such a gap or
    the lane's end follows it, with its rows, their cost and its value's
    name where the dimension has one.

    Where the runs are more than `room`, a lane's segments are read: each
    from a run that is the lane's first, comes after such a gap or lasts
    `first` seconds or more, to the next. A run of a segment but its first
    that costs nothing, or less than the runs before it in its segment, comes
    summed with the runs of that kind next to it, as one `filler` with the
    count of those it holds. Each value of `dimension` comes as a `value`,
    with its runs' rows and cost, their count, and its name."""
    return _Builder(found, catalogue, fact).runs(dimension, least, first, room)


def grouped(
    found: Plan,
    catalogue: Catalogue,
    fact: str,
    part: Dimension,
    figures: Sequence[Figure],
    most: int | None,
    keys: Sequence[Value] | None = None,
) -> Read:
    """By each item of `part` the plan reads of `fact`, or of those among
    `keys`, its first and last moment and each of `figures` taken together
    as it says, the earliest first, at most `most`."""
    return _Builder(found, catalogue, fact).grouped(part, figures, (), most, keys)


def own(
    found: Plan,
    catalogue: Catalogue,
    fact: str,
    figures: Sequence[Figure],
    shown: Sequence[Dimension],
    most: int,
) -> Read:
    """The rows of `fact` the plan reads, each an item of its own, the
    earliest first, at most `most`."""
    return _Builder(found, catalogue, fact).own(figures, shown, (), most)


def thread(
    found: Plan,
    catalogue: Catalogue,
    fact: str,
    figures: Sequence[Figure],
    shown: Sequence[Dimension],
    conversation: uuid.UUID,
    most: int,
) -> Read:
    """The rows of `fact` of one thread over all time with no chips, each
    an item of its own saying whether the plan's window and scope hold it,
    in their file's order, at most `most`."""
    builder = _Builder(replace(found, rows=None), catalogue, fact)
    return builder.own(
        figures,
        shown,
        [builder.row["transcript_id"] == conversation],
        most,
        scoped=False,
        order=("position", "call_id"),
    )


def names(
    catalogue: Catalogue, dimension: Dimension, keys: Sequence[Value]
) -> Select[Any]:
    """Each of `keys`, values of `dimension`, as `key` with its `name` by its
    key (`Dimension.naming`), read once a value."""
    row = catalogue.row(catalogue.fact(catalogue.offered(dimension.key)[0]))
    array = literal(list(keys), ARRAY(dimension.path(row).type))
    return with_names(
        select(func.unnest(array).label("key")), {"name": (dimension, "key")}
    ).execution_options(max_statement_length=LENGTH)


def thread_events(found: Plan, catalogue: Catalogue, conversation: uuid.UUID) -> Read:
    """The events of one thread over all time, on the first fact that has
    their kind, in time order."""
    fact = catalogue.offered(EVENT_KIND)[0]
    return _Builder(found, catalogue, fact).thread_events(conversation)


def happened(found: Plan, catalogue: Catalogue) -> Read:
    """The events the plan reads, of the first fact that has their kind, by
    the By and in time order."""
    fact = catalogue.offered(EVENT_KIND)[0]
    return _Builder(found, catalogue, fact).happened()


def bucketed(found: Plan, catalogue: Catalogue, planned: Planned, most: int) -> Read:
    """The items of the measure's grain in each of the By's values the plan
    reads, the latest first, at most `most`, each with the count of all as
    `total`."""
    return _Builder(found, catalogue, planned.fact).bucketed(planned, most)


def members_before(
    found: Plan,
    catalogue: Catalogue,
    fact: str,
    start: datetime,
    excluded: Sequence[Value],
    most: int,
    among: Sequence[Value] | None = None,
    startless: bool = False,
) -> Read:
    """The last `most` of the By's values with rows of `fact` whose place on
    the By's axis, `place`, is before `start`, `excluded` aside, under the
    plan's scope over all time, the latest first: among the values `among`
    where it names them, and those whose own start is none where
    `startless` holds."""
    plan = replace(found, window=None, rows=None if among is None else tuple(among))
    return _Builder(plan, catalogue, fact).members_before(
        start, excluded, most, startless
    )


def items_before(
    found: Plan,
    catalogue: Catalogue,
    planned: Planned,
    start: datetime,
    excluded: Sequence[Value],
    most: int,
    among: Sequence[Value] | None = None,
    startless: bool = False,
) -> Read:
    """The last `most` items of the measure's grain placed before `start`,
    `excluded` aside, each with its figure over all its rows, under the
    plan's scope over all time, the latest first: an item placed at its own
    start where its grain has one, else at its first moment, `place`; among
    the items `among` where it names them, and those whose own start is
    none where `startless` holds."""
    return _Builder(_all_time(found), catalogue, planned.fact).items_before(
        planned, start, excluded, most, among, startless
    )


def started_before(
    start: Start,
    instant: datetime,
    excluded: Sequence[Value],
    most: int,
    skipped: int,
) -> Select[Any]:
    """The values that start before `instant` by their own start, `excluded`
    aside, the latest first: `most` of them after the first `skipped`."""
    where: list[ColumnElement[bool]] = [start.at < instant]
    if start.kept is not None:
        where.append(start.kept)
    if excluded:
        where.append(not_(_among(start.key, excluded)))
    return (
        select(start.key)
        .where(*where)
        .order_by(start.at.desc(), start.key)
        .offset(skipped)
        .limit(most)
    )


def startless(start: Start) -> Select[Any]:
    """Whether a value has no start of its own."""
    where: list[ColumnElement[bool]] = [start.at.is_(None)]
    if start.kept is not None:
        where.append(start.kept)
    return select(exists().where(*where))


def holding(
    catalogue: Catalogue, window: Window, part: Dimension, values: Sequence[Value]
) -> Select[Any]:
    """Those of `values`, values of `part`, on whose Calls in the window a
    value of its `next_held` lies. It reads the Launches that carried out a
    unit and made a Call in the window: a Call's project and its Work Unit
    are its Launch's. Over all time each is asked for a Call of its by their
    index; over a window its Calls are read first, by their time, since a
    Launch that made none in it would be asked for every Call it made."""
    assert part.next_held is not None
    launch = Launch.__table__.alias("held_launch")
    call = Call.__table__.alias("held_call")
    held = select(launch).where(launch.c.work_unit_id.is_not(None))
    if window is None:
        held = held.where(exists().where(call.c.launch_id == launch.c.id))
    else:
        called = (
            select(call.c.launch_id)
            .where(_in_window(call.c.completed_at, window))
            .distinct()
            .subquery("held_called")
        )
        held = held.join(called, called.c.launch_id == launch.c.id)
    row = catalogue.row(
        replace(catalogue.fact(CALL.key), source=held.subquery("held")), OWN_THREAD
    )
    value = part.path(row)
    where = [
        _among(value, values),
        catalogue.dimension(part.next_held).path(row).is_not(None),
    ]
    return (
        select(value)
        .select_from(row.source())
        .where(*where)
        .distinct()
        .execution_options(max_statement_length=LENGTH)
    )


def roles(found: Plan, catalogue: Catalogue, fact: str) -> Read:
    """Each of the By's values the plan reads with the role its rows of
    `fact` share, none where they share none."""
    return _Builder(found, catalogue, fact).roles()


def markers(found: Plan, catalogue: Catalogue, kinds: Sequence[Marker]) -> Read:
    """Every marker of `kinds` in one statement on the Calls, under the
    plan's scope over all time, each row's `marker` its place in `kinds`:
    for a marker with a dimension, each value as `m` and that place, with
    its first moment `at`; for one with none, `marker` none, each change in
    a role's configuration as it ran, in the order of its moment, its
    unit's start, else its first Call's: a Work Unit with a role whose
    model and effort, those of its first Call on a main thread, differ from
    those of the unit of the same role before it, `model_before` and
    `effort_before`."""
    return _Builder(_all_time(found), catalogue, CALL.key).markers(kinds)


def counted(found: Plan, catalogue: Catalogue, kind: str, error: str) -> Read:
    """By the By and the dimension `kind`, the rows the plan reads of the
    first fact that offers it, and whether any is one `error` holds."""
    fact = catalogue.offered(kind)[0]
    return _Builder(found, catalogue, fact).counted(
        catalogue.dimension(kind), catalogue.dimension(error)
    )


def attributes(
    found: Plan, catalogue: Catalogue, fact: str, keys: Sequence[str]
) -> Read:
    """Each of the dimensions `keys`' count of values among the rows of
    `fact` the plan reads, none counting as one."""
    return _Builder(found, catalogue, fact).attributes(keys)


def tallied(
    found: Plan, catalogue: Catalogue, fact: str, tallies: Sequence[Tally]
) -> Read:
    """Each tally's count or sum among the rows of `fact` the plan reads."""
    return _Builder(found, catalogue, fact).tallied(tallies)


def valued(
    found: Plan,
    catalogue: Catalogue,
    dimension: Dimension,
    figure: Figure | None,
    search: str | None,
    most: int | None,
) -> Read:
    """The values of the dimension among the rows the plan reads of the
    first fact that offers it, each with its rows and `figure`'s sum, where
    `figure` is that fact's."""
    fact = catalogue.offered(dimension.key)[0]
    summed = figure if figure is not None and figure.fact == fact else None
    return _Builder(found, catalogue, fact).valued(dimension, summed, search, most)


def _all_time(found: Plan) -> Plan:
    return replace(found, window=None, rows=None)


def _past(value: ColumnElement[Any], chip: OnItems) -> ColumnElement[bool]:
    """Whether `value` is past the condition's number; none is not."""
    compared = {
        "gt": value > chip.number,
        "ge": value >= chip.number,
        "lt": value < chip.number,
        "le": value <= chip.number,
    }[chip.operator]
    return func.coalesce(compared, false())


def _matches(path: ColumnElement[Any], values: Sequence[Value]) -> ColumnElement[bool]:
    """Whether the path's value is among `values`, none among them matching
    a row with none."""
    known = [value for value in values if value is not None]
    matched = [
        *([path.in_(known)] if known else []),
        *([path.is_(None)] if len(known) < len(values) else []),
    ]
    return func.coalesce(or_(*matched), false())
