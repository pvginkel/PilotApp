"""The statements' third layer: the items' reads (`statements._Builder`).

The items read, by index of the
thing they are about: **a part's items**, by each item its first and last
moment and each figure taken together, the earliest first, with the count
of all; **a fact's own rows as items**, each with the dimensions shown on
it; and **a thread's calls and its events** over all time, each call saying
whether the plan's window and scope hold it.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from typing import Any

from sqlalchemy import ColumnElement, and_, false, func, select

from app.dashboard.assembly import EVENT_KIND
from app.dashboard.catalogue import Dimension, Figure
from app.dashboard.facts import DETAIL
from app.dashboard.state import Value
from app.dashboard.statements_charts import ChartsLayer, Read
from app.dashboard.statements_rows import _among, _within, with_names


class ItemsLayer(ChartsLayer):
    """Builds the items' reads."""

    # ------------------------------------------------------------ the items'

    def grouped(
        self,
        part: Dimension,
        figures: Sequence[Figure],
        also: Sequence[ColumnElement[bool]],
        most: int | None,
        keys: Sequence[Value] | None = None,
    ) -> Read:
        """By each item of `part` the scope and `also` keep, its first and
        last moment and each figure taken together as it says, the earliest
        first, at most `most`, each with the count of all."""
        item = part.path(self.row)
        columns: list[ColumnElement[Any]] = [
            item.label("item"),
            self.row["at"].label("at"),
            *(
                figure.path(self.row).label(f"v{index}")
                for index, figure in enumerate(figures)
            ),
            *self.kinds(figures),
        ]
        if part.name is not None:
            columns.append(part.name(self.row).label("name"))
        where = [*self.scoped(), *also]
        if keys is not None:
            where.append(_among(item, keys))
        rows = (
            select(*columns).select_from(self.row.source()).where(*where).subquery("r")
        )
        first = func.min(rows.c.at)
        grouped: list[ColumnElement[Any]] = [
            rows.c.item,
            first.label("first"),
            func.max(rows.c.at).label("last"),
            *(
                _within(figure, rows.c[f"v{index}"]).label(f"v{index}")
                for index, figure in enumerate(figures)
            ),
            *(
                func.sum(rows.c[name]).label(name)
                for name in rows.c.keys()
                if name.startswith("k")
            ),
            func.count().over().label("total"),
        ]
        if "name" in rows.c:
            grouped.append(func.max(rows.c.name).label("name"))
        statement = select(*grouped).group_by(rows.c.item).order_by(first, rows.c.item)
        return self.read(
            with_names(
                statement if most is None else statement.limit(most),
                {"name": (part, "item")},
                lambda items: (items.first, items.item),
            )
        )

    def own_key(self) -> list[ColumnElement[Any]]:
        """The columns a row's key as an item is formed from: its part's,
        where its fact's row is one; else, on the one fact whose row is no
        part, the events, its kind and the id of the row that records it."""
        part = self.row.fact.part
        if part is not None:
            return [self.catalogue.dimension(part).path(self.row)]
        return [self.row["kind_code"], self.row["source_id"]]

    def own(
        self,
        figures: Sequence[Figure],
        shown: Sequence[Dimension],
        also: Sequence[ColumnElement[bool]],
        most: int,
        scoped: bool = True,
        order: Sequence[ColumnElement[Any]] = (),
    ) -> Read:
        """The fact's rows as items, each its own: the columns its key is
        formed from, its moment, its thread, Session, Turn and Call, its
        place in its file where it has one, each figure and dimension shown
        on it, and an event's kind and detail; those the scope and `also`
        keep, or with `scoped` false those `also` keeps, each then saying
        whether the window and the scope hold it; in `order`, else the
        earliest first; at most `most`, each with the count of all."""
        key = self.own_key()
        at = self.row["at"]
        columns: list[ColumnElement[Any]] = [
            *(column.label(f"key{index}") for index, column in enumerate(key)),
            at.label("at"),
            *(
                self.row[name].label(name)
                for name in ("transcript_id", "session_id", "turn_seq", "call_id")
            ),
            *(
                figure.path(self.row).label(f"v{index}")
                for index, figure in enumerate(figures)
            ),
            *self.kinds(figures),
        ]
        if "position" in self.row.fact.source.c:
            columns.append(self.row["position"].label("position"))
        for index, dimension in enumerate(shown):
            columns.append(dimension.path(self.row).label(f"s{index}"))
            if dimension.name is not None:
                columns.append(dimension.name(self.row).label(f"s{index}_name"))
        if self.row.fact.key in self.catalogue.offered(EVENT_KIND):
            columns += [
                self.row[name].label(name)
                for name in ("kind_code", "is_error", *(column for column, _ in DETAIL))
            ]
        where = list(also)
        if scoped:
            where = [*self.scoped(), *where]
        else:
            columns.append(
                func.coalesce(and_(*self.scoped()), false()).label("in_scope")
            )
        return self.read(
            select(*columns, func.count().over().label("total"))
            .select_from(self.row.source())
            .where(*where)
            .order_by(*(order or (at, *key)))
            .limit(most)
        )

    def thread_events(self, conversation: uuid.UUID) -> Read:
        """The events of one thread over all time, each with its detail, in
        time order."""
        thread = self.row["transcript_id"] == conversation
        columns = [
            self.row[name].label(name)
            for name in (
                "at",
                "kind_code",
                "is_error",
                "source_id",
                "call_id",
                *(column for column, _ in DETAIL),
            )
        ]
        return self.read(
            select(*columns)
            .select_from(self.row.source())
            .where(thread)
            .order_by(self.row["at"], self.row["kind_code"], self.row["source_id"])
        )

    def kinds(self, figures: Sequence[Figure]) -> list[ColumnElement[Any]]:
        """Each figure's split by the token kinds, where it has one."""
        return [
            path(self.row).label(f"k{index}_{kind}")
            for index, figure in enumerate(figures)
            if figure.kinds is not None
            for kind, path in figure.kinds.items()
        ]
