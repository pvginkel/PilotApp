"""What a view shows, in words, for a data tool (F150.17, F150.20): the
screen's own answer read down its one path, the rows', the series' or the
lanes' as the state draws it, and told in words, under the rules every data
tool's answer holds to.

- A series' rows are its points in the axis's order, each a panel's
  baseline the median the panel draws, over its points or its dots, with
  the band's latest value where it draws one, and the markers in range; the
  lanes' rows are its lanes in the order they began, each with its span,
  the color the one their runs are drawn in. A series past its limit tells
  the points it draws, the latest, each by its rank among all of them, and a
  note says how many it leaves out.

- Times are in the catalogue's zone with their offset, never instants in
  UTC; a duration is a number of seconds, as the figures in seconds are.
- `as_of` is the end of the collector's last walk, none before a first one.
- `address` is the view read in its normal form, its time range fixed as it
  stands at the call (`planner.fixed`), so that a link shows the time the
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

from collections.abc import Callable, Collection, Sequence
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.dashboard.address import AddressService, View
from app.dashboard.cap import Cut, within
from app.dashboard.catalogue import Catalogue
from app.dashboard.counts import CountsService, Values
from app.dashboard.lanes import LanesService
from app.dashboard.planner import fixed
from app.dashboard.planner import window as window_of
from app.dashboard.reading import READER
from app.dashboard.refusal import Fault, listed, nearest, refused
from app.dashboard.rows import RowsService
from app.dashboard.series import SeriesService
from app.dashboard.state import (
    Pin,
    Preset,
    Simple,
    Value,
    Weeks,
    chip_key,
    dec,
    measure_key,
    time_key,
    write_value,
)
from app.dashboard.words_state import token, value_words
from app.dashboard.words_view import (
    Conversation,
    ViewInWords,
    _of_calls,
    asked,
    drawn_lanes,
    drawn_rows,
    drawn_series,
    few,
    in_words,
)
from app.models import Call, Turn
from app.services.walk_service import latest_walk_end

ROWS = 10
"""The leading rows an answer carries where the call names no number."""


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
        told = asked(drawn, view.catalogue, things, rows)
        conversations = (
            self.conversations(view.catalogue, [row.key for _, row in told.rows])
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

    def conversations(
        self, catalogue: Catalogue, calls: Collection[Value]
    ) -> dict[Value, Conversation]:
        """The conversation of each Call among `calls`, by the Call's key."""
        naming = catalogue.dimension(READER).naming
        assert naming is not None
        key = Call.__table__.c.transcript_id
        found: Sequence[Any] = self.db.execute(
            select(key, naming(key), func.array_agg(Call.id))
            .where(Call.id.in_([call for call in calls if call is not None]))
            .group_by(key)
        ).all()
        return {
            call: Conversation(key, name) for key, name, held in found for call in held
        }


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
