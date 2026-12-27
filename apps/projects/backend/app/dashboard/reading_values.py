"""The reader's first layer: the faults a state's parts have, a value read
by its dimension, and the time (`reading._Reader`).

A value is read by the type of its dimension's path: a whole number, an id,
a date, an instant with its zone, or a text; a dimension with a closed list
takes its codes alone, and the quota week the instant a week the record
holds starts at.
"""

from __future__ import annotations

import re
import uuid
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from typing import Literal

from sqlalchemy import Date, DateTime, Integer, Uuid

from app.dashboard.catalogue import Catalogue, Dimension
from app.dashboard.refusal import Fault, listed, nearest, refused
from app.dashboard.state import (
    NULL,
    Between,
    Bound,
    Preset,
    Time,
    Value,
    Weeks,
    dec,
    instant,
)
from app.services.quota_week_service import Period, label

WEEK = "qweek"
"""The dimension whose value is a quota week, by the instant it starts."""

Kind = Literal["integer", "id", "date", "instant", "text"]

_VALUES_CALL = 'describe_data("values", dimension="{}")'
"""The data tool's call that lists a dimension's values."""

_BOUND = re.compile(r"\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}(?::\d{2})?)?")
_WHOLE = re.compile(r"-?\d+")
_LABEL = re.compile(r"(\d{4})-W(\d{2})")


@dataclass(frozen=True)
class _Part:
    at: int
    written: str
    key: str
    value: str


class ValuesLayer:
    """Keeps the faults of a state's parts, and reads its values and its time."""

    def __init__(
        self, catalogue: Catalogue, weeks: Sequence[Period], alone: bool = False
    ) -> None:
        self.catalogue = catalogue
        self.alone = alone
        self.weeks = tuple(weeks)
        self.starts = {week.starts_at: week for week in self.weeks}
        self.dimensions = {
            dimension.key: dimension for dimension in catalogue.dimensions
        }
        self.figures = {figure.key: figure for figure in catalogue.figures}
        self.grains = {grain.key: grain for grain in catalogue.grains}
        self.faults: list[tuple[int, Fault]] = []
        self.notes: list[str] = []
        self.kinds: dict[str, Kind] = {}

    # ------------------------------------------------------------ faults

    def fault(
        self,
        part: _Part,
        wrong: str,
        near: Iterable[str] = (),
        allowed: str | None = None,
    ) -> None:
        self.faults.append(
            (part.at, Fault(part.written, part.key, wrong, tuple(near), allowed))
        )

    def faulted(self, key: str) -> bool:
        """Whether the part `key` faulted already: a check that leans on it
        is skipped, so that the refusal names no part that is right."""
        return any(fault.kind == key for _, fault in self.faults)

    def done(self) -> None:
        if self.faults:
            ordered = sorted(self.faults, key=lambda fault: fault[0])
            raise refused([fault for _, fault in ordered])

    def decoded(self, part: _Part, written: str) -> str | None:
        try:
            return dec(written)
        except ValueError:
            self.fault(
                part,
                f'"{written}" holds a "%" that encodes no character',
                allowed="A value's reserved characters are percent-encoded, "
                "as in %2C for a comma",
            )
            return None

    # ------------------------------------------------------------ values

    def kind(self, dimension: Dimension) -> Kind:
        if dimension.key not in self.kinds:
            offered = self.catalogue.offered(dimension.key)
            found: Kind = "text"
            if offered:
                row = self.catalogue.row(self.catalogue.fact(offered[0]))
                written = dimension.path(row).type
                if isinstance(written, Integer):
                    found = "integer"
                elif isinstance(written, Uuid):
                    found = "id"
                elif isinstance(written, DateTime):
                    found = "instant"
                elif isinstance(written, Date):
                    found = "date"
            self.kinds[dimension.key] = found
        return self.kinds[dimension.key]

    def value(
        self, part: _Part, dimension: Dimension, written: str
    ) -> tuple[bool, Value]:
        """A value of `dimension` as written, and whether it reads."""
        if written == NULL:
            return True, None
        text = self.decoded(part, written)
        if text is None:
            return False, None
        kind = self.kind(dimension)
        if dimension.values is not None:
            codes = [value.code for value in dimension.values]
            if text not in codes:
                self.fault(
                    part,
                    f'"{text}" is no value of {dimension.key}',
                    _near_value(text, dimension),
                    _values_allowed(dimension.key, codes),
                )
                return False, None
            return True, int(text) if kind == "integer" else text
        if dimension.key == WEEK:
            week = self.week(part, text)
            return week is not None, week
        return self.typed(part, dimension.key, kind, text)

    def typed(self, part: _Part, key: str, kind: Kind, text: str) -> tuple[bool, Value]:
        if kind == "integer":
            if _WHOLE.fullmatch(text):
                return True, int(text)
            self.fault(part, f'{key} takes a whole number, not "{text}"')
        elif kind == "id":
            try:
                return True, uuid.UUID(text)
            except ValueError:
                self.fault(part, f'{key} takes an id, a UUID, not "{text}"')
        elif kind == "date":
            try:
                return True, date.fromisoformat(text)
            except ValueError:
                self.fault(part, f'{key} takes a date, YYYY-MM-DD, not "{text}"')
        elif kind == "instant":
            moment = _instant(text)
            if moment is not None:
                return True, moment
            self.fault(
                part,
                f"{key} takes an instant with its offset, as in "
                f'2026-11-19T10:00:00Z, not "{text}"',
            )
        else:
            return True, text
        return False, None

    def week(self, part: _Part, text: str) -> datetime | None:
        moment = _instant(text)
        if moment is not None and moment in self.starts:
            return moment
        near: list[str] = []
        labelled = _LABEL.fullmatch(text)
        if labelled:
            named = (int(labelled[1]), int(labelled[2]))
            near = [
                instant(week.starts_at)
                for week in self.weeks
                if label(week.starts_at, week.ends_at) == named
            ]
            wrong = (
                f'"{text}" is a quota week\'s label, which two weeks may share, '
                "not its key"
            )
        else:
            if moment is not None:
                near = [
                    instant(week.starts_at)
                    for week in self.weeks
                    if week.starts_at <= moment < week.ends_at
                ]
            wrong = f'"{text}" is no quota week\'s key'
        example = instant(self.weeks[0].starts_at) if self.weeks else None
        self.fault(
            part,
            wrong,
            near,
            "A quota week's key is the instant it starts"
            + (f", as in {example}" if example else ""),
        )
        return None

    # ------------------------------------------------------------ time

    def time(self, part: _Part) -> Time | None:
        head, *rest = part.value.split(",")
        if head == "wk":
            starts = []
            for written in rest:
                text = self.decoded(part, written)
                if text is not None and (week := self.week(part, text)) is not None:
                    starts.append(week)
            if not rest:
                self.fault(part, "wk names no quota week")
            return Weeks(tuple(sorted(set(starts))))
        if head == "c":
            if len(rest) != 2:
                self.fault(part, "c takes two bounds, its start and its end")
                return None
            (read_start, start), (read_end, end) = (
                self.bound(part, written) for written in rest
            )
            if not any(rest):
                self.fault(part, "c names neither a start nor an end")
            elif start is not None and end is not None and _start(start) >= _end(end):
                self.fault(part, "the range ends before it starts")
            if not (read_start and read_end):
                return None
            return Between(start, end)
        keys = [time_range.key for time_range in self.catalogue.ranges]
        if head not in keys or rest:
            self.fault(
                part,
                f'"{part.value}" is no time range',
                nearest(part.value, keys),
                f"A range is {listed(keys, 'or')}",
            )
            return None
        return Preset(head)

    def bound(self, part: _Part, written: str) -> tuple[bool, Bound | None]:
        """A bound as written, none where it is left open, and whether it
        reads."""
        text = self.decoded(part, written)
        if text is None:
            return False, None
        if not text:
            return True, None
        if _BOUND.fullmatch(text):
            try:
                if len(text) == 10:
                    return True, date.fromisoformat(text)
                return True, datetime.fromisoformat(text.replace(" ", "T"))
            except ValueError:
                pass
        self.fault(
            part,
            f'"{text}" is no date or time',
            allowed="A bound reads YYYY-MM-DD, or YYYY-MM-DDTHH:MM[:SS] with a "
            f"time of day, in {self.catalogue.zone}",
        )
        return False, None


def _instant(text: str) -> datetime | None:
    try:
        moment = datetime.fromisoformat(text)
    except ValueError:
        return None
    return moment if moment.tzinfo is not None else None


def _start(bound: Bound) -> datetime:
    if isinstance(bound, datetime):
        return bound
    return datetime.combine(bound, datetime.min.time())


def _end(bound: Bound) -> datetime:
    if isinstance(bound, datetime):
        return bound
    return datetime.combine(
        date.fromordinal(bound.toordinal() + 1), datetime.min.time()
    )


def _near_value(text: str, dimension: Dimension) -> tuple[str, ...]:
    """A closed list's codes nearest the text, by their codes or their
    names."""
    values = dimension.values or ()
    by_code = nearest(text, [value.code for value in values])
    by_name = nearest(text, [value.name for value in values])
    named = {value.name: value.code for value in values}
    return tuple(dict.fromkeys([*by_code, *(named[name] for name in by_name)]))[:3]


def _values_allowed(key: str, codes: Sequence[str]) -> str:
    if len(codes) <= 12:
        return f"The values of {key} are {listed(list(codes))}"
    return _VALUES_CALL.format(key) + " lists them"
