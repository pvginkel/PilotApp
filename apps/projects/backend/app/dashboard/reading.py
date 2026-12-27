"""The reader of a view's state (F154.1, F154.2): one path for the screen and
a tool alike. A state as the URL writes it is read part by part and checked
against the catalogue in every part; a state with faults is refused with
every fault at once (`StateRefusedException`), and one with none gives its
`State`, which `state.write` writes back in its normal form.

What a state names by key and is gone, a quick filter or a ratio, is dropped
with a note. What is no word of the language is a fault, and so is a part
the view cannot have, which the mockup's page settles silently: a
presentation its By lacks, a call selected outside the reader, values lit
with no color. A By that is a time or an order dimension is read as the
mockup reads it: over time at that grain, or its part in order.
"""

from __future__ import annotations

import math
import re
from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import Literal, cast

from app.dashboard.catalogue import Catalogue
from app.dashboard.facts import read_event_key
from app.dashboard.reading_measures import MeasuresLayer
from app.dashboard.reading_values import _VALUES_CALL, _near_value, _Part
from app.dashboard.refusal import listed, nearest
from app.dashboard.state import (
    DIRECTIONS,
    DOTS,
    NO_COLOR,
    NULL,
    OPERATORS,
    OTHERS,
    OWN_COLUMNS,
    PARTS,
    PREFIX,
    REPEATED,
    SWITCHES,
    TOKEN_KIND,
    Chip,
    Draw,
    Focus,
    Item,
    Level,
    Lit,
    Measure,
    OnItems,
    OnRows,
    Others,
    Outliers,
    Pin,
    Preset,
    Roll,
    Selected,
    Simple,
    Sort,
    State,
    enc,
    measure_key,
    write_value,
)
from app.services.quota_week_service import Period

EVENT_KIND = "event_kind"
"""The dimension whose values are the kinds of event a state draws."""

READER = "conversation"
"""The grain whose item opens in the reader, where a call is selected."""


@dataclass(frozen=True)
class Checked:
    """A state read and checked: what it means, and a note for each part
    it dropped; `under` whether it names a time as its By, which is then the
    parts' level under its drill."""

    state: State
    notes: tuple[str, ...]
    under: bool = False


def split(written: str) -> list[tuple[str, str, str]]:
    """A state's parts as written, each with its key and its value; an
    address's `#dash/` before it read off."""
    if written.startswith(PREFIX):
        written = written[len(PREFIX) :]
    parts = []
    for part in written.split("&"):
        if part:
            key, _, value = part.partition("=")
            parts.append((part, key, value))
    return parts


def is_entry(written: str) -> bool:
    """Whether a state is an entry: its focus alone, which the app's way
    into the dashboard writes and the server fills in."""
    parts = split(written)
    return len(parts) == 1 and parts[0][1] == "f" and "=" in parts[0][0]


def read(written: str, catalogue: Catalogue, weeks: Sequence[Period]) -> Checked:
    """The state `written` means under `catalogue`, the quota weeks those the
    record holds in the order they start; `StateRefusedException` where it has a
    fault."""
    return _Reader(catalogue, weeks).read(written)


def read_simple(written: str, catalogue: Catalogue, weeks: Sequence[Period]) -> Simple:
    """One measure of a figure as a state writes it, a ratio's side among
    them; `StateRefusedException` where it has a fault."""
    reader = _Reader(catalogue, weeks)
    part = _Part(0, f"m={written}", "m", written)
    simple = reader.simple(part, written)
    reader.done()
    assert simple is not None
    return simple


def read_chip(written: str, catalogue: Catalogue, weeks: Sequence[Period]) -> Chip:
    """One chip as a state writes it, a quick filter's condition among them;
    `StateRefusedException` where it has a fault, a ratio by a key that is
    gone among them, since a chip alone has nothing to drop it from."""
    reader = _Reader(catalogue, weeks, alone=True)
    chip = reader.chip(_Part(0, f"c={written}", "c", written))
    reader.done()
    assert chip is not None
    return chip


class _Reader(MeasuresLayer):
    # ------------------------------------------------------------ the state

    def read(self, written: str) -> Checked:
        parts = self.parts(written)
        one = {
            key: found[0]
            for key, found in parts.items()
            if key not in REPEATED and found
        }
        levels = tuple(
            level
            for part in parts.get("dr", [])
            if (level := self.level(part)) is not None
        )
        by, presentation, axis = self.presented(one, levels)
        measures, gone = self.measures(parts.get("m", []))
        state = State(
            time=(self.time(one["t"]) if "t" in one else None) or Preset("qw"),
            by=by,
            presentation=presentation,
            axis=axis,
            measures=measures,
            levels=levels,
            chips=tuple(
                chip
                for part in parts.get("c", [])
                if (chip := self.chip(part)) is not None
            ),
            quick_filters=self.quick_filters(one["b"]) if "b" in one else (),
            color=self.color(one["col"]) if "col" in one else None,
        )
        state = replace(
            state,
            sort=self.sort(one["o"], state.measures, gone) if "o" in one else None,
            drawer=self.drawer(one["d"]) if "d" in one else False,
            selected=self.selected(one["sel"], state) if "sel" in one else None,
            item_grain=self.grain_named(one["ig"]) if "ig" in one else None,
            item=self.item(one["it"]) if "it" in one else None,
            focus=self.focus(one["f"]) if "f" in one else None,
            relative=self.relative(one["rel"]) if "rel" in one else False,
            markers=self.markers(one["mk"]) if "mk" in one else None,
            draw=self.draw(one["dw"]) if "dw" in one else Draw(),
            roll=self.roll(one["roll"]) if "roll" in one else Roll(),
            lit=self.lit(one["lit"], state.color) if "lit" in one else None,
            events=self.events(one["ev"]) if "ev" in one else None,
            zoom=self.zoom(one["z"]) if "z" in one else None,
        )
        if "call" in one:
            state = replace(state, call=self.call(one["call"], state.item))
        self.done()
        named = self.dimensions[one["by"].value] if "by" in one else None
        return Checked(
            state,
            tuple(self.notes),
            under=named is not None and named.group == "time",
        )

    def parts(self, written: str) -> dict[str, list[_Part]]:
        parts: dict[str, list[_Part]] = {}
        for at, (whole, key, value) in enumerate(split(written)):
            part = _Part(at, whole, key, value)
            if "=" not in whole:
                self.fault(
                    replace(part, key="part"),
                    f'"{whole}" has no "="',
                    allowed="A part reads <key>=<value>, as in by=project",
                )
            elif key not in PARTS:
                self.fault(
                    replace(part, key="part"),
                    f'"{key}" is no part of a state',
                    nearest(key, PARTS),
                )
            else:
                parts.setdefault(key, []).append(part)
        for key, found in parts.items():
            if key not in REPEATED and len(found) > 1:
                for part in found[1:]:
                    self.fault(
                        part,
                        f"{key} stands {len(found)} times, and a state has one",
                    )
        return parts

    # ------------------------------------------------------------ the scope

    def level(self, part: _Part) -> Level | None:
        key, colon, rest = part.value.partition(":")
        if not colon:
            self.fault(part, "a drill level reads <part>:<value>@<dimension>")
            return None
        value, at, drilled_from = (
            rest.rpartition("@") if "@" in rest else (rest, "", "")
        )
        dimension = self.dimensions.get(key)
        parts = self.keys("part")
        if dimension is None or dimension.group != "part":
            if dimension is None:
                self.fault(part, f'"{key}" is no dimension', nearest(key, parts))
            else:
                self.fault(
                    part,
                    f"{key} is no part, and a drill level is a part's value",
                    allowed=f"A filter on it is a chip, c={key}:<value>",
                )
            return None
        if at and drilled_from and drilled_from not in self.dimensions:
            self.fault(
                part,
                f'"{drilled_from}" is no dimension',
                nearest(drilled_from, self.dimensions),
            )
            return None
        ok, read = self.value(part, dimension, value)
        if not ok:
            return None
        return Level(dimension.key, read, drilled_from or None)

    def chip(self, part: _Part) -> Chip | None:
        written = part.value
        marked = negated = False
        while written[:1] in ("~", "!"):
            marked = marked or written[0] == "~"
            negated = negated or written[0] == "!"
            written = written[1:]
        if written.startswith("@"):
            return self.measured(part, written[1:], marked, negated)
        key, colon, values = written.partition(":")
        if not colon:
            self.fault(part, f'"{part.value}" is no chip')
            return None
        dimension = self.filtered(part, key)
        if dimension is None:
            return None
        read = [self.value(part, dimension, value) for value in values.split(",")]
        if not all(ok for ok, _ in read):
            return None
        return Pin(dimension.key, tuple(value for _, value in read), negated, marked)

    def measured(
        self, part: _Part, written: str, marked: bool, negated: bool
    ) -> Chip | None:
        kind, *rest = written.split(",")
        kinds = ("rows", "items", "outliers")
        if kind not in kinds:
            self.fault(
                part,
                f'"@{kind}" is no chip',
                ["@" + near for near in nearest(kind, kinds)],
            )
            return None
        if negated and kind != "items":
            self.fault(
                part,
                f"@{kind} keeps or marks the By's rows, and is never negated",
            )
            return None
        if kind == "outliers":
            if rest:
                self.fault(part, "@outliers takes nothing after it")
                return None
            return Outliers(marked)
        if len(rest) < 3:
            self.fault(part, f"@{kind} reads @{kind},<op>,<number>,<measure>")
            return None
        operator, written_number, *measure = rest
        if operator not in OPERATORS:
            self.fault(
                part,
                f'"{operator}" is no operator',
                nearest(operator, OPERATORS),
                f"An operator is {listed(OPERATORS, 'or')}",
            )
        threshold = _number(written_number)
        if threshold is None:
            self.fault(part, f'"{written_number}" is no number')
        written_measure = ",".join(measure)
        if kind == "rows":
            on_rows = self.measure(part, written_measure, set(), "chip")
            if operator not in OPERATORS or threshold is None or on_rows is None:
                return None
            return OnRows(operator, threshold, on_rows, marked)
        simple = self.simple(part, written_measure)
        if operator not in OPERATORS or threshold is None or simple is None:
            return None
        return OnItems(operator, threshold, simple, negated, marked)

    def quick_filters(self, part: _Part) -> tuple[str, ...]:
        keys = [quick_filter.key for quick_filter in self.catalogue.quick_filters]
        kept = []
        for written in part.value.split(","):
            key = self.decoded(part, written) if written else None
            if key is None:
                continue
            if key in keys:
                kept.append(key)
                continue
            near = nearest(key, keys)
            self.notes.append(
                f'{part.written}: no quick filter has the key "{key}", so it is '
                "dropped."
                + (
                    f" Did you mean {listed([f'"{one}"' for one in near], 'or')}?"
                    if near
                    else ""
                )
            )
        return tuple(sorted(set(kept)))

    def color(self, part: _Part) -> str | None:
        if part.value == NO_COLOR:
            return None
        if part.value == TOKEN_KIND:
            return TOKEN_KIND
        dimension = self.dimensions.get(part.value)
        offered = [*self.keys("part", "attribute"), TOKEN_KIND, NO_COLOR]
        if dimension is None or dimension.group not in ("part", "attribute"):
            self.fault(
                part,
                f'"{part.value}" is no color'
                + (f", being a {dimension.group} dimension" if dimension else ""),
                nearest(part.value, offered),
                "A color is a part, an attribute, token_kind or none",
            )
            return None
        return dimension.key

    def focus(self, part: _Part) -> Focus | None:
        key, colon, written = part.value.partition(":")
        foci = [
            dimension.key for dimension in self.catalogue.dimensions if dimension.focus
        ]
        if not colon:
            self.fault(part, "a focus reads <dimension>:<key>")
            return None
        dimension = self.dimensions.get(key)
        if dimension is None or not dimension.focus:
            self.fault(
                part,
                f'"{key}" is no focus',
                nearest(key, foci),
                f"A focus is {listed(foci, 'or')}",
            )
            return None
        if written == NULL:
            self.fault(part, f"a focus names one {dimension.one or key}, never none")
            return None
        ok, value = self.value(part, dimension, written)
        return Focus(dimension.key, value) if ok else None

    # ------------------------------------------------------------ the drawer

    def sort(
        self, part: _Part, measures: tuple[Measure, ...], gone: set[str]
    ) -> Sort | None:
        direction, comma, written = part.value.partition(",")
        if not comma:
            self.fault(part, "a sort reads <asc|desc>,<column>")
            return None
        column = self.decoded(part, written)
        if direction not in DIRECTIONS:
            self.fault(
                part,
                f'"{direction}" is no direction',
                nearest(direction, DIRECTIONS),
                "A sort is asc or desc",
            )
        if column is None:
            return None
        if column in gone:
            self.notes.append(
                f"{part.written}: the sort is on a measure dropped, so it is "
                "dropped too."
            )
            return None
        columns = [*OWN_COLUMNS, *(measure_key(measure) for measure in measures)]
        if column not in columns:
            quiet = _Reader(self.catalogue, self.weeks)
            read = quiet.measure(_Part(0, "", "m", column), column, set())
            if read is not None and not quiet.faults and measure_key(read) in columns:
                column = measure_key(read)
            else:
                self.fault(
                    part,
                    f'"{column}" is no column of the view',
                    nearest(column, columns),
                    f"Its columns are {listed(columns)}",
                )
                return None
        if direction not in DIRECTIONS:
            return None
        return Sort(cast(Literal["asc", "desc"], direction), column)

    def drawer(self, part: _Part) -> bool:
        if part.value != "items":
            self.fault(part, f'"{part.value}" is no drawer', allowed="d takes items")
        return True

    def selected(self, part: _Part, state: State) -> Selected | None:
        dimension = self.ask(state)
        if dimension is None:
            return None
        ok, value = self.value(part, dimension, part.value)
        return Selected(value) if ok else None

    def grain_named(self, part: _Part) -> str | None:
        if part.value in self.grains:
            return part.value
        self.fault(
            part,
            f'"{part.value}" is no grain',
            nearest(part.value, self.grains),
            f"A grain is {listed(list(self.grains), 'or')}",
        )
        return None

    def item(self, part: _Part) -> Item | None:
        grain, comma, written = part.value.partition(",")
        if not comma:
            self.fault(part, "an item reads <grain>,<its key>")
            return None
        if self.grain_named(replace(part, value=grain)) is None:
            return None
        dimension = self.dimensions.get(grain)
        if dimension is None:
            return self.event(part, grain, written)
        ok, value = self.value(part, dimension, written)
        return Item(grain, value) if ok else None

    def event(self, part: _Part, grain: str, written: str) -> Item | None:
        """An item of the one grain that is a fact's own rows and no part,
        the events: its key, `<kind>:<id>` (`facts.event_key`)."""
        text = self.decoded(part, written)
        if text is None:
            return None
        read = read_event_key(text)
        if read is None:
            self.fault(
                part,
                f'"{text}" is no event\'s key',
                allowed="An event's key reads <kind>:<id>, its kind and the event's id",
            )
            return None
        kinds = [value.code for value in self.dimensions[EVENT_KIND].values or ()]
        if read[0] not in kinds:
            self.fault(
                part,
                f'"{read[0]}" is no kind of event',
                nearest(read[0], kinds),
                _VALUES_CALL.format(EVENT_KIND) + " lists the kinds",
            )
            return None
        return Item(grain, text)

    def call(self, part: _Part, item: Item | None) -> int | None:
        if self.faulted("it"):
            return None
        if item is None or item.grain != READER:
            self.fault(
                part,
                "a call is selected in the reader, which a conversation's item opens",
                allowed="call takes it=conversation,<id> beside it",
            )
            return None
        ok, value = self.typed(part, "call", "integer", part.value)
        return value if ok and isinstance(value, int) else None

    # ------------------------------------------------------------ the look

    def relative(self, part: _Part) -> bool:
        if part.value not in ("0", "1"):
            self.fault(part, f'"{part.value}" is no switch', allowed="rel takes 1")
        return part.value == "1"

    def markers(self, part: _Part) -> tuple[str, ...]:
        if part.value == "none":
            return ()
        offered = [marker.key for marker in self.catalogue.markers]
        kinds = []
        for kind in part.value.split(","):
            if kind in offered:
                kinds.append(kind)
            elif kind:
                self.fault(
                    part,
                    f'"{kind}" is no kind of marker',
                    nearest(kind, offered),
                    f"A kind of marker is {listed(offered, 'or')}",
                )
        return tuple(sorted(set(kinds)))

    def draw(self, part: _Part) -> Draw:
        dots: Literal["all", "out", "none"] | None = None
        switches = dict.fromkeys(SWITCHES, True)
        for written in part.value.split(","):
            name, _, setting = written.partition(":")
            if name == "dots" and setting in DOTS:
                dots = cast(Literal["all", "out", "none"], setting)
            elif name in SWITCHES and setting in ("on", "off"):
                switches[name] = setting == "on"
            elif name == "dots" or name in SWITCHES:
                allowed = listed(DOTS, "or") if name == "dots" else "on or off"
                self.fault(
                    part,
                    f'"{setting}" is no setting of {name}',
                    allowed=f"{name} takes {allowed}",
                )
            else:
                self.fault(
                    part,
                    f'"{name}" is no part of what a series draws',
                    nearest(name, ("dots", *SWITCHES)),
                )
        return Draw(dots, switches["cols"], switches["med"], switches["band"])

    def roll(self, part: _Part) -> Roll:
        written = part.value.split(",")
        if len(written) == 2 and all(re.fullmatch(r"[1-9]\d*", one) for one in written):
            return Roll(int(written[0]), int(written[1]))
        self.fault(
            part,
            f'"{part.value}" is no length of the band',
            allowed="It takes two whole numbers above 0, the items it reads and "
            "the items before it draws",
        )
        return Roll()

    def lit(self, part: _Part, color: str | None) -> tuple[Lit, ...] | None:
        if self.faulted("col"):
            return None
        if color is None:
            self.fault(
                part,
                "lit lights the color's values, and the view has no color",
                allowed="It takes col=<dimension> or col=token_kind beside it",
            )
            return None
        lit: dict[str, Lit] = {}
        for written in part.value.split(","):
            if not written:
                continue
            text = self.decoded(part, written)
            if text is None:
                continue
            if text == Others.WRITTEN:
                lit[enc(Others.WRITTEN)] = OTHERS
            elif color == TOKEN_KIND:
                kinds = self.token_kinds()
                if text in kinds:
                    lit[write_value(text)] = text
                else:
                    self.fault(
                        part,
                        f'"{text}" is no token kind',
                        nearest(text, kinds),
                        f"A token kind is {listed(kinds, 'or')}",
                    )
            else:
                ok, value = self.value(part, self.dimensions[color], written)
                if ok:
                    lit[write_value(value)] = value
        return tuple(lit[key] for key in sorted(lit)) or None

    def token_kinds(self) -> list[str]:
        return list(
            dict.fromkeys(
                kind
                for figure in self.catalogue.figures
                if figure.kinds is not None
                for kind in figure.kinds
            )
        )

    def events(self, part: _Part) -> tuple[tuple[str, bool], ...] | None:
        dimension = self.dimensions[EVENT_KIND]
        codes = [value.code for value in dimension.values or ()]
        drawn: dict[str, bool] = {}
        for written in part.value.split(","):
            if not written:
                continue
            off = written.startswith("-")
            kind = self.decoded(part, written[1:] if off else written)
            if kind is None:
                continue
            if kind not in codes:
                self.fault(
                    part,
                    f'"{kind}" is no kind of event',
                    _near_value(kind, dimension),
                    _VALUES_CALL.format(EVENT_KIND) + " lists the kinds",
                )
                continue
            drawn[kind] = not off
        return tuple(sorted(drawn.items())) or None

    def zoom(self, part: _Part) -> tuple[float, float] | None:
        match [_number(one) for one in part.value.split(",")]:
            case [float() as low, float() as high] if low < high:
                return low, high
        self.fault(
            part,
            f'"{part.value}" is no window',
            allowed="A window is two epoch seconds, the first the earlier",
        )
        return None


def _number(text: str) -> float | None:
    """A number as a state writes it, none where it is no finite one: the
    normal form writes no NaN or infinity."""
    try:
        number = float(text)
    except ValueError:
        return None
    return number if math.isfinite(number) else None
