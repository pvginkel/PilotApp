"""The color of a series' points (F164.1): each point's largest value of the
view's color, which colors its dot.

- It is judged by one **measure**: the cost, or for a color the Calls lack
  the count of the first fact that offers it, as an event's kind. The token
  kinds color no point, for they split a figure of tokens alone.
- Where a measure of the view reads that measure's fact, the scan of the
  fact reads it too, which already splits its measures by the color. Else it
  is read by a scan of its own, of which the series' points alone are kept,
  for a fact the view does not read may have points the series has not: the
  statement keeps them where an index finds them (`Dimension.narrows`), and
  the process where the statement reads every row either way, as over time.
- The **color's values** are those the measures that stack hold; where none
  does they are the points' own, with that measure's amounts, over every
  point the series has and the row of none. A point is answered the place of
  its largest value among them, that of the values folded where it is one of
  theirs, and none where it is none of them.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

from sqlalchemy.orm import Session

from app.dashboard.address import Address
from app.dashboard.catalogue import COUNT, Catalogue, Format
from app.dashboard.facts import CALL
from app.dashboard.planner import Plan, Planned
from app.dashboard.rows import Color, Rows, Shaper, _order, ran
from app.dashboard.state import TOKEN_KIND, Simple, Value, measure_key
from app.dashboard.statements import statements


@dataclass(frozen=True)
class ColoredBy:
    """The measure a point's largest value of the color is by: its key as the
    normal form writes it, its figure's label and its format."""

    key: str
    label: str
    format: Format


def judge(found: Plan, catalogue: Catalogue) -> Planned | None:
    """The measure the points of `found` are colored by, none where its color
    colors none."""
    if found.color is None or found.color == TOKEN_KIND:
        return None
    fact = catalogue.fact(catalogue.offered(found.color)[0])
    measure = (
        Simple("cost", "sum") if fact.key == CALL.key else Simple(fact.counts, COUNT)
    )
    return Planned(measure, fact.key, None)


def reading(found: Plan, planned: Planned) -> Plan:
    """`found` with `planned` read by the scan of its fact, where a measure of
    `found` reads that fact; else unchanged."""
    facts = {one.fact for one in found.simples if one.answers}
    return replace(found, colored=planned) if planned.fact in facts else found


def alone(
    found: Plan, catalogue: Catalogue, planned: Planned, points: tuple[Value, ...]
) -> Plan:
    """The plan of a scan of `planned`'s own in the scope of `found`, narrowed
    to the series' `points` where an index finds them."""
    narrowed = catalogue.dimension(found.by).narrows is not None
    return replace(
        found,
        focus=None,
        measures=(planned,),
        marks=(),
        thresholds=(),
        outliers=None,
        rows=points if narrowed else None,
        colored=None,
    )


def basis(planned: Planned, catalogue: Catalogue) -> ColoredBy:
    figure = catalogue.figure(planned.measure.figure)
    return ColoredBy(measure_key(planned.measure), figure.label, figure.format)


def placed(
    db: Session,
    shaper: Shaper,
    rows: Rows,
    planned: Planned,
    address: Address,
) -> tuple[Color, dict[Value, int]]:
    """The color of the series' `rows`, which `shaper` holds; and by each
    point's key the place of its largest value by `planned` among the
    color's."""
    if planned not in shaper.simples:
        points = shaper.rows
        own = alone(shaper.plan, shaper.catalogue, planned, tuple(points))
        shaper = Shaper(shaper.catalogue, own, address)
        shaper.take(ran(db, statements(own, shaper.catalogue)))
        shaper.rows = {key: one for key, one in shaper.rows.items() if key in points}
    index = shaper.simples.index(planned)
    color = (
        rows.color
        if any(measure.stacks for measure in rows.measures)
        else shaper.color([index], shaper.summed())
    )
    assert color is not None
    named = {value.key: at for at, value in enumerate(color.values) if not value.others}
    folded = next((at for at, value in enumerate(color.values) if value.others), None)
    places: dict[Value, int] = {}
    for key, taken in shaper.rows.items():
        amounts = taken.by_color.get(index)
        if not amounts:
            continue
        largest = min(
            amounts, key=lambda value: (-(amounts[value] or 0), _order(value))
        )
        place = named.get(largest, folded)
        if place is not None:
            places[key] = place
    return color, places
