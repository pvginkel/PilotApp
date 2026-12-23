"""The statements' third layer: the items' reads (`statements._Builder`).

The items read, by index of the
thing they are about: **a part's items**, by each item its first and last
moment and each figure taken together, the earliest first, with the count
of all; **a fact's own rows as items**, each with its name and the
dimensions shown on it, the tables those read joined to the rows answered
alone; and **a thread's calls and its events** over all time, each call
saying whether the plan's window and scope hold it.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import replace
from typing import Any

from sqlalchemy import ColumnElement, Label, and_, false, func, select

from app.dashboard.assembly import EVENT_KIND
from app.dashboard.catalogue import Dimension, Figure, Row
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
            *self.kinds(figures, self.row),
        ]
        if part.name is not None:
            columns.append(part.name(self.row).label("name"))
        where = [*self.scoped(), *also]
        if keys is not None:
            where += [_among(item, keys), *self.narrowed(part, keys)]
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

    def own_key(self, row: Row) -> list[ColumnElement[Any]]:
        """The columns the key of `row`, one of the fact's, as an item is
        formed from: its part's, where its fact's row is one; else, on the
        one fact whose row is no part, the events, its kind and the id of the
        row that records it."""
        if row.fact.part is not None:
            return [self.catalogue.dimension(row.fact.part).path(row)]
        return [row["kind_code"], row["source_id"]]

    def own(
        self,
        figures: Sequence[Figure],
        shown: Sequence[Dimension],
        also: Sequence[ColumnElement[bool]],
        most: int,
        scoped: bool = True,
        order: Sequence[str] = (),
    ) -> Read:
        """The fact's rows as items, each its own: the columns its key is
        formed from, its name where its part names its values, its moment,
        its thread, Session, Turn and Call, its place in its file where it
        has one, each figure and dimension shown on it, and an event's kind
        and detail; those the scope and `also` keep, or with `scoped` false
        those `also` keeps, each then saying whether the window and the scope
        hold it; in the order of the fact's columns `order`, else the
        earliest first; at most `most`, each with the count of all. The
        tables a name, a figure or a dimension shown reads are joined to the
        rows answered, never to every row the scope keeps."""
        where = [*self.scoped(), *also] if scoped else list(also)
        # Counted by a read of its own: a count over the rows listed would
        # keep each of them whole until the last is read.
        total = (
            select(func.count())
            .select_from(self.row.source())
            .where(*where)
            .correlate(None)
            .scalar_subquery()
        )
        extra: list[Label[Any]] = [total.label("total")]
        if not scoped:
            extra.append(func.coalesce(and_(*self.scoped()), false()).label("in_scope"))

        def ordered(row: Row) -> list[ColumnElement[Any]]:
            if order:
                return [row[name] for name in order]
            return [row["at"], *self.own_key(row)]

        fact = self.row.fact
        answered = (
            select(*fact.source.c, *extra)
            .select_from(self.row.source())
            .where(*where)
            .order_by(*ordered(self.row))
            .limit(most)
            .subquery("answered")
        )
        row = self.catalogue.row(replace(fact, source=answered))
        columns: list[ColumnElement[Any]] = [
            *(
                column.label(f"key{index}")
                for index, column in enumerate(self.own_key(row))
            ),
            row["at"].label("at"),
            *(
                row[name].label(name)
                for name in ("transcript_id", "session_id", "turn_seq", "call_id")
            ),
            *(
                figure.path(row).label(f"v{index}")
                for index, figure in enumerate(figures)
            ),
            *self.kinds(figures, row),
            *(answered.c[column.name] for column in extra),
        ]
        if fact.part is not None:
            part = self.catalogue.dimension(fact.part)
            if part.name is not None:
                columns.append(part.name(row).label("name"))
        if "position" in fact.source.c:
            columns.append(row["position"].label("position"))
        for index, dimension in enumerate(shown):
            columns.append(dimension.path(row).label(f"s{index}"))
            if dimension.name is not None:
                columns.append(dimension.name(row).label(f"s{index}_name"))
        if fact.key in self.catalogue.offered(EVENT_KIND):
            columns += [
                row[name].label(name)
                for name in ("kind_code", "is_error", *(column for column, _ in DETAIL))
            ]
        return self.read(
            select(*columns).select_from(row.source()).order_by(*ordered(row)),
            joins=tuple(dict.fromkeys((*self.row.taken, *row.taken))),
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

    def kinds(self, figures: Sequence[Figure], row: Row) -> list[ColumnElement[Any]]:
        """Each figure's split by the token kinds on `row`, where it has
        one."""
        return [
            path(row).label(f"k{index}_{kind}")
            for index, figure in enumerate(figures)
            if figure.kinds is not None
            for kind, path in figure.kinds.items()
        ]
