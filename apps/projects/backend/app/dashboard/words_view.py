"""A view told in words (`words`): what it draws, its rows, a series'
points or its lanes; the rows an answer tells, the things asked for among
them; each measure, row and marker and its color in words; and the notes
on a median over few peers."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Literal
from zoneinfo import ZoneInfo

from app.dashboard.address import View
from app.dashboard.catalogue import Catalogue, Dimension
from app.dashboard.drill import drilled, read_in, timed
from app.dashboard.facts import CALL
from app.dashboard.lanes import Lane, Lanes
from app.dashboard.planner import Window, fixed
from app.dashboard.reading import READER
from app.dashboard.rows import ByRow, Color, Rows
from app.dashboard.rows import Measure as Answered
from app.dashboard.series import (
    Band,
    Configuration,
    Point,
    Series,
    Shift,
    Sighting,
    on_a_line,
)
from app.dashboard.state import (
    PREFIX,
    Measure,
    Sort,
    State,
    Value,
    dec,
    measure_key,
    write,
    write_value,
)
from app.dashboard.things import Baseline, part_of
from app.dashboard.words_state import (
    UNITS,
    Named,
    definition,
    figure,
    named,
    scope,
    shown,
    token,
    value_words,
)

COLORS = 5
"""The color's values an answer names, the largest first."""

PEERS = 5
"""The peers a median is over, fewer than which an answer notes it."""

RUNS = "cost.sum"
"""The measure the lanes' runs' color totals: the cost of the Calls in each
of its values' runs."""

ORDERS = {
    "order": "Along the axis, the earliest first",
    "time": "In time, the earliest first",
    "lanes": "In the order they began, the earliest first",
}
"""The rows' order in words, where the view's presentation sets it."""


@dataclass(frozen=True)
class MeasureWords:
    """A measure told in words: its key as the normal form writes it, its
    name, the unit its figures are in, its definition, its total on the All
    row and its baseline; why the By refuses it and the measure answered in
    its place, where it is."""

    key: str
    name: str
    unit: str
    definition: str
    total: float | None
    baseline: Baseline | None
    refused: str | None
    stand_in: str | None
    band: Band | None = None
    """The band's latest value: the rolling quartiles at the last point, or
    dot, a series draws them at; none where it draws no band."""


@dataclass(frozen=True)
class RowWords:
    """A row of the By told in words: its token, `<dimension>:<key>` as a
    state writes its value, its label, the instant its value is at, its
    rank in the view's order, each measure's value and its multiple of that
    measure's median; the view a click on it gives, its thing's page in the
    app, a Call's conversation, and whether the things asked for named it;
    where it lies in time, a series' point and a lane: a point in order its
    place on the axis, over time its span, a lane its first and last call."""

    token: str
    label: str
    at: datetime | None
    rank: int
    focus: bool
    marked: bool
    values: tuple[float | None, ...]
    times: tuple[float | None, ...]
    drill: str | None
    open: str | None
    conversation: Named | None
    named: bool
    starts_at: datetime | None = None
    ends_at: datetime | None = None


@dataclass(frozen=True)
class MarkerWords:
    """A marker in range told in words: its kind's label, its moment and
    what it followed and became."""

    kind: str
    at: datetime
    label: str


@dataclass(frozen=True)
class ColorWords:
    """The color: its dimension, the measure its amounts are of, its five
    largest values and how many more there are."""

    key: str
    label: str
    measure: str | None
    values: tuple[tuple[str, str, float | None], ...]
    """Each value's token, label and amount."""
    more: int


@dataclass(frozen=True)
class ViewInWords:
    """What a view shows told in words: its rows, a series' points or its
    lanes, as its `presentation` draws them."""

    address: str
    as_of: datetime | None
    shown: str
    presentation: Literal["rows", "order", "time", "lanes", "table"]
    scope: tuple[str, ...]
    window: tuple[tuple[datetime | None, datetime | None], ...] | None
    by: Dimension
    order: str
    measures: tuple[MeasureWords, ...]
    rows: tuple[RowWords, ...]
    total_rows: int
    color: ColorWords | None
    markers: tuple[MarkerWords, ...] | None
    """The markers in range of the kinds the state shows, the earliest first;
    none where the view draws none."""
    notes: tuple[str, ...]
    cut: tuple[str, ...] = ()
    """What the answer left out to keep within its budget, each part's cut
    in words."""


@dataclass(frozen=True)
class Drawn:
    """What a view draws, whatever its presentation: its rows as the rows
    answer them, a series' points or its lanes among them; the band's latest
    value on each measure; the markers in range, none where it draws none;
    the measure its color's totals are of; how many of its rows stand before
    the first it draws, a series' points left out; and a note for each thing
    a series left out."""

    rows: Rows
    bands: tuple[Band | None, ...]
    markers: tuple[Sighting | Shift, ...] | None
    colored: str | None
    left_out: int = 0
    notes: tuple[str, ...] = ()


@dataclass(frozen=True)
class Conversation:
    """A Call's conversation: its key and its name."""

    key: Value
    name: str


@dataclass(frozen=True)
class Asked:
    """The rows an answer tells: each by its rank, those the things asked
    for named, and a note for each thing that names none."""

    rows: tuple[tuple[int, ByRow], ...]
    named: frozenset[int]
    notes: tuple[str, ...]


def asked(
    drawn: Drawn, catalogue: Catalogue, things: Sequence[str], rows: int
) -> Asked:
    """The rows `drawn` an answer tells: the leading `rows` of them and those
    `things` name, each `<dimension>:<key>`."""
    named, notes = _named(drawn, part_of(catalogue, drawn.rows.by), things)
    leading = drawn.left_out + rows
    return Asked(
        rows=tuple(
            (rank, row)
            for rank, row in _ranked(drawn)
            if rank <= leading or rank in named
        ),
        named=frozenset(named),
        notes=tuple(notes),
    )


def drawn_rows(found: Rows) -> Drawn:
    """What a view in rows or in a table draws."""
    return Drawn(
        rows=found,
        bands=(None,) * len(found.measures),
        markers=None,
        colored=next(
            (measure.key for measure in found.measures if measure.stacks), None
        ),
    )


def drawn_series(found: Series) -> Drawn:
    """What a series draws, its points as its rows in the axis's order, each
    measure as its panel answers it, the median the panel draws."""
    left_out = found.total_points - len(found.points)
    notes: list[str] = []
    if left_out:
        notes.append(
            f"p={found.presentation}: the view draws the latest "
            f"{len(found.points):,} of its {found.total_points:,} points, and its "
            "medians are over those."
        )
    for panel in found.panels:
        if panel.dots is not None and len(panel.dots) < (panel.total_dots or 0):
            notes.append(
                f"m={panel.measure.key}: the view draws the latest "
                f"{len(panel.dots):,} of its {panel.total_dots:,} dots, and its "
                "median is over those."
            )
    stacked = next(
        (panel.measure.key for panel in found.panels if panel.measure.stacks), None
    )
    colored_by = None if found.colored_by is None else found.colored_by.key
    return Drawn(
        rows=Rows(
            address=found.address,
            zone=found.zone,
            window=found.window,
            by=found.by,
            measures=tuple(panel.measure for panel in found.panels),
            color=found.color,
            all=found.all,
            rows=found.points,
            total_rows=found.total_points,
            sort=Sort("asc", "axis"),
        ),
        bands=tuple(
            next((band for band in reversed(panel.band) if band is not None), None)
            if panel.band is not None
            else None
            for panel in found.panels
        ),
        markers=_shown_markers(found),
        colored=stacked or colored_by,
        left_out=left_out,
        notes=tuple(notes),
    )


def _shown_markers(found: Series) -> tuple[Sighting | Shift, ...] | None:
    """The markers in range of the kinds the state shows; none where its axis
    takes none or the state shows none of them."""
    kinds = found.address.state.markers
    if kinds == () or not on_a_line(found.by):
        return None
    return tuple(
        marker for marker in found.markers if kinds is None or marker.kind in kinds
    )


def drawn_lanes(found: Lanes) -> Drawn:
    """What the lanes draw, the lanes as their rows in the order they began,
    the color their runs'."""
    return Drawn(
        rows=Rows(
            address=found.address,
            zone=found.zone,
            window=found.window,
            by=found.by,
            measures=found.measures,
            color=found.run_color,
            all=found.all,
            rows=found.lanes,
            total_rows=found.total_lanes,
            sort=Sort("asc", "axis"),
        ),
        bands=(None,) * len(found.measures),
        markers=None,
        colored=RUNS,
    )


def in_words(
    view: View,
    drawn: Drawn,
    told: Asked,
    as_of: datetime | None,
    now: datetime,
    conversations: Mapping[Value, Conversation],
) -> ViewInWords:
    """What `view`, read at `now`, `drawn`, told in words: the rows `told`, a
    Call's with its conversation among `conversations`."""
    found = drawn.rows
    catalogue = view.catalogue
    state = view.address.state
    zone = ZoneInfo(catalogue.zone)
    part = part_of(catalogue, found.by)
    reader = catalogue.dimension(READER)
    measures = tuple(
        _measure(catalogue, written, answered, total, band)
        for written, answered, total, band in zip(
            state.measures, found.measures, found.all.values, drawn.bands, strict=True
        )
    )
    time = fixed(state.time, catalogue, view.weeks, now)
    read = replace(state, time=time)
    return ViewInWords(
        address=PREFIX + write(read),
        as_of=None if as_of is None else as_of.astimezone(zone),
        shown=shown(catalogue, state, catalogue.dimension(state.by), time),
        presentation=state.presentation,
        scope=scope(catalogue, state),
        window=_window(found.window, zone),
        by=found.by,
        order=ORDERS.get(state.presentation) or _order(catalogue, state, found),
        measures=measures,
        rows=tuple(
            _row(
                row,
                rank,
                part,
                found.by,
                measures,
                zone,
                _drill(read, catalogue, row, conversations.get(row.key)),
                _conversation(reader, conversations.get(row.key)),
                rank in told.named,
            )
            for rank, row in told.rows
        ),
        total_rows=found.total_rows,
        color=_color(found.color, drawn.colored, zone),
        markers=None
        if drawn.markers is None
        else tuple(
            _marker(catalogue, marker, zone)
            for marker in sorted(drawn.markers, key=lambda marker: marker.at)
        ),
        notes=(*view.address.notes, *drawn.notes, *told.notes),
    )


def few(measures: Sequence[MeasureWords], rows: int) -> tuple[str, ...]:
    """A note for each measure whose median is over fewer than `PEERS`
    peers, or over none where the view has rows."""
    notes: list[str] = []
    for measure in measures:
        baseline = measure.baseline
        if baseline is None:
            if rows:
                notes.append(
                    f"m={measure.key}: no peer has a value, so the view draws no median."
                )
        elif baseline.count < PEERS:
            notes.append(
                f"m={measure.key}: its median is over {baseline.over}, fewer than "
                f"{PEERS} peers."
            )
    return tuple(notes)


def _of_calls(state: State) -> bool:
    """Whether the view's rows are Calls: its By's, but over time."""
    return state.by == CALL.key and state.presentation != "time"


def _drill(
    state: State, catalogue: Catalogue, row: ByRow, conversation: Conversation | None
) -> str | None:
    """The address of the view a click on `row` gives, a Call's in
    `conversation`."""
    if state.presentation == "time":
        opened: State | None = timed(state, catalogue, row.key)
    elif _of_calls(state):
        opened = read_in(
            state, row.key, None if conversation is None else conversation.key
        )
    else:
        opened = drilled(state, catalogue, row.key, row.next)
    return None if opened is None else PREFIX + write(opened)


def _marker(
    catalogue: Catalogue, marker: Sighting | Shift, zone: ZoneInfo
) -> MarkerWords:
    """A marker in words: a value's sighting as the value it followed and
    the one first seen, a role's configuration's change as the role and the
    model and effort it ran on before and after."""
    kind = next(one for one in catalogue.markers if one.key == marker.kind)
    if isinstance(marker, Shift):
        label = (
            f"{marker.role}: {_configuration(marker.before)} → "
            f"{_configuration(marker.value)}"
        )
    else:
        assert kind.dimension is not None
        dimension = catalogue.dimension(kind.dimension)
        label = (
            f"{value_words(dimension, marker.before, zone)} → "
            f"{value_words(dimension, marker.value, zone)}"
        )
    return MarkerWords(kind=kind.label, at=marker.at.astimezone(zone), label=label)


def _configuration(configuration: Configuration) -> str:
    return " ".join(
        one for one in (configuration.model, configuration.effort) if one is not None
    )


def _conversation(reader: Dimension, conversation: Conversation | None) -> Named | None:
    return (
        None
        if conversation is None
        else Named(token(reader, conversation.key), conversation.name)
    )


def _figure(value: float | None) -> float | None:
    return None if value is None else figure(value)


def _ranked(drawn: Drawn) -> Iterable[tuple[int, ByRow]]:
    """Each row drawn with its rank in the view's order, those left out ahead
    of the first counted."""
    return enumerate(drawn.rows.rows, start=drawn.left_out + 1)


def _named(
    drawn: Drawn, part: Dimension, things: Sequence[str]
) -> tuple[set[int], list[str]]:
    """The ranks of the rows `things` name, a key written percent-encoded
    or not, and a note for each one that names none."""
    found = drawn.rows
    ranks = {dec(write_value(row.key)): rank for rank, row in _ranked(drawn)}
    among = f" among the latest {len(found.rows):,} it draws" if drawn.left_out else ""
    asked: set[int] = set()
    notes: list[str] = []
    for thing in things:
        dimension, _, key = thing.partition(":")
        if dimension not in (found.by.key, part.key):
            notes.append(
                f"things={thing}: the view's rows are By {found.by.label}, so a "
                f"thing among them is {part.key}:<key>."
            )
            continue
        rank = ranks.get(key) or ranks.get(_decoded(key))
        if rank is None:
            notes.append(f"things={thing}: no row of the view holds it{among}.")
        else:
            asked.add(rank)
    return asked, notes


def _decoded(key: str) -> str:
    """A key as written, percent-decoded where it decodes."""
    try:
        return dec(key)
    except ValueError:
        return key


def _measure(
    catalogue: Catalogue,
    written: Measure,
    answered: Answered,
    total: float | None,
    band: Band | None,
) -> MeasureWords:
    baseline = answered.baseline
    return MeasureWords(
        key=answered.key,
        name=named(catalogue, written),
        unit=UNITS[answered.format],
        definition=definition(catalogue, written),
        total=_figure(total),
        baseline=None
        if baseline is None
        else replace(
            baseline,
            median=figure(baseline.median),
            first=figure(baseline.first),
            third=figure(baseline.third),
        ),
        refused=answered.refused,
        stand_in=None if answered.stand_in is None else answered.stand_in.key,
        band=None
        if band is None
        else Band(figure(band.first), figure(band.median), figure(band.third)),
    )


def _row(
    row: ByRow,
    rank: int,
    part: Dimension,
    by: Dimension,
    measures: Sequence[MeasureWords],
    zone: ZoneInfo,
    drill: str | None,
    conversation: Named | None,
    named: bool,
) -> RowWords:
    return RowWords(
        token=token(part, row.key),
        label=row.label if row.label is not None else value_words(by, row.key, zone),
        at=None if row.at is None else row.at.astimezone(zone),
        rank=rank,
        focus=row.focus,
        marked=row.marked,
        values=tuple(_figure(value) for value in row.values),
        times=tuple(
            _times(value, measure.baseline)
            for value, measure in zip(row.values, measures, strict=True)
        ),
        drill=drill,
        open=row.open,
        conversation=conversation,
        named=named,
        starts_at=_in(_starts_at(row), zone),
        ends_at=_in(row.ends_at if isinstance(row, (Point, Lane)) else None, zone),
    )


def _starts_at(row: ByRow) -> datetime | None:
    """Where a row starts in time: a point in order its place on the axis,
    over time its span's start; a lane its first call."""
    if isinstance(row, Point):
        return row.axis or row.starts_at
    if isinstance(row, Lane):
        return row.starts_at
    return None


def _in(moment: datetime | None, zone: ZoneInfo) -> datetime | None:
    return None if moment is None else moment.astimezone(zone)


def _times(value: float | None, baseline: Baseline | None) -> float | None:
    """A value's multiple of its measure's median, none where either is none
    or the median is zero."""
    if value is None or baseline is None or not baseline.median:
        return None
    return round(value / baseline.median, 2)


def _color(
    color: Color | None, measure: str | None, zone: ZoneInfo
) -> ColorWords | None:
    """The color's largest values, their totals those of `measure`."""
    if color is None:
        return None
    own = [value for value in color.values if not value.others]
    largest = sorted(
        own, key=lambda value: (value.total is None, -(value.total or 0.0))
    )[:COLORS]
    return ColorWords(
        key=color.key,
        label=color.label,
        measure=measure,
        values=tuple(
            (
                f"{color.key}:{write_value(value.key)}",
                value.label
                if value.label is not None
                else (
                    value.key.astimezone(zone).isoformat()
                    if isinstance(value.key, datetime)
                    else dec(write_value(value.key))
                ),
                _figure(value.total),
            )
            for value in largest
        ),
        more=len(own) - len(largest) + sum(value.others for value in color.values),
    )


def _order(catalogue: Catalogue, state: State, found: Rows) -> str:
    """The rows' order in words."""
    sort = found.sort
    column = {"label": "the label", "axis": "the axis", "n": "the items counted"}.get(
        sort.column
    )
    if column is None:
        at = [measure_key(measure) for measure in state.measures].index(sort.column)
        column = named(catalogue, state.measures[at])
    first = "the largest first" if sort.direction == "desc" else "the smallest first"
    if any(row.focus for row in found.rows):
        return f"The focus first, then by {column}, {first}"
    return f"By {column}, {first}"


def _window(
    window: Window, zone: ZoneInfo
) -> tuple[tuple[datetime | None, datetime | None], ...] | None:
    if window is None:
        return None
    return tuple(
        (
            None if start is None else start.astimezone(zone),
            None if end is None else end.astimezone(zone),
        )
        for start, end in window
    )
