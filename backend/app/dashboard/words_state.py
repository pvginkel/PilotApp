"""A view's state in words (`words`): a measure's name, the unit its
figures are in and its definition; a value, its token and a value named; a
figure rounded; and the view in one line, its scope and its time."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from math import floor, log10
from zoneinfo import ZoneInfo

from app.dashboard.catalogue import Catalogue, Dimension, Format
from app.dashboard.refusal import listed, quoted
from app.dashboard.state import (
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
    State,
    Time,
    Value,
    Weeks,
    dec,
    simple_key,
    write_value,
)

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

OPERATORS = {
    "gt": "above",
    "ge": "at least",
    "lt": "below",
    "le": "at most",
}


@dataclass(frozen=True)
class Named:
    """A value named: its token, `<dimension>:<key>`, and its label."""

    token: str
    label: str


def figure(value: float) -> float:
    """A figure rounded to four significant digits, a whole one written
    whole."""
    if value == 0:
        return 0
    rounded = round(value, max(0, 3 - floor(log10(abs(value)))))
    return int(rounded) if rounded == int(rounded) else rounded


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
