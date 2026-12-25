"""A view's series (F154.1, F163.3, F164.2): a view in order or over time,
its rows those of the dimension it asks — in order the By's order dimension,
its members along their axis; over time the grain, the By playing no part —
answered down the one path the rows take (`rows`), the chips as they take
them, with what a series draws besides.

- The **points** are the dimension's values in the order of the axis: an
  order's members by their place, the earliest first; a time's by its key.
  The row of none is no point and is answered beside them. At most
  `Limits.points` are answered, the latest, with the count of all.
- A **panel** is a measure as the series draws it: a sum or a count a column
  per point, stacked by the color; a measure over the items of a part other
  than the points' own the items' dots in each point, the latest
  `Limits.dots` of them in the points answered, with the count of all; any
  other, a ratio among them, one dot at each point.
- The **band** is the rolling median with its quartiles over the previous
  `Roll.read` values with one, drawn from the value with `Roll.before`
  values before it on: in order over the points, or the dots where the
  panel draws them; over time on a line over the dots alone; on a time whose
  values come round again, none. It is the whole series': before the first
  point or dot answered it reads those left out, and only where they are too
  few those before the range, the members whose place is before the window,
  or the items that started before it, each with its figure over all its
  rows, under the scope. The medians, the outliers and the markers are those
  of what is answered.
- A point's **color** is its largest value of the color (`point_colors`),
  read where a panel draws at the points, a column among them, which the
  page draws as a dot with its columns off.
- The **outliers** are a panel's points, or its dots, by the screen's one
  rule (`outliers`), judged among the items of one role (F154.4): those
  whose rows share a role among the others of it, the rest together, and
  over time the points all together.
- A **marker** is where a value of a marker's dimension was first seen,
  under the scope over all time, each value after the first with the one it
  followed; or where a role's configuration changed as it ran, a Work
  Unit's model and effort, those of its first Call on a main thread, with
  those of the unit of the same role before it, at the unit's start, else
  its first Call's moment: those within the span of the axis, the latest
  `MARKERS` of each kind; none on a time whose values come round again.
- A panel's **median**, its dashed line, is its points' or its dots' baseline
  on the peers' rule (`things`), as the rows' is. Where every point answered,
  or every dot of a panel, holds the focus, none is marked as holding it.
- Times are instants, which the page writes: a member's place, a week's or
  a day's span, a dot's and a marker's moment.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from typing import Any, Literal
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from app.dashboard import point_colors
from app.dashboard import statements as statement
from app.dashboard.address import Address, AddressService, View
from app.dashboard.bounds import Bounds
from app.dashboard.catalogue import COUNT, Catalogue, Dimension, Marker
from app.dashboard.dimensions import ROLE
from app.dashboard.drill import opening, rows_opening
from app.dashboard.facts import CALL
from app.dashboard.limits import Limits
from app.dashboard.outliers import LEAST, outliers, quantile
from app.dashboard.planner import (
    Measured,
    Plan,
    Planned,
    PlannedRatio,
    Window,
    presentation,
    series_plan,
)
from app.dashboard.rows import (
    ByRow,
    Color,
    Line,
    Measure,
    Rows,
    Shaper,
    answered,
    ran,
)
from app.dashboard.state import Roll, Sort, Value, measure_key
from app.dashboard.statements import read_described
from app.dashboard.statements_charts import Read
from app.dashboard.strip import strip_read
from app.dashboard.things import Peers, part_of, peers, standings, told_apart

MARKERS = 24
"""The markers of one kind a series answers at most, the latest."""

Kind = Literal["column", "point", "items"]


@dataclass(frozen=True)
class Band:
    """The rolling quartiles at a point or a dot."""

    first: float
    median: float
    third: float


@dataclass(frozen=True)
class Dot:
    """An item in a point: `point` the point's place among the points, its
    figure there, its first moment there, whether it is the focus, the role
    its rows there share, none where they share none, and the By a click on
    it moves to, none where it moves to none."""

    point: int
    key: Value
    label: str | None
    value: float
    at: datetime
    focus: bool
    role: str | None = None
    next: str | None = None


@dataclass(frozen=True)
class Panel:
    """A measure as the series draws it: `outliers` the places of its
    outlying points, or dots; `band` the band at each, none where it draws
    none; `before` the values it read ahead of the first of them, those left
    out and those before the range; `dots` its items in each point, where it
    draws them, and `total_dots` how many there are, those left out among
    them."""

    measure: Measure
    kind: Kind
    outliers: tuple[int, ...]
    band: tuple[Band | None, ...] | None
    before: int
    dots: tuple[Dot, ...] | None = None
    total_dots: int | None = None


@dataclass(frozen=True)
class Point(ByRow):
    """A point: a row of the dimension asked, with its place on an order or
    its span of time, and `color` the place of its largest value of the color
    among the color's values, none where it has none there."""

    color: int | None = None
    axis: datetime | None = None
    starts_at: datetime | None = None
    ends_at: datetime | None = None


@dataclass(frozen=True)
class Sighting:
    """A marker: where the value of its kind's dimension was first seen, and
    the value it followed."""

    kind: str
    value: Value
    before: Value
    at: datetime


@dataclass(frozen=True)
class Configuration:
    """The model and the effort a role ran with."""

    model: str
    effort: str | None


@dataclass(frozen=True)
class Shift:
    """A marker: where a role's configuration changed as it ran, at the
    start of the unit that ran on it, else its first Call's moment, and the
    one it followed."""

    kind: str
    role: str
    value: Configuration
    before: Configuration
    at: datetime


@dataclass(frozen=True)
class Series:
    """A view's series: `colored_by` the measure its points' colors are by,
    none where no panel draws a dot at its points or they take no color."""

    address: Address
    zone: str
    window: Window
    presentation: Literal["order", "time"]
    by: Dimension
    roll: Roll
    panels: tuple[Panel, ...]
    color: Color | None
    colored_by: point_colors.ColoredBy | None
    all: Line
    points: tuple[Point, ...]
    total_points: int
    off_axis: ByRow | None
    markers: tuple[Sighting | Shift, ...]


def kind(measured: Measured, by: Dimension) -> Kind:
    """How a series draws the measure By `by`."""
    if isinstance(measured, PlannedRatio):
        return "point"
    if measured.answered.aggregate in ("sum", COUNT):
        return "column"
    if measured.grain is None or measured.grain in (by.key, by.base):
        return "point"
    return "items"


def on_a_line(by: Dimension) -> bool:
    """Whether time falls on the axis: an order's, or a time's whose value
    is a span of it."""
    return by.group == "order" or by.unit is not None


def colored(found: Plan, catalogue: Catalogue) -> Planned | None:
    """The measure a series' points are colored by (`point_colors`), none
    where every panel draws its items' dots, which take no color."""
    by = catalogue.dimension(found.by)
    if all(kind(measured, by) == "items" for measured in found.measures):
        return None
    return point_colors.judge(found, catalogue)


def rolling(
    values: Sequence[float | None], roll: Roll, before: Sequence[float] = ()
) -> tuple[Band | None, ...]:
    """The band at each value in order: the quartiles of the previous
    `roll.read` values with one, `before` the values ahead of the first, and
    none where fewer than `roll.before` come before it."""
    seen = list(before)
    bands: list[Band | None] = []
    for value in values:
        if len(seen) >= roll.before:
            read = sorted(seen[-roll.read :])
            bands.append(
                Band(quantile(read, 0.25), quantile(read, 0.5), quantile(read, 0.75))
            )
        else:
            bands.append(None)
        if value is not None:
            seen.append(value)
    return tuple(bands)


def marked(catalogue: Catalogue) -> tuple[Marker, ...]:
    """The markers a series reads, in the catalogue's order: each whose
    dimension the Calls offer, and the configuration's, which has none."""
    return tuple(
        marker
        for marker in catalogue.markers
        if marker.dimension is None or CALL.key in catalogue.offered(marker.dimension)
    )


def start_of(window: Window) -> datetime | None:
    """The instant the window starts at, none for all time, for none of it,
    and for a span open at its start."""
    if not window or any(start is None for start, _ in window):
        return None
    return min(start for start, _ in window if start is not None)


class SeriesService:
    """A view's series, from its state as the URL writes it."""

    def __init__(
        self,
        db: Session,
        address_service: AddressService,
        bounds: Bounds,
        limits: Limits,
    ) -> None:
        self.db = db
        self.address_service = address_service
        self.bounds = bounds
        self.limits = limits

    def series(self, written: str, now: datetime | None = None) -> Series:
        """The series of the state `written`, its time as it stands at `now`.

        Raises:
            StateRefusedException: the state has a fault, or is not in order
                or over time
            QueryRefusedException: a statement passed the engine's bounds
        """
        return self.answer(self.address_service.view(written), now or datetime.now(UTC))

    def answer(self, view: View, now: datetime) -> Series:
        """The series of `view`, its time as it stands at `now`.

        Raises:
            StateRefusedException: the view is not in order or over time
            QueryRefusedException: a statement passed the engine's bounds
        """
        state = view.address.state
        found = series_plan(state, view.catalogue, view.weeks, now)
        presented = presentation(state)
        with self.bounds.read(self.db, view.deadline) as db:
            return _Drawer(db, view, found, self.limits).drawn(presented)


class _Drawer:
    def __init__(self, db: Session, view: View, found: Plan, limits: Limits) -> None:
        self.db = db
        self.view = view
        self.limits = limits
        self.catalogue = view.catalogue
        self.state = view.address.state
        self.colored = colored(found, view.catalogue)
        self.plan = (
            found if self.colored is None else point_colors.reading(found, self.colored)
        )
        self.by = self.catalogue.dimension(found.by)
        self.ends = {week.starts_at: week.ends_at for week in view.weeks}
        self.kept: tuple[Value, ...] | None = None
        """The points a threshold or the outlier rows' chip keeps, none where
        they keep every one."""

    def drawn(self, presented: Literal["order", "time"]) -> Series:
        shaper, read = answered(self.db, self.plan, self.catalogue, self.view.address)
        if len(shaper.rows) < len(read):
            self.kept = tuple(key for key in shaper.rows if key is not None)
        opens = rows_opening(
            self.db, self.catalogue, self.plan, self.state.levels, shaper.rows
        )
        rows = shaper.shaped(opens, Sort("asc", "axis"), every=True)
        on = [row for row in rows.rows if row.key is not None]
        most = self.limits.points
        left_out, latest = on[:-most], on[-most:]
        color, places = rows.color, dict[Value, int]()
        if self.colored is not None:
            color, places = point_colors.placed(
                self.db, shaper, rows, self.colored, self.view.address
            )
        apart = told_apart([row.focus for row in latest])
        points = tuple(
            self.point(row, shaper, apart and row.focus, places.get(row.key))
            for row in latest
        )
        among = peers(
            part_of(self.catalogue, self.by), self.state.focus, shaper.standings
        )
        start = start_of(self.plan.window) if on_a_line(self.by) else None
        ahead = self.points_ahead(start, read, left_out)
        roles = self.roles(points)
        panels = tuple(
            self.panel(index, measured, rows, points, start, ahead, roles, among)
            for index, measured in enumerate(self.plan.measures)
        )
        return Series(
            address=self.view.address,
            zone=self.catalogue.zone,
            window=self.plan.window,
            presentation=presented,
            by=self.by,
            roll=self.state.roll,
            panels=panels,
            color=color,
            colored_by=None
            if self.colored is None
            else point_colors.basis(self.colored, self.catalogue),
            all=rows.all,
            points=points,
            total_points=len(on),
            off_axis=next((row for row in rows.rows if row.key is None), None),
            markers=self.markers(points),
        )

    # ------------------------------------------------------------ the points

    def point(
        self, row: ByRow, shaper: Shaper, focus: bool, color: int | None
    ) -> Point:
        axis: datetime | None = None
        starts_at: datetime | None = None
        ends_at: datetime | None = None
        if self.by.group == "order":
            axis = shaper.rows[row.key].axis
        elif self.by.unit == "quota_week":
            assert isinstance(row.key, datetime)
            starts_at, ends_at = row.key, self.ends[row.key]
        elif self.by.unit == "day":
            assert isinstance(row.key, date)
            starts_at, ends_at = self.day(row.key), self.day(row.key + timedelta(1))
        return Point(
            values=row.values,
            n=row.n,
            split=row.split,
            marks=row.marks,
            key=row.key,
            label=row.label,
            at=row.at,
            focus=focus,
            marked=row.marked,
            open=row.open,
            next=row.next,
            color=color,
            axis=axis,
            starts_at=starts_at,
            ends_at=ends_at,
        )

    def day(self, day: date) -> datetime:
        zone = ZoneInfo(self.catalogue.zone)
        return datetime.combine(day, time.min, tzinfo=zone).astimezone(UTC)

    # ------------------------------------------------------------ the panels

    def panel(
        self,
        index: int,
        measured: Measured,
        rows: Rows,
        points: Sequence[Point],
        start: datetime | None,
        ahead: Mapping[int, list[float]],
        roles: Sequence[str | None],
        among: Peers,
    ) -> Panel:
        drawn = kind(measured, self.by)
        measure = rows.measures[index]
        if drawn == "items" and isinstance(measured, Planned) and measured.answers:
            return self.items(measure, measured, points, start)
        values = [point.values[index] for point in points]
        before = ahead.get(index, [])
        return Panel(
            measure=replace(
                measure,
                baseline=among.baseline(
                    [
                        value
                        for point, value in zip(points, values, strict=True)
                        if value is not None and among.holds(point.key, point.focus)
                    ]
                ),
            ),
            kind=drawn,
            outliers=_outlying(values, roles),
            band=rolling(values, self.state.roll, before)
            if self.by.group == "order"
            else None,
            before=len(before),
        )

    def items(
        self,
        measure: Measure,
        planned: Planned,
        points: Sequence[Point],
        start: datetime | None,
    ) -> Panel:
        """The panel of the items' dots: of the latest `Limits.dots` of the
        series, those in a point answered. They are read with as many ahead of them as
        the band reads, which rolls over those no dot is drawn for."""
        assert planned.grain is not None
        grain = self.catalogue.dimension(planned.grain)
        rolls = on_a_line(self.by)
        most = self.limits.dots
        found = self.latest(planned, most + (self.reach() if rolls else 0), points)
        values = [_number(row.v) for row in found]
        place = {point.key: at for at, point in enumerate(points)}
        shown = [
            at
            for at in range(max(0, len(found) - most), len(found))
            if found[at].b in place
        ]
        first = shown[0] if shown else 0
        before: list[float] = []
        if rolls and shown and start is not None and first < self.reach():
            before = self.items_before(planned, start, [row.item for row in found])
        bands = rolling(values, self.state.roll, before)
        focus = self.state.focus
        held = [
            focus is not None
            and focus.dimension == grain.key
            and found[at].item == focus.key
            for at in shown
        ]
        apart = told_apart(held)
        opens = opening(
            self.db,
            self.catalogue,
            self.plan.window,
            [(grain.key, key) for key in {found[at].item for at in shown}],
        )
        dots = tuple(
            Dot(
                point=place[found[at].b],
                key=found[at].item,
                label=found[at]._mapping.get("name"),
                value=values[at],
                at=found[at].at,
                focus=apart and holds,
                role=found[at]._mapping.get("role"),
                next=opens.below(grain.key, found[at].item),
            )
            for at, holds in zip(shown, held, strict=True)
        )
        among = peers(
            grain,
            focus,
            standings(
                self.db,
                grain,
                {
                    *(dot.key for dot in dots),
                    *(
                        [focus.key]
                        if focus is not None and focus.dimension == grain.key
                        else []
                    ),
                },
            ),
        )
        return Panel(
            measure=replace(
                measure,
                baseline=among.baseline(
                    [dot.value for dot in dots if among.holds(dot.key, dot.focus)]
                ),
            ),
            kind="items",
            outliers=_outlying([dot.value for dot in dots], [dot.role for dot in dots]),
            band=tuple(bands[at] for at in shown) if rolls else None,
            before=min(len(before) + first, self.reach()) if rolls else 0,
            dots=dots,
            total_dots=found[0].total if found else 0,
        )

    def latest(
        self, planned: Planned, most: int, points: Sequence[Point]
    ) -> Sequence[Any]:
        """The latest `most` of the measure's items in the series' points, the
        points left out among them, the earliest first, `total` on each the
        count of all."""
        if not points:
            return []
        found = self.ran(
            statement.bucketed(
                replace(self.plan, rows=self.kept, marks=()),
                self.catalogue,
                planned,
                most,
            )
        )
        return found[::-1]

    def roles(self, points: Sequence[Point]) -> list[str | None]:
        """The role each point's rows share, read on the first fact a
        measure reads that offers the role; none for every point over time,
        a span of it being no item, where no fact offers the role, and
        where too few points stand for any to be an outlier."""
        offered = self.catalogue.offered(ROLE)
        fact = next(
            (
                planned.fact
                for planned in self.plan.simples
                if planned.answers and planned.fact in offered
            ),
            None,
        )
        if self.by.group != "order" or fact is None or len(points) < LEAST:
            return [None] * len(points)
        narrowed = replace(
            self.plan, rows=tuple(point.key for point in points), marks=()
        )
        shared = {
            row.b: row.role
            for row in self.ran(statement.roles(narrowed, self.catalogue, fact))
        }
        return [shared.get(point.key) for point in points]

    def items_before(
        self, planned: Planned, start: datetime, inside: Sequence[Value]
    ) -> list[float]:
        """The measure's values on the items before the range, `inside` those
        in it, the earliest first, at most the band's reach."""
        assert planned.grain is not None
        excluded = tuple(dict.fromkeys(inside))
        found = self.before(
            self.catalogue.dimension(planned.grain),
            planned.fact,
            start,
            excluded,
            lambda among, startless: statement.items_before(
                self.plan,
                self.catalogue,
                planned,
                start,
                excluded,
                self.reach(),
                among,
                startless,
            ),
        )
        return [_number(row.v) for row in reversed(found)]

    def points_ahead(
        self,
        start: datetime | None,
        read: Sequence[Value],
        left_out: Sequence[ByRow],
    ) -> dict[int, list[float]]:
        """By the place of each panel that draws its band over the points, the
        values ahead of the first point answered, in their order on the axis,
        at most the band's reach: those of the points left out and, where they
        are too few, of the members before the range."""
        if self.by.group != "order":
            return {}
        most = self.reach()
        ahead = {
            index: [
                value for row in left_out if (value := row.values[index]) is not None
            ]
            for index, measured in enumerate(self.plan.measures)
            if kind(measured, self.by) != "items"
        }
        short = [index for index, values in ahead.items() if len(values) < most]
        before = (
            self.members_before(start, read, short)
            if start is not None and short
            else {}
        )
        return {
            index: [*before.get(index, []), *values][-most:]
            for index, values in ahead.items()
        }

    def members_before(
        self, start: datetime, read: Sequence[Value], rolled: Sequence[int]
    ) -> dict[int, list[float]]:
        """The values of the measures `rolled` of the members before the
        range, in their order on the axis, by the measure's place."""
        fact = next(
            (planned.fact for planned in self.plan.simples if planned.answers), None
        )
        if fact is None:
            return {}
        excluded = tuple(key for key in read if key is not None)
        keys = tuple(
            row.b
            for row in self.before(
                self.by,
                fact,
                start,
                excluded,
                lambda among, startless: statement.members_before(
                    self.plan,
                    self.catalogue,
                    fact,
                    start,
                    excluded,
                    self.reach(),
                    among,
                    startless,
                ),
            )
        )
        if not keys:
            return {}
        warm = replace(
            self.plan,
            window=None,
            rows=keys,
            marks=(),
            thresholds=(),
            outliers=None,
            colored=None,
        )
        shaper = Shaper(self.catalogue, warm, self.view.address)
        shaper.take(ran(self.db, statement.statements(warm, self.catalogue)))
        members = sorted(shaper.rows.values(), key=lambda taken: taken.axis)
        return {
            index: [
                value
                for taken in members
                if (value := shaper.value(taken, warm.measures[index])[0]) is not None
            ]
            for index in rolled
        }

    def reach(self) -> int:
        """The values before the range the band reads at most."""
        return max(self.state.roll.read, self.state.roll.before)

    def before(
        self,
        dimension: Dimension,
        fact: str,
        start: datetime,
        excluded: Sequence[Value],
        read: Callable[[Sequence[Value] | None, bool], Read],
    ) -> list[Any]:
        """The values of `dimension` with rows of `fact` placed before
        `start`, `excluded` aside, at most the band's reach, the latest
        first, each a row of `read` with its `place`. A value with a start of
        its own is found by it, the latest first: `read` among a few at a
        time, twice as many each time, until enough have rows; one with
        none, by `read` over the values with none, where `fact` may have
        rows of one and any is."""
        most = self.reach()
        own = dimension.start
        if own is None:
            return list(self.ran(read(None, False)))
        found: list[Any] = []
        skipped, size = 0, most
        while len(found) < most:
            among = tuple(
                self.db.scalars(
                    statement.started_before(own, start, excluded, size, skipped)
                )
            )
            if among:
                found += self.ran(read(among, False))
            if len(among) < size:
                break
            skipped, size = skipped + size, size * 2
        if not own.whole_on(fact) and self.db.scalar(statement.startless(own)):
            found += self.ran(read(None, True))
        found.sort(key=lambda row: row[0])
        found.sort(key=lambda row: row.place, reverse=True)
        return found[:most]

    # ------------------------------------------------------------ the markers

    def markers(self, points: Sequence[Point]) -> tuple[Sighting | Shift, ...]:
        if not points or not on_a_line(self.by):
            return ()
        if self.by.group == "order":
            places = [point.axis for point in points if point.axis is not None]
        else:
            places = [
                moment
                for point in points
                for moment in (point.starts_at, point.ends_at)
                if moment is not None
            ]
        if not places:
            return ()
        low, high = min(places), max(places)
        drawn = marked(self.catalogue)
        read = self.ran(statement.markers(self.plan, self.catalogue, drawn))
        found: list[Sighting | Shift] = []
        for index, marker in enumerate(drawn):
            if marker.dimension is None:
                changed = [
                    Shift(
                        marker.key,
                        row.role,
                        Configuration(row.model, row.effort),
                        Configuration(row.model_before, row.effort_before),
                        row.at,
                    )
                    for row in read
                    if row.marker is None and low <= row.at <= high
                ]
                found += changed[-MARKERS:]
                continue
            seen = sorted(
                (
                    (row.at, row._mapping[f"m{index}"])
                    for row in read
                    if row.marker == index
                ),
                key=lambda one: (one[0], str(one[1])),
            )
            sighted = [
                Sighting(marker.key, value, before, at)
                for (_, before), (at, value) in zip(seen, seen[1:], strict=False)
                if low <= at <= high
            ]
            found += sighted[-MARKERS:]
        return tuple(found)

    def ran(self, read: Read) -> Sequence[Any]:
        return self.db.execute(read.select).all()


def _outlying(
    values: Sequence[float | None], roles: Sequence[str | None]
) -> tuple[int, ...]:
    """The places of the outlying values, each judged among the values of
    its role, those of none among each other."""
    among: dict[str | None, dict[int, float]] = {}
    for place, (value, role) in enumerate(zip(values, roles, strict=True)):
        if value is not None:
            among.setdefault(role, {})[place] = value
    return tuple(
        sorted(place for judged in among.values() for place in outliers(judged))
    )


def _number(value: Decimal | float | int) -> float:
    return float(value)


def described(view: View, now: datetime) -> dict[str, Any] | None:
    """A view in order or over time as the file of states holds its series:
    the dimension asked, the band's length, each panel's drawing and what
    its band rolls over, the statements of its rows as `statements.described`
    gives them, the measure its points are colored by, with its statement
    where it has one of its own, the statements of its dots, its markers'
    kinds with the statement that reads them all, and its events strip's; none
    for a view with no series."""
    state = view.address.state
    if state.presentation not in ("order", "time"):
        return None
    catalogue = view.catalogue
    found = series_plan(state, catalogue, view.weeks, now)
    by = catalogue.dimension(found.by)
    judged = colored(found, catalogue)
    if judged is not None:
        found = point_colors.reading(found, judged)
    panels = []
    dots = []
    for measured in found.measures:
        drawn = kind(measured, by)
        rolls: str | None = None
        if drawn == "items" and isinstance(measured, Planned) and measured.answers:
            dots.append(
                {
                    "measure": measure_key(measured.measure),
                    **read_described(
                        statement.bucketed(found, catalogue, measured, Limits.dots)
                    ),
                    "items": measured.grain,
                }
            )
            rolls = "dots" if on_a_line(by) else None
        elif by.group == "order":
            rolls = "points"
        panels.append(
            {"measure": measure_key(measured.measure), "kind": drawn, "band": rolls}
        )
    entry: dict[str, Any] = {
        "by": found.by,
        "roll": [state.roll.read, state.roll.before],
        "panels": panels,
        "statements": statement.described(found, catalogue),
    }
    if judged is not None:
        entry["colored_by"] = {"measure": measure_key(judged.measure)}
        if judged not in found.simples:
            own = point_colors.alone(found, catalogue, judged, ())
            entry["colored_by"]["statements"] = statement.described(own, catalogue)
    if dots:
        entry["dots"] = dots
    kinds = marked(catalogue)
    entry["markers"] = (
        {
            "kinds": [marker.key for marker in kinds],
            **read_described(statement.markers(found, catalogue, kinds)),
        }
        if on_a_line(by)
        else None
    )
    counted = strip_read(found, catalogue)
    entry["events"] = counted if isinstance(counted, str) else read_described(counted)
    return entry
