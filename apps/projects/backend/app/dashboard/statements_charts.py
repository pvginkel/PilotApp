"""The statements' second layer: a series' reads and the lanes'
(`statements._Builder`).

A series reads more, each a statement of one fact (`Read`):

- **a bucket's items**, for a measure drawn as its items' dots: by the By
  and the item, each item's figure there, its first moment, its name and
  the role its rows share, where they share one, the latest first, by the
  By's values on their axis, then by the items' first moments; at most a
  number of them, each with the count of all;
- **the points' roles**: by the By, the role its rows share, where they
  share one;
- **the members before the range**, in order: the last of the By's values
  whose place on the axis is before the window, under the scope over all
  time; and **the items before the range** of a measure drawn as its items'
  dots, the last placed before the window, each item's figure over all its
  rows. A value whose part has a start of its own is placed at it and found
  by it: a few at a time, the latest first, by the index on its start, and
  then read among those alone (`started_before`), the rows of a few values
  narrowed by a condition on the fact's own columns, which PostgreSQL reads
  by an index; a value with none, among the rows of the values with none;
- **the markers**, one statement on the Calls under the scope over all
  time, which reads them once: the rows grouped first by Launch, thread,
  model and effort, each group's first moment; then, over those few rows
  with their Launch's versions, unit and thread, by a grouping set apiece,
  each dimension's values with their first moment, and each Work Unit with
  a role at its start, else its first Call's, its model and effort those of
  its first Call on a main thread, where they differ from those of the unit
  of the same role before it, by a window's lag;
- **the events by bucket**: by the By and the event's kind, their count and
  whether the kind counts as an error.

The lanes read, each a statement of one fact: **the spans**, by the By its
rows' first and last moment; **the waits**, each row that comes a gap or
more after the one before it of its value of the By, with that one's moment,
a window's lag; **the runs**, by the By the stretches of consecutive rows of
one value of a dimension and one thread with no such gap in them, each from
its first moment to the next one's first, or to its own last where a gap or
the lane's end follows it, with its rows and their cost, a window's lag and
a running count of where one opens; past the lanes' bound read at the
merge's first resolution, the runs that no merge keeps apart from the run
before them nor gives their value and thread summed, and each value's runs'
cost beside them; and **the events**, by the By in time order, each with its
detail.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    ColumnElement,
    Select,
    and_,
    case,
    cast,
    false,
    func,
    literal,
    not_,
    null,
    or_,
    select,
    tuple_,
    union_all,
)
from sqlalchemy.sql.functions import FunctionElement

from app.dashboard.catalogue import Dimension, Marker
from app.dashboard.dimensions import ROLE
from app.dashboard.facts import DETAIL, launched
from app.dashboard.planner import Planned
from app.dashboard.state import Value
from app.dashboard.statements_rows import (
    LENGTH,
    Columns,
    RowsLayer,
    _among,
    _within,
    ordered,
    with_names,
)


@dataclass(frozen=True)
class Read:
    """One of a series' statements: its fact, the joins it reads and each
    dimension it reads through another fact's conversations."""

    fact: str
    select: Select[Any]
    joins: tuple[str, ...]
    through: tuple[tuple[str, str], ...]


class ChartsLayer(RowsLayer):
    """Builds a series' reads and the lanes'. Each reads its scope before the
    row's `source()`, which holds the joins read by then alone: a table that
    the scope alone reads would else be crossed with every row."""

    # ------------------------------------------------------------ a series'

    def read(
        self,
        statement: Select[Any],
        length: int = LENGTH,
        joins: tuple[str, ...] | None = None,
    ) -> Read:
        return Read(
            fact=self.row.fact.key,
            select=statement.execution_options(max_statement_length=length),
            joins=self.row.taken if joins is None else joins,
            through=tuple(self.through.items()),
        )

    def place(self) -> ColumnElement[Any]:
        """The row's By's place on its axis: its order's, else its own."""
        by = self.by()
        order = ordered(self.catalogue, by)
        if order is not None and order.axis is not None:
            return order.axis(self.row)
        return by.path(self.row)

    def bucketed(self, planned: Planned, most: int) -> Read:
        assert planned.grain is not None
        part = self.catalogue.dimension(planned.grain)
        b = self.by().path(self.row)
        item = part.path(self.row)
        columns: list[ColumnElement[Any]] = [
            b.label("b"),
            item.label("item"),
            self.value(planned).label("v"),
            self.row["at"].label("at"),
            self.place().label("place"),
        ]
        if part.name is not None:
            columns.append(part.name(self.row).label("name"))
        if self.row.fact.key in self.catalogue.offered(ROLE):
            columns.append(self.catalogue.dimension(ROLE).path(self.row).label("role"))
        where = [*self.scoped(), b.is_not(None), item.is_not(None)]
        rows = (
            select(*columns).select_from(self.row.source()).where(*where).subquery("r")
        )
        value = _within(self.catalogue.figure(planned.answered.figure), rows.c.v)
        grouped: list[ColumnElement[Any]] = [
            rows.c.b,
            rows.c.item,
            value.label("v"),
            func.min(rows.c.at).label("at"),
            func.min(func.min(rows.c.place)).over(partition_by=rows.c.b).label("place"),
        ]
        if "name" in rows.c:
            grouped.append(func.max(rows.c.name).label("name"))
        if "role" in rows.c:
            grouped.append(_shared(rows.c.role).label("role"))
        items = (
            select(*grouped)
            .group_by(rows.c.b, rows.c.item)
            .having(value.is_not(None))
            .subquery("i")
        )

        def order(of: Columns) -> tuple[ColumnElement[Any], ...]:
            return of.place.desc(), of.b.desc(), of.at.desc(), of.item.desc()

        return self.read(
            with_names(
                select(*items.c, func.count().over().label("total"))
                .order_by(*order(items.c))
                .limit(most),
                {"name": (part, "item")},
                order,
            )
        )

    def members_before(
        self,
        start: datetime,
        excluded: Sequence[Value],
        most: int,
        startless: bool,
    ) -> Read:
        by = self.by()
        b = by.path(self.row)
        where = [*self.scoped(), b.is_not(None)]
        if excluded:
            where.append(not_(_among(b, excluded)))
        if startless:
            assert by.start is not None
            where.append(by.start.path(self.row).is_(None))
        rows = (
            select(b.label("b"), self.place().label("place"))
            .select_from(self.row.source())
            .where(*where)
            .subquery("r")
        )
        place = func.min(rows.c.place)
        return self.read(
            select(rows.c.b, place.label("place"))
            .group_by(rows.c.b)
            .having(place < start)
            .order_by(place.desc(), rows.c.b)
            .limit(most)
        )

    def items_before(
        self,
        planned: Planned,
        start: datetime,
        excluded: Sequence[Value],
        most: int,
        among: Sequence[Value] | None,
        startless: bool,
    ) -> Read:
        assert planned.grain is not None
        grain = self.catalogue.dimension(planned.grain)
        item = grain.path(self.row)
        where = [*self.scoped(), item.is_not(None)]
        if excluded:
            where.append(not_(_among(item, excluded)))
        if among is not None:
            where += [_among(item, among), *self.narrowed(grain, among)]
        place = self.row["at"]
        if grain.start is not None:
            own = grain.start.path(self.row)
            place = func.coalesce(own, place)
            if startless:
                where.append(own.is_(None))
        rows = (
            select(
                item.label("item"),
                self.value(planned).label("v"),
                place.label("place"),
            )
            .select_from(self.row.source())
            .where(*where)
            .subquery("r")
        )
        value = _within(self.catalogue.figure(planned.answered.figure), rows.c.v)
        first = func.min(rows.c.place)
        return self.read(
            select(rows.c.item, value.label("v"), first.label("place"))
            .group_by(rows.c.item)
            .having(and_(first < start, value.is_not(None)))
            .order_by(first.desc(), rows.c.item)
            .limit(most)
        )

    def roles(self) -> Read:
        b = self.by().path(self.row)
        role = self.catalogue.dimension(ROLE).path(self.row)
        where = [*self.scoped(), b.is_not(None)]
        rows = (
            select(b.label("b"), role.label("role"))
            .select_from(self.row.source())
            .where(*where)
            .subquery("r")
        )
        return self.read(
            select(rows.c.b, _shared(rows.c.role).label("role")).group_by(rows.c.b)
        )

    def markers(self, markers: Sequence[Marker]) -> Read:
        names = ("launch_id", "transcript_id", "model_code", "effort")
        held = [self.row[name] for name in names]
        where = [*self.scoped(), self.row["launch_id"].is_not(None)]
        firsts = (
            select(
                *(column.label(name) for column, name in zip(held, names, strict=True)),
                func.min(self.row["at"]).label("at"),
            )
            .select_from(self.row.source())
            .where(*where)
            .group_by(*held)
            .subquery("g")
        )
        row = self.catalogue.row(
            replace(self.row.fact, source=launched(firsts, "by_launch"))
        )
        role = self.catalogue.dimension(ROLE).path(row)
        values = {
            index: self.catalogue.dimension(marker.dimension).path(row)
            for index, marker in enumerate(markers)
            if marker.dimension is not None
        }
        shifts = any(marker.dimension is None for marker in markers)
        columns = [value.label(f"m{index}") for index, value in values.items()]
        kept: list[ColumnElement[bool]] = [
            value.is_not(None) for value in values.values()
        ]
        if shifts:
            model = row["model_code"]
            ran = and_(
                role.is_not(None),
                model.is_not(None),
                row.to("thread").c.agent_id.is_(None),
            )
            columns += [
                case((ran, value)).label(name)
                for name, value in (
                    ("unit", row["work_unit_id"]),
                    ("role", role),
                    ("model", model),
                    ("effort", row["effort"]),
                    ("started", row.to("unit").c.started_at),
                )
            ]
            kept.append(ran)
        rows = (
            select(*columns, row["at"].label("at"))
            .select_from(row.source())
            .where(or_(*kept))
            .subquery("r")
        )
        flagged = [rows.c[f"m{index}"] for index in values]
        if shifts:
            flagged.append(rows.c.unit)
        flag = func.grouping(*flagged)
        every = (1 << len(flagged)) - 1
        alone = {
            index: every - (1 << (len(flagged) - 1 - place))
            for place, index in enumerate(values)
        }
        first = func.min(rows.c.at)
        sets = [tuple_(rows.c[f"m{index}"]) for index in values]
        held_sets = [
            and_(flag == alone[index], rows.c[f"m{index}"].is_not(None))
            for index in values
        ]
        moment: ColumnElement[Any] = first
        unit = (rows.c.unit, rows.c.role, rows.c.model, rows.c.effort)
        if shifts:
            sets.append(tuple_(*unit))
            held_sets.append(and_(flag == every - 1, rows.c.unit.is_not(None)))
            moment = case(
                (flag == every - 1, func.coalesce(func.max(rows.c.started), first)),
                else_=first,
            )
        marker = (
            case({bits: index for index, bits in alone.items()}, value=flag)
            if alone
            else null()
        )
        found = (
            select(
                marker.label("marker"),
                *(rows.c[f"m{index}"] for index in values),
                *(unit if shifts else ()),
                moment.label("at"),
                first.label("first"),
            )
            .group_by(func.grouping_sets(*sets))
            .having(or_(*held_sets))
            .subquery("s")
        )
        joins = tuple(dict.fromkeys((*self.row.taken, *row.taken)))
        if not shifts:
            return self.read(select(*found.c).order_by(found.c.at), joins=joins)
        ranked = select(
            *found.c,
            func.row_number()
            .over(
                partition_by=(found.c.marker, found.c.unit),
                order_by=(found.c.first, found.c.model, found.c.effort),
            )
            .label("n"),
        ).subquery("f")
        order = (ranked.c.at, ranked.c.unit)
        among = (ranked.c.marker, ranked.c.role)
        followed = (
            select(
                *(column for column in ranked.c if column.name not in ("n", "first")),
                func.lag(ranked.c.model)
                .over(partition_by=among, order_by=order)
                .label("model_before"),
                func.lag(ranked.c.effort)
                .over(partition_by=among, order_by=order)
                .label("effort_before"),
            )
            .where(or_(ranked.c.marker.is_not(None), ranked.c.n == 1))
            .subquery("c")
        )
        return self.read(
            select(*(column for column in followed.c if column.name != "unit"))
            .where(
                or_(
                    followed.c.marker.is_not(None),
                    and_(
                        followed.c.model_before.is_not(None),
                        or_(
                            followed.c.model.is_distinct_from(followed.c.model_before),
                            followed.c.effort.is_distinct_from(
                                followed.c.effort_before
                            ),
                        ),
                    ),
                )
            )
            .order_by(followed.c.at, followed.c.role),
            joins=joins,
        )

    def counted(self, kind: Dimension, error: Dimension) -> Read:
        columns = [
            self.by().path(self.row).label("b"),
            kind.path(self.row).label("kind"),
            error.path(self.row).label("error"),
        ]
        where = self.scoped()
        rows = (
            select(*columns).select_from(self.row.source()).where(*where).subquery("r")
        )
        return self.read(
            select(
                rows.c.b,
                rows.c.kind,
                func.max(rows.c.error).label("error"),
                func.count().label("n"),
            ).group_by(rows.c.b, rows.c.kind)
        )

    # ------------------------------------------------------------ the lanes'

    def spans(self) -> Read:
        b = self.by().path(self.row)
        at = self.row["at"]
        where = self.scoped()
        rows = (
            select(b.label("b"), at.label("at"))
            .select_from(self.row.source())
            .where(*where)
            .subquery("r")
        )
        return self.read(
            select(
                rows.c.b,
                func.min(rows.c.at).label("first"),
                func.max(rows.c.at).label("last"),
            ).group_by(rows.c.b)
        )

    def waits(self, least: float) -> Read:
        b = self.by().path(self.row)
        at, call = self.row["at"], self.row["call_id"]
        where = self.scoped()
        rows = (
            select(
                b.label("b"),
                self.row["transcript_id"].label("transcript_id"),
                call.label("call_id"),
                at.label("at"),
                self.row["past_ttl"].label("past_ttl"),
                self.row["waited_seconds"].label("waited_seconds"),
                func.lag(at).over(partition_by=b, order_by=(at, call)).label("since"),
            )
            .select_from(self.row.source())
            .where(*where)
            .subquery("r")
        )
        gap = func.extract("epoch", rows.c.at - rows.c.since)
        return self.read(
            select(*rows.c)
            .where(gap >= least)
            .order_by(rows.c.b, rows.c.at, rows.c.call_id)
        )

    def runs(self, dimension: Dimension, least: float, first: float, room: int) -> Read:
        columns = [
            self.by().path(self.row).label("b"),
            dimension.path(self.row).label("v"),
            self.row["transcript_id"].label("transcript_id"),
            self.row["at"].label("at"),
            self.row["call_id"].label("call_id"),
            self.row["cost"].label("cost"),
        ]
        if dimension.name is not None:
            columns.append(dimension.name(self.row).label("name"))
        where = self.scoped()
        rows = (
            select(*columns).select_from(self.row.source()).where(*where).subquery("r")
        )
        r = rows.c

        def over(value: FunctionElement[Any]) -> ColumnElement[Any]:
            return value.over(partition_by=r.b, order_by=(r.at, r.call_id))

        lagged = select(
            *r,
            over(func.lag(r.at)).label("since"),
            over(func.lag(r.v)).label("was"),
            over(func.lag(r.transcript_id)).label("thread_was"),
            # The running count orders by this, so that it takes the rows in
            # the order the lags did, ties between them included.
            over(func.row_number()).label("i"),
        ).subquery("l")
        lag = lagged.c
        waited = func.coalesce(
            func.extract("epoch", lag.at - lag.since) >= least, false()
        )
        opens = or_(
            lag.since.is_(None),
            waited,
            lag.v.is_distinct_from(lag.was),
            lag.transcript_id.is_distinct_from(lag.thread_was),
        )
        named = "name" in lag

        def rowed(value: FunctionElement[Any]) -> ColumnElement[Any]:
            return value.over(partition_by=lag.b, order_by=lag.i, rows=(None, 0))

        numbered = select(
            *(lag[name] for name in ("b", "v", "transcript_id", "at", "cost")),
            *([lag.name] if named else []),
            waited.label("waited"),
            rowed(func.sum(case((opens, 1), else_=0))).label("run"),
            rowed(func.lead(lag.at)).label("next"),
            rowed(func.lead(waited)).label("next_waited"),
            rowed(func.sum(func.coalesce(lag.cost, 0))).label("through"),
        ).subquery("n")
        n = numbered.c
        grouped = (
            select(
                n.b,
                n.run,
                n.v,
                n.transcript_id,
                func.min(n.at).label("first"),
                # Each row's next moment, its own where a gap follows it: the
                # run's last row's is the next run's first, or its own.
                func.coalesce(
                    func.max(case((n.next_waited, n.at), else_=n.next)),
                    func.max(n.at),
                ).label("ends_at"),
                func.count().label("n"),
                func.sum(n.cost).label("cost"),
                func.bool_or(n.waited).label("waited"),
                # The cost of the lane's rows before the run's first.
                func.min(n.through - func.coalesce(n.cost, 0)).label("spent"),
                *([func.max(n.name).label("name")] if named else []),
            )
            .group_by(n.b, n.run, n.v, n.transcript_id)
            .subquery("g")
        )
        g = grouped.c

        def along(runs: Any, value: FunctionElement[Any]) -> ColumnElement[Any]:
            return value.over(partition_by=runs.b, order_by=runs.run)

        opens_segment = or_(
            g.run == 1,
            g.waited,
            func.extract("epoch", g.ends_at - g.first) >= first,
        )
        segmented = select(
            *g,
            opens_segment.label("opens"),
            # A run's cost is never negative, so the latest opening's spent
            # is the largest so far.
            along(g, func.max(case((opens_segment, g.spent)))).label("since"),
        ).subquery("s")
        s = segmented.c
        cost = func.coalesce(s.cost, 0)
        passes = or_(s.opens, and_(cost > 0, cost >= s.spent - s.since))
        kept = select(
            *(
                s[name]
                for name in ("b", "run", "v", "transcript_id", "first", "ends_at")
            ),
            s.n,
            s.cost,
            *([s.name] if named else []),
            passes.label("passes"),
            along(s, func.sum(case((passes, 1), else_=0))).label("held"),
        ).cte("k")
        k = kept.c
        whole = select((func.count() <= room).label("every")).select_from(kept).cte("w")
        every = select(whole.c.every).scalar_subquery()
        answered = union_all(
            select(
                literal("run").label("kind"),
                k.b,
                k.run.label("at"),
                k.v,
                k.transcript_id,
                k.first.label("starts_at"),
                k.ends_at,
                k.n,
                k.cost,
                literal(1).label("runs"),
                *([k.name] if named else []),
            ).where(or_(k.passes, every)),
            select(
                literal("filler"),
                k.b,
                func.min(k.run),
                null(),
                null(),
                func.min(k.first),
                func.max(k.ends_at),
                cast(func.sum(k.n), BigInteger),
                func.sum(k.cost),
                func.count(),
                *([null()] if named else []),
            )
            .where(not_(k.passes), not_(every))
            .group_by(k.b, k.held),
            select(
                literal("value"),
                null(),
                null(),
                k.v,
                null(),
                null(),
                null(),
                cast(func.sum(k.n), BigInteger),
                func.sum(k.cost),
                func.count(),
                *([func.max(k.name)] if named else []),
            ).group_by(k.v),
        ).subquery("a")
        a = answered.c
        told = list(a)
        if dimension.naming is not None:
            told.append(case((a.kind == "value", dimension.naming(a.v))).label("name"))
        return self.read(select(*told).order_by(a.b, a.at))

    def happened(self) -> Read:
        """The events of the lanes, each with its detail and the cost of
        the Call it is held on."""
        b = self.by().path(self.row)
        columns = [
            b.label("b"),
            *(
                self.row[name].label(name)
                for name in (
                    "at",
                    "kind_code",
                    "is_error",
                    "source_id",
                    "call_id",
                    "transcript_id",
                    "cost",
                    *(column for column, _ in DETAIL),
                )
            ),
        ]
        where = self.scoped()
        rows = (
            select(*columns).select_from(self.row.source()).where(*where).subquery("r")
        )
        return self.read(
            select(*rows.c).order_by(
                rows.c.b, rows.c.at, rows.c.kind_code, rows.c.source_id
            )
        )


def _shared(value: ColumnElement[Any]) -> ColumnElement[Any]:
    """The one value every row of a group carries, none where a row carries
    none or another."""
    return case(
        (
            and_(func.count(value) == func.count(), func.min(value) == func.max(value)),
            func.min(value),
        )
    )
