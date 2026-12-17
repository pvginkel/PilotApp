"""Where a row of a view leads (F150.17): the view a click on it gives, as
the page's click rules it (`frontend/src/lib/dashboard/scope.ts`, `drilled`;
the mockup's `drillPatch` and `openCall`, `design/mockup/dashboard/main.js`).

- A part's row is a level pushed onto the drill stack, the By moving one
  level down, the part's `next`, or its `next_null` from the row with none; a
  level of a dimension the stack holds already replaces it and the levels
  under it. The level keeps what was asked on screen as it was drilled into:
  the By, or a series' order dimension or its grain.
- An attribute's row is a chip that keeps its value, in place of a plain one
  on it, the By moving to the attribute's `next`, else to the parts' level
  under the stack.
- A Call's row opens the dashboard's reader on its conversation, the Call
  selected in it; one with no conversation, the drawer on its calls.
- A drill from a series lands on rows, its sort at its default and the
  drawer's row, its item and the call selected in it let go.
"""

from __future__ import annotations

from dataclasses import replace

from app.dashboard.catalogue import Catalogue
from app.dashboard.facts import CALL
from app.dashboard.planner import asked
from app.dashboard.reading import READER
from app.dashboard.reading_measures import under
from app.dashboard.state import Item, Level, Pin, Selected, State, Value


def drilled(state: State, catalogue: Catalogue, value: Value) -> State | None:
    """The view a click on the By's row of `value` gives, `value` none on the
    row with none; none where the row drills into nothing."""
    by = catalogue.dimension(state.by)
    shown = (
        replace(state, presentation="rows", axis=None)
        if state.presentation in ("order", "time")
        else state
    )
    let_go = replace(
        shown, sort=None, selected=None, item=None, item_grain=None, call=None
    )
    if by.group == "part":
        below = by.next_null if value is None and by.next_null else by.next
        if below is None:
            return None
        held = next(
            (at for at, level in enumerate(state.levels) if level.dimension == by.key),
            len(state.levels),
        )
        level = Level(by.key, value, asked(state, catalogue))
        return replace(let_go, levels=(*state.levels[:held], level), by=below)
    chips = tuple(
        chip
        for chip in state.chips
        if not (
            isinstance(chip, Pin)
            and chip.dimension == by.key
            and not chip.negated
            and not chip.marked
        )
    )
    return replace(
        let_go,
        chips=(*chips, Pin(by.key, (value,))),
        by=by.next or under(state.levels, catalogue),
    )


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
