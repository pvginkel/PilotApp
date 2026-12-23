"""What a row opens (F150.17): the By a click on it moves to.

- A part's row opens the parts one level down, its part's `next`, or its
  `next_null` from the row with none. A part with a `next_held` opens that
  one where the row's value holds one in the view's time, else `next`: a
  project its units of the widest kind of work, and where it has none its
  Pilot sessions. What the view's chips and quick filters keep changes
  nothing of it.
- An attribute's row opens the attribute's `next`, else the parts' level
  under the drill stack: the level under its last, the top part with none.
- A row of a time is a span of it, which opens no By; nor does a row of a part
  with nothing below it, a Call.

Which values hold one is read from the record (`drill.opening`); the
reader, which reads none, takes no value to hold any.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from app.dashboard.catalogue import Catalogue
from app.dashboard.state import Level, Value

TOP = "project"
"""The By of the parts' top level, under no drill level."""

Placed = tuple[str, Value]
"""A value of a part, after the part's key."""


@dataclass(frozen=True)
class Opens:
    """What each row opens under `catalogue` in a view's time, `holding` the
    values that hold one of their part's `next_held` there."""

    catalogue: Catalogue
    holding: frozenset[Placed] = frozenset()

    def below(self, part: str, value: Value) -> str | None:
        """The part one level below `value` of `part`, none its row with
        none; none where nothing is below it."""
        dimension = self.catalogue.dimension(part)
        if value is None and dimension.next_null is not None:
            return dimension.next_null
        if (part, value) in self.holding:
            return dimension.next_held
        return dimension.next

    def under(self, levels: Sequence[Level]) -> str:
        """The By of the parts' level under the drill stack."""
        if not levels:
            return TOP
        last = levels[-1]
        return self.below(last.dimension, last.value) or last.dimension

    def row(self, by: str, value: Value, levels: Sequence[Level]) -> str | None:
        """The By a click on the row of `value` moves to, among rows by the
        dimension `by` under the drill stack, `value` none on the row with
        none; none where it moves to none."""
        dimension = self.catalogue.dimension(by)
        if dimension.group == "time":
            return None
        if dimension.group == "attribute":
            return dimension.next or self.under(levels)
        return self.below(dimension.base or by, value)
