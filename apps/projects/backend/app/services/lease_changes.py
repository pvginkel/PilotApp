"""Notices each commit that changes what the leases are worked out from, wherever in the app
it is made, so that no place that changes the record has code for the leases.

What counts is a change of a column that `lease_registrations.NEEDS` reads, or a new row or
one less of a table that it does. It is seen as the ORM writes it, which is how the app
writes those tables. The registrations are left out, though that reads the marks of those
that are ahead of a message: a step writes them and sends them itself, and whoever takes a
mark off moves the chat's last message with it, which is read too, or asks."""

from collections.abc import Callable, Mapping
from typing import Any

from sqlalchemy import Column, Table, event, inspect
from sqlalchemy.orm import ORMExecuteState, Session, SessionTransaction, sessionmaker
from sqlalchemy.sql import visitors

from app.models import LeaseRegistration
from app.services.lease_registrations import NEEDS

_CHANGED = "what_needs_a_lease_changed"
"""Under this a Session's `info` says that its transaction changed some of it."""


def _columns_read() -> Mapping[Table, frozenset[str]]:
    read: dict[Table, set[str]] = {}
    for element in visitors.iterate(NEEDS):
        if (
            isinstance(element, Column)
            and isinstance(element.table, Table)
            and element.table is not LeaseRegistration.__table__
        ):
            read.setdefault(element.table, set()).add(element.name)
    return {table: frozenset(columns) for table, columns in read.items()}


READ = _columns_read()
"""Each table that the leases are worked out from, with the columns that they are."""


def notice_changes(
    session_maker: sessionmaker[Session], changed: Callable[[], None]
) -> None:
    """Have `changed` called behind each commit, of a session of `session_maker`'s, that
    changed something of what the leases are worked out from. It is called within the
    commit, on whichever thread makes that, so it neither waits nor uses the session."""

    def flushed(db: Session, _context: Any) -> None:
        if any(_is_read(thing) for thing in (*db.new, *db.deleted)) or any(
            _reads_a_change(thing) for thing in db.dirty
        ):
            db.info[_CHANGED] = True

    def executed(state: ORMExecuteState) -> None:
        if state.is_update or state.is_insert or state.is_delete:
            mapper = state.bind_mapper
            if mapper is not None and mapper.local_table in READ:
                state.session.info[_CHANGED] = True

    def committed(db: Session) -> None:
        # A savepoint's commit saves nothing yet.
        if not db.in_nested_transaction() and db.info.pop(_CHANGED, False):
            changed()

    def ended(db: Session, transaction: SessionTransaction) -> None:
        if transaction.parent is None:
            db.info.pop(_CHANGED, None)

    event.listen(session_maker, "after_flush", flushed)
    event.listen(session_maker, "do_orm_execute", executed)
    event.listen(session_maker, "after_commit", committed)
    event.listen(session_maker, "after_transaction_end", ended)


def _is_read(thing: Any) -> bool:
    return inspect(thing).mapper.local_table in READ


def _reads_a_change(thing: Any) -> bool:
    state = inspect(thing)
    columns = READ.get(state.mapper.local_table, frozenset())
    return any(
        state.attrs[attribute.key].history.has_changes()
        for attribute in state.mapper.column_attrs
        if attribute.columns[0].name in columns
    )
