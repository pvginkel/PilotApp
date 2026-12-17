"""The reader's second layer: a view's By and its presentation, and its
measures, a ratio among them (`reading._Reader`)."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Literal, cast

from app.dashboard.catalogue import COUNT, Catalogue, Dimension, Figure
from app.dashboard.reading_values import ValuesLayer, _Part
from app.dashboard.refusal import listed, nearest
from app.dashboard.state import (
    PRESENTATIONS,
    Filter,
    Level,
    Measure,
    RatioKey,
    Simple,
    State,
    WrittenRatio,
    measure_key,
)

TOP = "project"
"""The By of the parts' top level, under no drill level."""


def under(levels: Sequence[Level], catalogue: Catalogue) -> str:
    """The By of the parts' level under the drill stack: the next level down
    from its last."""
    if not levels:
        return TOP
    last = levels[-1]
    dimension = catalogue.dimension(last.dimension)
    below = (
        dimension.next_null
        if last.value is None and dimension.next_null
        else dimension.next
    )
    return below or last.dimension


class MeasuresLayer(ValuesLayer):
    """Reads a view's By, its presentation and its measures."""

    # ------------------------------------------------------------ By and presentation

    def presented(
        self, one: dict[str, _Part], levels: tuple[Level, ...]
    ) -> tuple[str, Literal["rows", "order", "time", "lanes", "table"], str | None]:
        by = TOP
        presentation = "rows"
        axis: str | None = None
        if "by" in one:
            part = one["by"]
            dimension = self.dimensions.get(part.value)
            if dimension is None:
                self.fault(
                    part,
                    f'"{part.value}" is no dimension',
                    nearest(part.value, self.dimensions),
                    "By takes a part or an attribute; "
                    'describe_data("dimensions") lists them',
                )
            elif dimension.group == "time":
                by, presentation, axis = (
                    under(levels, self.catalogue),
                    "time",
                    dimension.key,
                )
            elif dimension.group == "order":
                assert dimension.base is not None
                by, presentation, axis = dimension.base, "order", dimension.key
            else:
                by = dimension.key
        if "p" in one:
            presentation, axis = self.presentation(one["p"], by)
        elif presentation == "order":
            axis = self.order_axis(by, axis)
        return (
            by,
            cast(Literal["rows", "order", "time", "lanes", "table"], presentation),
            axis,
        )

    def orders(self, by: str) -> list[str]:
        return [
            dimension.key
            for dimension in self.catalogue.dimensions
            if dimension.group == "order" and dimension.base == by
        ]

    def order_axis(self, by: str, axis: str | None) -> str | None:
        orders = self.orders(by)
        return None if not orders or orders[0] == axis else axis

    def presentation(self, part: _Part, by: str) -> tuple[str, str | None]:
        head, *rest = part.value.split(",")
        if head not in PRESENTATIONS:
            self.fault(
                part,
                f'"{head}" is no presentation',
                nearest(head, PRESENTATIONS),
                f"A presentation is {listed(PRESENTATIONS, 'or')}",
            )
            return "rows", None
        if len(rest) > (1 if head in ("order", "time") else 0):
            self.fault(part, f'"{part.value}" has more after {head} than it takes')
            return head, None
        axis = rest[0] if rest else None
        dimension = self.dimensions.get(by)
        if head == "lanes" and dimension is not None and dimension.group != "part":
            self.fault(
                part,
                f"{by} is no part, and a lane is a part's",
                allowed="Lanes take a By that is a part: "
                + listed(self.keys("part"), "or"),
            )
        if head == "order":
            orders = self.orders(by)
            if dimension is not None and not orders:
                bases = sorted(
                    {
                        base
                        for one in self.catalogue.dimensions
                        if (base := one.base) is not None
                    }
                )
                self.fault(
                    part,
                    f"{by} has no order",
                    allowed=f"In order takes a By that has one: {listed(bases, 'or')}",
                )
            elif axis is not None and orders and axis not in orders:
                self.fault(
                    part,
                    f'"{axis}" is no order of {by}',
                    nearest(axis, orders),
                    f"{by} is in order by {listed(orders, 'or')}",
                )
            return head, self.order_axis(by, axis)
        if head == "time":
            grains = self.keys("time")
            if axis is None:
                return head, grains[0]
            if axis not in grains:
                self.fault(
                    part,
                    f'"{axis}" is no time dimension',
                    nearest(axis, grains),
                    f"Over time takes {listed(grains, 'or')}",
                )
            return head, axis
        return head, None

    def keys(self, *groups: str) -> list[str]:
        return [
            dimension.key
            for dimension in self.catalogue.dimensions
            if dimension.group in groups
        ]

    def ask(self, state: State) -> Dimension | None:
        """The dimension the view asks its rows by: the By, its order
        dimension in order, the grain over time."""
        if state.presentation == "time" and state.axis is not None:
            return self.dimensions.get(state.axis)
        if state.presentation == "order":
            orders = self.orders(state.by)
            key = state.axis or (orders[0] if orders else state.by)
            return self.dimensions.get(key)
        return self.dimensions.get(state.by)

    # ------------------------------------------------------------ measures

    def measures(self, parts: list[_Part]) -> tuple[tuple[Measure, ...], set[str]]:
        measures: list[Measure] = []
        gone: set[str] = set()
        for part in parts:
            measure = self.measure(part, part.value, gone)
            if measure is not None:
                measures.append(measure)
        if parts and not measures and gone:
            self.notes.append(
                f"{parts[-1].written}: the view keeps no measure, so it takes "
                f"{measure_key(State().measures[0])}."
            )
        return tuple(measures) or State().measures, gone

    def measure(
        self, part: _Part, written: str, gone: set[str], dropped: str = "measure"
    ) -> Measure | None:
        """A measure, a ratio among them; one by a key that is gone added to
        `gone` and dropped with a note that names what is dropped with it."""
        if not written.startswith("r:"):
            return self.simple(part, written)
        rest = written[2:]
        name, colon, sides = rest.partition(":")
        if not colon:
            keys = [ratio.key for ratio in self.catalogue.ratios]
            if rest in keys:
                return RatioKey(rest)
            if not rest:
                self.fault(part, "r: names no ratio")
                return None
            near = nearest(rest, keys)
            if self.alone:
                self.fault(
                    part,
                    f'no ratio has the key "{rest}"',
                    near,
                    'describe_data("measures") lists the ratios',
                )
                return None
            gone.add(written)
            self.notes.append(
                f'{part.written}: no ratio has the key "{rest}", so the {dropped} is '
                "dropped."
                + (
                    f" Did you mean {listed([f'"{key}"' for key in near], 'or')}?"
                    if near
                    else ""
                )
            )
            return None
        named = self.decoded(part, name)
        numerator, slash, denominator = sides.partition("/")
        if not slash or "/" in denominator:
            self.fault(
                part,
                "a ratio written out reads r:<name>:<measure>/<measure>",
            )
            return None
        top = self.simple(part, numerator)
        bottom = self.simple(part, denominator)
        if named is None or top is None or bottom is None:
            return None
        return WrittenRatio(named, top, bottom)

    def simple(self, part: _Part, written: str) -> Simple | None:
        head, bracket, inside = written.partition("(")
        if bracket and not inside.endswith(")"):
            self.fault(
                part, f'"{written}" opens a filter that does not close at its end'
            )
            return None
        pieces = head.split(".")
        if len(pieces) > 3 or not pieces[0]:
            self.fault(
                part,
                f'"{written}" is no measure',
                allowed="A measure reads <figure>.<aggregate>[.<grain>]",
            )
            return None
        figure = self.figures.get(pieces[0])
        if figure is None:
            self.fault(
                part,
                f'"{pieces[0]}" is no figure',
                nearest(pieces[0], self.figures),
                'describe_data("measures") lists the figures',
            )
            return None
        aggregate = self.aggregate(part, figure, pieces[1] if len(pieces) > 1 else None)
        reached, grain = (
            self.grain(part, figure, pieces[2]) if len(pieces) > 2 else (True, None)
        )
        filters = (
            tuple(
                one
                for written_filter in inside[:-1].split(";")
                if written_filter
                and (one := self.filter(part, written_filter)) is not None
            )
            if bracket
            else ()
        )
        if aggregate is None or not reached:
            return None
        return Simple(figure.key, aggregate, grain, filters)

    def aggregate(self, part: _Part, figure: Figure, written: str | None) -> str | None:
        if written is None or written == "":
            return figure.aggregate
        known = [aggregate.key for aggregate in self.catalogue.aggregates]
        taken = list(self.catalogue.aggregates_of(figure))
        if written in taken:
            return written
        counting = self.catalogue.fact(figure.fact).counts
        allowed = f"{figure.key} takes {listed(taken)}" + (
            f", and {counting}.count counts its fact's items"
            if COUNT not in taken
            else ""
        )
        if written in known:
            self.fault(
                part,
                f"{written} counts a fact's items, on its counting figure alone",
                allowed=allowed,
            )
        else:
            self.fault(
                part, f'"{written}" is no aggregate', nearest(written, known), allowed
            )
        return None

    def grain(
        self, part: _Part, figure: Figure, written: str
    ) -> tuple[bool, str | None]:
        """The grain written, none where it is the figure's fact's own, and
        whether the figure reaches it."""
        fact = self.catalogue.fact(figure.fact)
        base = fact.part or fact.key
        reached = self.catalogue.grains_of(figure)
        if written not in self.grains:
            self.fault(
                part,
                f'"{written}" is no grain',
                nearest(written, self.grains),
                f"{figure.key} takes the grains {listed(reached)}",
            )
            return False, None
        if written not in reached:
            self.fault(
                part,
                f"{figure.key} is a figure of {fact.many}, which have no {written}",
                allowed=f"{figure.key} takes the grains {listed(reached)}",
            )
            return False, None
        return True, None if written == base else written

    def filter(self, part: _Part, written: str) -> Filter | None:
        negated = written.startswith("!")
        body = written[1:] if negated else written
        key, equals, values = body.partition("=")
        if not equals:
            self.fault(
                part,
                f'"{written}" is no filter',
                allowed="A measure's filter reads [!]<dimension>=<value>|<value>…",
            )
            return None
        dimension = self.filtered(part, key)
        if dimension is None:
            return None
        read = [self.value(part, dimension, value) for value in values.split("|")]
        if not all(ok for ok, _ in read):
            return None
        return Filter(dimension.key, tuple(value for _, value in read), negated)

    def filtered(self, part: _Part, key: str) -> Dimension | None:
        """The dimension a filter names: an order dimension's, its part."""
        dimension = self.dimensions.get(key)
        if dimension is None:
            self.fault(
                part,
                f'"{key}" is no dimension',
                nearest(key, self.dimensions),
                'describe_data("dimensions") lists them',
            )
            return None
        if dimension.group == "order" and dimension.base is not None:
            return self.dimensions[dimension.base]
        return dimension
