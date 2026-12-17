"""What a view shows, in words, for a data tool (F150.17, F150.20): the
screen's own answer read down its one path, the rows', the series' or the
lanes' as the state draws it, and told in words, under the rules every data
tool's answer holds to.

- A series' rows are its points in the axis's order, each a panel's
  baseline the median the panel draws, over its points or its dots, with
  the band's latest value where it draws one, and the markers in range; the
  lanes' rows are its lanes in the order they began, each with its span,
  the color the one their runs are drawn in.

- Times are in the catalogue's zone with their offset, never instants in
  UTC; a duration is a number of seconds, as the figures in seconds are.
- `as_of` is the end of the collector's last walk, none before a first one.
- `address` is the view read in its normal form, its time range fixed as it
  stands at the call (`address.fixed`), so that a link shows the time the
  answer was about.
- Each measure comes with its definition and its baseline, the median the
  screen draws with its quartiles, how many the peers are and what they
  are (`things`).
- No row unless asked for: the leading rows up to the number asked, ten by
  default, and the things asked for whatever their rank, each with its
  value, its multiple of the median and its rank in the view's order.
- A row says where it leads: its `drill`, the view a click on it gives, its
  time fixed as the address's (`drill`), and `open`, its thing's page in the
  app where it has one. A Call's row names its conversation, and its drill
  opens the reader on it; no row carries a transcript's text.
- An answer is 16 KB at most (`cap`): past its budget it cuts the leading
  rows the things asked for did not name, from the last, then the color's
  values, from the smallest, then the markers, the earliest first, then the
  rows the things named, from the last, and names each cut. The view's own
  parts are never cut: a view whose answer is past its budget with all of
  those cut is refused, saying how many bytes its own parts take and that
  fewer measures fit.
- `notes` say what is not wrong but probably not meant: a part dropped, a
  thing asked for that no row holds, a filter's value that keeps no row in
  the view's time and scope with the nearest that would, a median over
  fewer than `PEERS` peers or over none, and a range the calls do not reach
  or of which fewer quota weeks are known than it names.
- A figure is rounded to four significant digits, a whole one written
  whole.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime
from math import floor, log10
from typing import Literal
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.dashboard.address import AddressService, View, fixed
from app.dashboard.cap import Cut, within
from app.dashboard.catalogue import Catalogue, Dimension, Format
from app.dashboard.counts import CountsService, Values
from app.dashboard.dimensions_record import conversation_name
from app.dashboard.drill import drilled, read_in
from app.dashboard.facts import CALL
from app.dashboard.lanes import Lane, Lanes, LanesService
from app.dashboard.planner import Window
from app.dashboard.planner import window as window_of
from app.dashboard.reading import READER
from app.dashboard.refusal import Fault, listed, nearest, quoted, refused
from app.dashboard.rows import ByRow, Color, Rows, RowsService
from app.dashboard.rows import Measure as Answered
from app.dashboard.series import (
    Band,
    Configuration,
    Point,
    Series,
    SeriesService,
    Shift,
    Sighting,
    on_a_line,
)
from app.dashboard.state import (
    PREFIX,
    TOKEN_KIND,
    Between,
    Bound,
    Chip,
    Filter,
    Focus,
    Level,
    Measure,
    OnItems,
    OnRows,
    Pin,
    Preset,
    RatioKey,
    Simple,
    Sort,
    State,
    Time,
    Value,
    Weeks,
    chip_key,
    dec,
    measure_key,
    simple_key,
    time_key,
    write,
    write_value,
)
from app.dashboard.things import Baseline, part_of
from app.models import Call, Transcript, Turn
from app.services.walk_service import latest_walk_end

ROWS = 10
"""The leading rows an answer carries where the call names no number."""

COLORS = 5
"""The color's values an answer names, the largest first."""

PEERS = 5
"""The peers a median is over, fewer than which an answer notes it."""

RUNS = "cost.sum"
"""The measure the lanes' runs' color totals: the cost of the Calls in each
of its values' runs."""

UNITS: dict[Format, str] = {
    "usd": "US dollars",
    "tokens": "tokens",
    "count": "a number",
    "seconds": "seconds",
    "share": "a share of 1",
}
"""What a measure's figures are counted in, by its format."""

PRESENTED = {
    "rows": "in rows",
    "table": "in a table",
    "order": "in order",
    "time": "over time",
    "lanes": "in lanes",
}

ORDERS = {
    "order": "Along the axis, the earliest first",
    "time": "In time, the earliest first",
    "lanes": "In the order they began, the earliest first",
}
"""The rows' order in words, where the view's presentation sets it."""

OPERATORS = {
    "gt": "above",
    "ge": "at least",
    "lt": "below",
    "le": "at most",
}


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
class Named:
    """A value named: its token, `<dimension>:<key>`, and its label."""

    token: str
    label: str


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
    """The markers in range, the earliest first; none where the view draws
    none."""
    notes: tuple[str, ...]
    cut: tuple[str, ...] = ()
    """What the answer left out to keep within its budget, each part's cut
    in words."""


@dataclass(frozen=True)
class Drawn:
    """What a view draws, whatever its presentation: its rows as the rows
    answer them, a series' points or its lanes among them; the band's latest
    value on each measure; the markers in range, none where it draws none;
    and the measure its color's totals are of."""

    rows: Rows
    bands: tuple[Band | None, ...]
    markers: tuple[Sighting | Shift, ...] | None
    colored: str | None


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


class WordsService:
    """What a view shows, in words: the screen's answer read down its own
    path, under the rules every data tool's answer holds to."""

    def __init__(
        self,
        db: Session,
        address_service: AddressService,
        rows_service: RowsService,
        series_service: SeriesService,
        lanes_service: LanesService,
        counts_service: CountsService,
    ) -> None:
        self.db = db
        self.address_service = address_service
        self.rows_service = rows_service
        self.series_service = series_service
        self.lanes_service = lanes_service
        self.counts_service = counts_service

    def view(
        self,
        written: str,
        things: Sequence[str] = (),
        rows: int = ROWS,
        now: datetime | None = None,
    ) -> ViewInWords:
        """What the state `written` shows in words, at `now`, as its
        presentation draws it: the leading `rows` of its rows, a series'
        points or its lanes, and the `things` named, each
        `<dimension>:<key>`.

        Raises:
            StateRefusedException: the state has a fault
            QueryRefusedException: a statement passed the engine's bounds
        """
        now = now or datetime.now(UTC)
        view = self.address_service.view(written, now=now)
        state = view.address.state
        if state.presentation in ("order", "time"):
            drawn = drawn_series(self.series_service.answer(view, now))
        elif state.presentation == "lanes":
            drawn = drawn_lanes(self.lanes_service.answer(view, now))
        else:
            drawn = drawn_rows(self.rows_service.answer(view, now, every=True))
        told = asked(drawn.rows, view.catalogue, things, rows)
        conversations = (
            self.conversations([row.key for _, row in told.rows])
            if _of_calls(state)
            else {}
        )
        found = in_words(
            view, drawn, told, latest_walk_end(self.db), now, conversations
        )
        reached, reads = self.reached(view, now)
        return replace(
            found,
            notes=(
                *found.notes,
                *(self.keeping_none(view, now) if reads else ()),
                *few(found.measures, found.total_rows),
                *(() if reached is None else (reached,)),
            ),
        )

    def keeping_none(self, view: View, now: datetime) -> tuple[str, ...]:
        """A note for each value of a chip or of a measure's filter that no
        row in the view's time and scope holds, with the values nearest it
        that one does."""
        catalogue = view.catalogue
        state = view.address.state
        zone = ZoneInfo(catalogue.zone)
        filtered = [
            (f"c={chip_key(chip)}", chip.dimension, chip.values)
            for chip in state.chips
            if isinstance(chip, Pin)
        ] + [
            (f"m={measure_key(measure)}", one.dimension, one.values)
            for measure in state.measures
            if isinstance(measure, Simple)
            for one in measure.filters
        ]
        held: dict[str, Values] = {}
        notes: list[str] = []
        for part, key, values in filtered:
            if key not in held:
                held[key] = self.counts_service.values_of(view, key, None, now)
            found = held[key]
            keys = {one.key for one in found.values}
            dimension = catalogue.dimension(key)
            for value in values:
                if value in keys or (
                    found.total > len(found.values)
                    and self.holds(view, key, value, now)
                ):
                    continue
                written = value_words(dimension, value, zone)
                names = {
                    name: token(dimension, one.key)
                    for one in found.values
                    for name in (dec(write_value(one.key)), one.label)
                    if name
                }
                tokens = dict.fromkeys(names[name] for name in nearest(written, names))
                notes.append(
                    f"{part}: no row in the view's time and scope has "
                    f'{dimension.label} "{written}".'
                    + (
                        f" The nearest that would: {listed(list(tokens), 'or')}."
                        if tokens
                        else ""
                    )
                )
        return tuple(notes)

    def holds(self, view: View, dimension: str, value: Value, now: datetime) -> bool:
        """Whether a row in the view's time and scope has `value` of
        `dimension`, among those past the values a first read lists."""
        searched = self.counts_service.values_of(
            view, dimension, dec(write_value(value)), now
        )
        return any(one.key == value for one in searched.values)

    def reached(self, view: View, now: datetime) -> tuple[str | None, bool]:
        """A note where the view's range is one the calls do not reach, or
        one of which fewer quota weeks are known than it names; none where
        they reach it. Beside it, whether the view reads any call: not where
        the range reaches none, so that no filter's value is said to keep no
        row there."""
        catalogue = view.catalogue
        state = view.address.state
        if isinstance(state.time, Preset):
            named = next(one for one in catalogue.ranges if one.key == state.time.key)
            if named.unit is None:
                return None, True
        part = f"t={time_key(state.time)}"
        time = fixed(state.time, catalogue, view.weeks, now)
        if isinstance(time, Preset):
            return (
                f"{part}: no quota week of it is known, so the view reads no time.",
                False,
            )
        if isinstance(state.time, Preset) and isinstance(time, Weeks):
            named = next(one for one in catalogue.ranges if one.key == state.time.key)
            if len(time.starts) < named.count:
                return (
                    f"{part}: {len(time.starts)} quota weeks of the {named.count} it "
                    "names are known, so the view reads those.",
                    True,
                )
        first, last = self.span()
        zone = ZoneInfo(catalogue.zone)
        if first is None or last is None:
            return (
                f"{part}: no call has been collected yet, so the view reads none.",
                False,
            )
        window = window_of(time, catalogue, view.weeks, now) or ()
        if all(
            (end is not None and end <= first) or (start is not None and start > last)
            for start, end in window
        ):
            return (
                f"{part}: no call lies in its range: the calls run from "
                f"{first.astimezone(zone).isoformat()} to "
                f"{last.astimezone(zone).isoformat()}.",
                False,
            )
        return None, True

    def span(self) -> tuple[datetime | None, datetime | None]:
        """The first and the last moment of the calls, a Turn's where it
        stands in for its own."""
        calls = self.db.execute(
            select(func.min(Call.completed_at), func.max(Call.completed_at))
        ).one()
        moment = func.coalesce(Turn.ended_at, Turn.started_at)
        turns = self.db.execute(select(func.min(moment), func.max(moment))).one()
        firsts = [one for one in (calls[0], turns[0]) if one is not None]
        lasts = [one for one in (calls[1], turns[1]) if one is not None]
        return min(firsts, default=None), max(lasts, default=None)

    def conversations(self, calls: Collection[Value]) -> dict[Value, Conversation]:
        """The conversation of each Call among `calls`, by the Call's key."""
        found = self.db.execute(
            select(Call.id, Transcript.id, conversation_name(Transcript.__table__))
            .join(Transcript, Transcript.id == Call.transcript_id)
            .where(Call.id.in_([call for call in calls if call is not None]))
        ).all()
        return {row[0]: Conversation(row[1], row[2]) for row in found}


def capped(
    found: ViewInWords, budget: int, size: Callable[[ViewInWords], int]
) -> ViewInWords:
    """`found` within `budget` bytes as `size` measures it: the leading rows
    the things asked for did not name cut first, from the last, then the
    color's values, from the smallest, then the markers, the earliest first,
    then the rows the things named, from the last, each cut named.

    Raises:
        StateRefusedException: the answer is past `budget` with all of them
            cut, the view's own parts, which no cut reaches, too large: the
            refusal says how many bytes they take and that fewer measures
            fit
    """
    answer = _cut(found, budget, size)
    if (taken := size(answer)) <= budget:
        return answer
    own = size(replace(answer, cut=()))
    raise refused(
        [
            Fault(
                part="&".join(f"m={one.key}" for one in found.measures),
                kind="m",
                wrong=(
                    "the view's own parts, its address, its line, its scope, its "
                    f"measures with their definitions and its notes, take {own} "
                    "bytes, and no answer cuts them: with every row, value of the "
                    f"color and marker cut, the answer takes {taken}, past its "
                    f"{budget}"
                ),
                allowed="Fewer measures fit",
            )
        ]
    )


def _cut(
    found: ViewInWords, budget: int, size: Callable[[ViewInWords], int]
) -> ViewInWords:
    return within(
        found,
        budget,
        size,
        (
            Cut(
                lambda one: sum(not row.named for row in one.rows),
                lambda one, count: _rows_cut(one, False, count, budget),
            ),
            Cut(
                lambda one: 0 if one.color is None else len(one.color.values),
                lambda one, count: _color_cut(one, count, budget),
            ),
            Cut(
                lambda one: len(one.markers or ()),
                lambda one, count: _markers_cut(one, count, budget),
            ),
            Cut(
                lambda one: sum(row.named for row in one.rows),
                lambda one, count: _rows_cut(one, True, count, budget),
            ),
        ),
    )


def _rows_cut(found: ViewInWords, named: bool, count: int, budget: int) -> ViewInWords:
    """`found` with the last `count` of its rows the things asked for named,
    or of those they did not, cut, saying so, and naming the ranks of the
    other kind that stay between them."""
    among = [row for row in found.rows if row.named == named]
    cut = among[-count:]
    gone = {row.rank for row in cut}
    which = "rows the things asked for named" if named else "leading rows"
    kept = [
        str(row.rank)
        for row in found.rows
        if row.rank not in gone and cut[0].rank < row.rank < cut[-1].rank
    ]
    but = f" but rank{'s' if len(kept) > 1 else ''} {listed(kept)}" if kept else ""
    return replace(
        found,
        rows=tuple(row for row in found.rows if row.rank not in gone),
        cut=(
            *found.cut,
            f"{'things' if named else 'rows'}: the {which} from rank {cut[0].rank} "
            f"on{but}, {count} of them, past the answer's {budget} bytes",
        ),
    )


def _color_cut(found: ViewInWords, count: int, budget: int) -> ViewInWords:
    """`found` with the `count` smallest of the color's values told cut,
    counted among those it has besides them, saying so."""
    color = found.color
    assert color is not None
    return replace(
        found,
        color=replace(color, values=color.values[:-count], more=color.more + count),
        cut=(
            *found.cut,
            f"color: {count} of its values told, the smallest, past the answer's "
            f"{budget} bytes",
        ),
    )


def _markers_cut(found: ViewInWords, count: int, budget: int) -> ViewInWords:
    """`found` with its `count` earliest markers cut, saying so."""
    assert found.markers is not None
    return replace(
        found,
        markers=found.markers[count:],
        cut=(
            *found.cut,
            f"markers: the {count} earliest, past the answer's {budget} bytes",
        ),
    )


def asked(found: Rows, catalogue: Catalogue, things: Sequence[str], rows: int) -> Asked:
    """The rows of `found` an answer tells: the leading `rows` of them and
    those `things` name, each `<dimension>:<key>`."""
    named, notes = _named(found, part_of(catalogue, found.by), things)
    return Asked(
        rows=tuple(
            (rank, row)
            for rank, row in enumerate(found.rows, start=1)
            if rank <= rows or rank in named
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
        markers=found.markers if on_a_line(found.by) else None,
        colored=next(
            (panel.measure.key for panel in found.panels if panel.measure.stacks), None
        ),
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
                _drill(read, catalogue, row.key, conversations.get(row.key)),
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
        notes=(*view.address.notes, *told.notes),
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
    state: State, catalogue: Catalogue, key: Value, conversation: Conversation | None
) -> str | None:
    """The address of the view a click on the row of `key` gives, a Call's
    in `conversation`; none over time, whose rows are spans of it."""
    opened: State | None
    if state.presentation == "time":
        opened = None
    elif _of_calls(state):
        opened = read_in(state, key, None if conversation is None else conversation.key)
    else:
        opened = drilled(state, catalogue, key)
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


def figure(value: float) -> float:
    """A figure rounded to four significant digits, a whole one written
    whole."""
    if value == 0:
        return 0
    rounded = round(value, max(0, 3 - floor(log10(abs(value)))))
    return int(rounded) if rounded == int(rounded) else rounded


def _figure(value: float | None) -> float | None:
    return None if value is None else figure(value)


def shown(catalogue: Catalogue, state: State, by: Dimension, time: Time) -> str:
    """The view in one line of words: its measures, its By but over time,
    where it plays no part, how it is drawn, its time and its color."""
    measures = listed([named(catalogue, measure) for measure in state.measures])
    drawn = PRESENTED[state.presentation]
    if state.presentation == "time" and state.axis is not None:
        drawn += f" by {catalogue.dimension(state.axis).label.lower()}"
    else:
        measures += f" by {by.label}"
    color = (
        ""
        if state.color is None
        else f", colored by {_color_label(catalogue, state.color)}"
    )
    return f"{measures}, {drawn}, {timed(catalogue, state.time, time)}{color}"


def named(catalogue: Catalogue, measure: Measure) -> str:
    """A measure's name in words: its figure's label with its aggregate and
    its grain, or its ratio's label."""
    if isinstance(measure, RatioKey):
        return catalogue.ratio(measure.key).label
    if not isinstance(measure, Simple):
        return dec(measure.name)
    figure_ = catalogue.figure(measure.figure)
    aggregate = next(
        one for one in catalogue.aggregates if one.key == measure.aggregate
    ).label.lower()
    if measure.grain is not None:
        aggregate += f" per {_grain(catalogue, measure.grain)[0]}"
    return f"{figure_.label} ({aggregate})"


def definition(catalogue: Catalogue, measure: Measure) -> str:
    """What a measure is: a figure's line, its aggregate over its items and
    the rows its filters keep; a ratio's line, its numerator and its
    denominator."""
    if isinstance(measure, Simple):
        figure_ = catalogue.figure(measure.figure)
        aggregate = next(
            one for one in catalogue.aggregates if one.key == measure.aggregate
        )
        items = (
            _grain(catalogue, measure.grain)[1]
            if measure.grain is not None
            else catalogue.fact(figure_.fact).many
        )
        line = aggregate.line[0].lower() + aggregate.line[1:]
        text = (
            f"{_unstopped(figure_.line)}. {aggregate.label} over the {items}: {line}."
        )
        if measure.filters:
            kept = listed([_filtered(catalogue, one) for one in measure.filters])
            text += f" Only the rows where {kept}."
        return text
    if isinstance(measure, RatioKey):
        ratio = catalogue.ratio(measure.key)
        line = f"{_unstopped(ratio.line)}. " if ratio.line else ""
        return f"{line}{ratio.numerator} over {ratio.denominator}."
    return f"{simple_key(measure.numerator)} over {simple_key(measure.denominator)}."


def _unstopped(line: str) -> str:
    """A declared line without its own closing full stop, which a labeller
    may write and the definition adds after it."""
    return line.removesuffix(".")


def scope(catalogue: Catalogue, state: State) -> tuple[str, ...]:
    """What the view keeps and marks, in words: its focus, its drill levels,
    its chips and the quick filters on."""
    found: list[str] = []
    if state.focus is not None:
        found.append(_focus(catalogue, state.focus))
    found.extend(_level(catalogue, level) for level in state.levels)
    found.extend(_chip(catalogue, chip) for chip in state.chips)
    quick_filters = {one.key: one.label for one in catalogue.quick_filters}
    found.extend(
        f"The quick filter {quick_filters.get(key, key)}" for key in state.quick_filters
    )
    return tuple(found)


def timed(catalogue: Catalogue, written: Time, time: Time) -> str:
    """The time a view reads, in words: a range by its label, else the
    range as written, its quota weeks by when they start."""
    if isinstance(written, Preset):
        return next(
            one.label for one in catalogue.ranges if one.key == written.key
        ).lower()
    zone = ZoneInfo(catalogue.zone)
    if isinstance(time, Weeks):
        starts = [start.astimezone(zone).isoformat() for start in time.starts]
        if len(starts) == 1:
            return f"the quota week from {starts[0]}"
        return f"{len(starts)} quota weeks, from {starts[0]}"
    assert isinstance(time, Between)
    return f"from {_bound(time.start, 'the start')} to {_bound(time.end, 'now')}"


def value_words(dimension: Dimension, value: Value, zone: ZoneInfo) -> str:
    """A value in words: its closed list's name, an instant in the zone, else
    as a state writes it, decoded; none as its dimension labels none."""
    if value is None:
        return dimension.null
    if dimension.values is not None:
        for one in dimension.values:
            if one.code == str(value):
                return one.name
    if isinstance(value, datetime):
        return value.astimezone(zone).isoformat()
    return dec(write_value(value))


def token(dimension: Dimension, value: Value) -> str:
    """A value as a token, `<dimension>:<key>`, the form a state's focus
    writes a thing in."""
    return f"{dimension.key}:{write_value(value)}"


def _named(
    found: Rows, part: Dimension, things: Sequence[str]
) -> tuple[set[int], list[str]]:
    """The ranks of the rows `things` name, a key written percent-encoded
    or not, and a note for each one that names none."""
    ranks = {
        dec(write_value(row.key)): rank for rank, row in enumerate(found.rows, start=1)
    }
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
            notes.append(f"things={thing}: no row of the view holds it.")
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


def _grain(catalogue: Catalogue, key: str) -> tuple[str, str]:
    """A grain's nouns, of one item and of many."""
    grain = next(one for one in catalogue.grains if one.key == key)
    return grain.one, grain.many


def _bound(bound: Bound | None, open_: str) -> str:
    if bound is None:
        return open_
    if isinstance(bound, datetime):
        return bound.strftime("%Y-%m-%d %H:%M")
    assert isinstance(bound, date)
    return bound.isoformat()


def _color_label(catalogue: Catalogue, key: str) -> str:
    if key == TOKEN_KIND:
        return "token kind"
    return catalogue.dimension(key).label


def _values(
    catalogue: Catalogue, dimension_key: str, values: Sequence[Value]
) -> tuple[Dimension, str]:
    dimension = catalogue.dimension(dimension_key)
    zone = ZoneInfo(catalogue.zone)
    return dimension, listed(
        quoted(value_words(dimension, value, zone) for value in values), "or"
    )


def _filtered(catalogue: Catalogue, one: Filter) -> str:
    dimension, values = _values(catalogue, one.dimension, one.values)
    return f"{dimension.label} is {'not ' if one.negated else ''}{values}"


def _focus(catalogue: Catalogue, focus: Focus) -> str:
    dimension = catalogue.dimension(focus.dimension)
    return (
        f"Opened on the {dimension.one or dimension.label} "
        f"{token(dimension, focus.key)}"
    )


def _level(catalogue: Catalogue, level: Level) -> str:
    dimension, values = _values(catalogue, level.dimension, [level.value])
    return f"Drilled into {dimension.label} {values}"


def _chip(catalogue: Catalogue, chip: Chip) -> str:
    kept = "Marks" if chip.marked else "Keeps"
    if isinstance(chip, Pin):
        dimension, values = _values(catalogue, chip.dimension, chip.values)
        negated = "not " if chip.negated else ""
        return f"{kept} the rows where {dimension.label} is {negated}{values}"
    if isinstance(chip, OnRows):
        return (
            f"{kept} the rows whose {named(catalogue, chip.measure)} is "
            f"{OPERATORS[chip.operator]} {chip.number:g}"
        )
    if isinstance(chip, OnItems):
        one, _ = (
            _grain(catalogue, chip.measure.grain)
            if chip.measure.grain is not None
            else (catalogue.fact(catalogue.figure(chip.measure.figure).fact).one, "")
        )
        negated = "not " if chip.negated else ""
        return (
            f"{kept} the rows of each {one} whose {named(catalogue, chip.measure)} "
            f"is {negated}{OPERATORS[chip.operator]} {chip.number:g}"
        )
    return f"{kept} the rows whose first measure is an outlier among them"
