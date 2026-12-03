"""Rows written by statements, many at a time, compared with what a table
holds in the statement that writes them, so that only the rows that differ
are written and no held row is loaded (F152.3).

A caller gives rows as dicts, and a statement takes them in as one table,
`given`: an array of each column's values, unnested together, so that any
number of rows goes in as many parameters as it has columns. The UPDATE is
the ORM's, so that a row the session holds takes what it writes
(`synchronize_session`).
"""

from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from typing import Any

from sqlalchemy import column, delete, func, insert, literal, select, tuple_, update
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Session
from sqlalchemy.sql.selectable import TableValuedAlias
from sqlalchemy.types import TypeEngine

_LENGTH = 3_400
"""The longest a statement of `write_differing` and `write_new` compiles to
for PostgreSQL, a Call's, over the statement cap's 2,000 characters
(app/utils/statement_cap.py): its length grows with its entity's columns,
not with its rows, and it is kept whole so that every row is compared in
one statement."""

type Wrote = Callable[[type[Any], Iterable[Any]], None]
"""What is told the keys of the rows of an entity that a statement wrote."""


def types(entity: type[Any], names: Sequence[str]) -> dict[str, TypeEngine[Any]]:
    """The type of each of the entity's columns of those names."""
    table = entity.__table__
    return {name: table.c[name].type for name in names}


def given(
    rows: Sequence[Mapping[str, Any]], columns: Mapping[str, TypeEngine[Any]]
) -> TableValuedAlias:
    """`rows` as the table `given`, of `columns` and their types."""
    return (
        func.unnest(
            *(
                literal([row[name] for row in rows], ARRAY(kind))
                for name, kind in columns.items()
            )
        )
        .table_valued(*(column(name, kind) for name, kind in columns.items()))
        .render_derived(name="given")
    )


def key_of(row: Mapping[Any, Any], key: Sequence[str]) -> Any:
    """The row's key: the value of its one key column, else a tuple of
    them."""
    if len(key) == 1:
        return row[key[0]]
    return tuple(row[name] for name in key)


def write_differing(
    db: Session,
    entity: type[Any],
    rows: Sequence[Mapping[str, Any]],
    key: Sequence[str] = ("id",),
) -> list[Any]:
    """Give each of the entity's rows that `rows` names by its `key` columns
    the other values its row gives, the columns the first row names, where
    one of them differs from what it holds; the key of each row written
    (`key_of`)."""
    if not rows:
        return []
    columns = [name for name in rows[0] if name not in key]
    values = given(rows, types(entity, [*key, *columns]))
    written = db.execute(
        update(entity)
        .where(
            *(getattr(entity, name) == values.c[name] for name in key),
            tuple_(*(getattr(entity, name) for name in columns)).is_distinct_from(
                tuple_(*(values.c[name] for name in columns))
            ),
        )
        .values({name: values.c[name] for name in columns})
        .returning(*(getattr(entity, name) for name in key))
        .execution_options(synchronize_session="fetch", max_statement_length=_LENGTH)
    )
    return [key_of(row._mapping, key) for row in written]


def write_new(
    db: Session, entity: type[Any], rows: Sequence[Mapping[str, Any]]
) -> None:
    """Write `rows` as new rows of the entity, the columns the first names,
    in one statement."""
    if not rows:
        return
    names = list(rows[0])
    values = given(rows, types(entity, names))
    db.execute(
        insert(entity.__table__)
        .from_select(names, select(*(values.c[name] for name in names)))
        .execution_options(max_statement_length=_LENGTH)
    )


def remove(
    db: Session,
    entity: type[Any],
    keys: Collection[Any],
    key: Sequence[str] = ("id",),
) -> None:
    """Delete the entity's rows of those keys, each as `key_of` gives a row's
    `key` columns, in one statement."""
    if not keys:
        return
    rows = [
        dict(zip(key, each if len(key) > 1 else (each,), strict=True)) for each in keys
    ]
    values = given(rows, types(entity, key))
    db.execute(
        delete(entity)
        .where(
            tuple_(*(getattr(entity, name) for name in key)).in_(
                select(*(values.c[name] for name in key))
            )
        )
        .execution_options(synchronize_session="fetch")
    )


def next_ids(db: Session, entity: type[Any], count: int) -> list[int]:
    """`count` ids drawn from the entity's sequence, lowest first: rows
    written with them in that order rank by `id` in that order."""
    if not count:
        return []
    return sorted(
        db.scalars(
            select(
                func.nextval(func.pg_get_serial_sequence(entity.__tablename__, "id"))
            ).select_from(func.generate_series(1, count))
        )
    )
