"""Where a row of a view leads (F150.17): the view a click on it gives, as
the page's click rules it (`frontend/src/lib/dashboard/scope.ts`, `drilled`;
the mockup's `drillPatch` and `openCall`, `design/mockup/dashboard/main.js`).

- A part's row is a level pushed onto the drill stack, the By moving to what
  the row opens (`opens`); a level of a dimension the stack holds already
  replaces it and the levels under it. The level keeps what was asked on
  screen as it was drilled into: the By, or a series' order dimension or its
  grain.
- An attribute's row is a chip that keeps its value, in place of a plain one
  on it, the By moving to what the row opens.
- A Call's row opens the dashboard's reader on its conversation, the Call
  selected in it; one with no conversation, the drawer on its calls.
- A drill from a series in order lands on rows.
- A point over time is a span of time, which opens no By: a quota week's or a
  day's sets the view's time to itself and steps the grain down (the grain's
  `next`); one whose value comes round again, a weekday's or an hour's, is a
  chip that keeps it, in place of a plain one on it, and lands on rows.
- But for a Call's row, a click puts the sort at its default and lets go the
  drawer's row, its item, the call selected in it and the chart's window.

What each row of a view opens is one read of the record (`opening`), of the
values among them that may hold a value of their part's `next_held` in the
view's time.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import replace
from datetime import date, datetime

from sqlalchemy.orm import Session

from app.dashboard import statements as statement
from app.dashboard.catalogue import Catalogue
from app.dashboard.facts import CALL
from app.dashboard.opens import Opens, Placed
from app.dashboard.planner import Plan, Window, asked
from app.dashboard.reading import READER
from app.dashboard.state import (
    Between,
    Chip,
    Item,
    Level,
    Pin,
    Selected,
    State,
    Value,
    Weeks,
)


def asks(catalogue: Catalogue, placed: Iterable[Placed]) -> dict[str, list[Value]]:
    """The values among `placed` that may hold a value of their part's
    `next_held`, by their part."""
    found: dict[str, list[Value]] = {}
    for part, value in placed:
        if value is not None and catalogue.dimension(part).next_held is not None:
            found.setdefault(part, []).append(value)
    return found


def opening(
    db: Session, catalogue: Catalogue, window: Window, placed: Iterable[Placed]
) -> Opens:
    """What rows open in `window`, read on `db` for the values `placed`,
    those a click drills into or that stand above the By."""
    return Opens(
        catalogue,
        frozenset(
            (part, value)
            for part, values in asks(catalogue, placed).items()
            for value in db.scalars(
                statement.holding(
                    catalogue, window, catalogue.dimension(part), tuple(values)
                )
            )
        ),
    )


def rows_opening(
    db: Session,
    catalogue: Catalogue,
    found: Plan,
    levels: Sequence[Level],
    values: Iterable[Value],
) -> Opens:
    """What the rows of the plan `found` open, `values` those of its By,
    under the drill stack: a part's row by its own value, an attribute's with
    no `next` by the stack's last level."""
    by = catalogue.dimension(found.by)
    placed: list[Placed] = []
    if by.group in ("part", "order"):
        placed = [(by.base or by.key, value) for value in values]
    elif by.group == "attribute" and by.next is None:
        placed = [(level.dimension, level.value) for level in levels[-1:]]
    return opening(db, catalogue, found.window, placed)


def drilled(
    state: State, catalogue: Catalogue, value: Value, opens: str | None
) -> State | None:
    """The view a click on the By's row of `value` gives, `value` none on the
    row with none, `opens` the By the row opens; none where it opens none."""
    if opens is None:
        return None
    by = catalogue.dimension(state.by)
    let_go = _let_go(
        replace(state, presentation="rows", axis=None)
        if state.presentation in ("order", "time")
        else state
    )
    if by.group == "part":
        held = next(
            (at for at, level in enumerate(state.levels) if level.dimension == by.key),
            len(state.levels),
        )
        level = Level(by.key, value, asked(state, catalogue))
        return replace(let_go, levels=(*state.levels[:held], level), by=opens)
    return replace(let_go, chips=_keeping(state, by.key, value), by=opens)


def timed(state: State, catalogue: Catalogue, value: Value) -> State:
    """The view a click on the point of `value` gives in a series over time."""
    grain = catalogue.dimension(asked(state, catalogue))
    let_go = _let_go(state)
    if grain.unit is None:
        return replace(
            let_go,
            chips=_keeping(state, grain.key, value),
            presentation="rows",
            axis=None,
        )
    if grain.unit == "quota_week":
        assert isinstance(value, datetime)
        return replace(let_go, time=Weeks((value,)), axis=grain.next)
    assert isinstance(value, date)
    return replace(let_go, time=Between(value, value), axis=grain.next)


def _let_go(state: State) -> State:
    """`state` with what a click on a row drops: the sort, the row the drawer
    lists, its item, the call selected in it and the chart's window."""
    return replace(
        state,
        sort=None,
        selected=None,
        item=None,
        item_grain=None,
        call=None,
        zoom=None,
    )


def _keeping(state: State, dimension: str, value: Value) -> tuple[Chip, ...]:
    """The chips with one that keeps `value` of `dimension`, in place of a
    plain one on it."""
    others = (
        chip
        for chip in state.chips
        if not (
            isinstance(chip, Pin)
            and chip.dimension == dimension
            and not chip.negated
            and not chip.marked
        )
    )
    return (*others, Pin(dimension, (value,)))


def read_in(state: State, call: Value, conversation: Value) -> State:
    """The view a click on the Call `call`'s row gives: the reader on its
    `conversation`, the call selected, or the drawer on its calls where it
    has none."""
    if conversation is None:
        return replace(
            state, drawer=True, selected=Selected(call), item_grain=CALL.key, item=None
        )
    assert isinstance(call, int)
    return replace(
        state,
        drawer=True,
        selected=Selected(call),
        item_grain=None,
        item=Item(READER, conversation),
        call=call,
    )
