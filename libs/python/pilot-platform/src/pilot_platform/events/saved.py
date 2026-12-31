"""The events that an app saves, each in one transaction with the change it tells of.

**No follower ever passes over one,** though the numbers are given out as the events are
saved and not as they are committed: of two transactions that write at once the one with
the higher number can be over first, and the lower one is still to come. An event is
therefore given to nobody before each lower number is an event that can be seen, or never
comes to be. How that is known:

- A transaction takes a lock before its first number, and holds it until it is over. The
  lock is an advisory one, shared, so that nobody waits for it, and has a floor in its
  key: the last number given out by then. So each number of the transaction is above its
  floor.
- A look at the events first asks for the last number given out, and only then for the
  lowest floor of the locks. A transaction that has a number up to the one, and has no
  lock any more, is over, and what it saved can be seen from there on. So each number up
  to both is settled.

Both are PostgreSQL's own state and no transaction's view of it. The look at the events
after them has to be a view of its own, which each statement has at READ COMMITTED,
PostgreSQL's default.

The keys of the locks don't tell one table from another, so a database has one table of
events, in whichever of its schemas.

Nothing here outlives a transaction, since the apps reach PostgreSQL through a pooler that
gives each transaction whichever connection is free. The numbers of the transactions
themselves would tell too, but those are the whole server's: a long one of any other
database on it would hold an app's events up.
"""

from collections.abc import Mapping, Sequence
from datetime import datetime
from typing import Any, NamedTuple

from sqlalchemy import (
    BigInteger,
    Column,
    Connection,
    DateTime,
    Identity,
    MetaData,
    Table,
    Text,
    delete,
    func,
    insert,
    select,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, dialect
from sqlalchemy.orm import Session

_TABLE = "app_events"
"""The same in every app, and so not `events`: an app can have a table of that name for
what happens in something that it records."""

_FLOORS = 0x7069 << 48
"""The keys of the locks: this and a floor, which has the lower 48 bits. An app's own
advisory locks of one key are far below, and those of two are of another kind."""

_THE_LOCKS = f"""
    SELECT (classid::bigint << 32 | objid::bigint) - {_FLOORS} AS floor, pid
    FROM pg_locks
    WHERE locktype = 'advisory' AND objsubid = 1
        AND database = (SELECT oid FROM pg_database WHERE datname = current_database())
        AND classid::bigint >> 16 = {_FLOORS >> 48}
"""

_LOWEST_FLOOR = text(f"SELECT min(floor) FROM ({_THE_LOCKS})")


class Event(NamedTuple):
    id: int
    """Its number. That of one that says how a thing stands is the number of the last
    event that it is current up to."""
    kind: str
    data: dict[str, Any]
    as_it_stands: bool = False
    """Whether it says how a thing is now, to a follower that starts, and not that
    something has just happened."""


class Events:
    """An app's own events, in a table of its database.

    The app makes this once, beside its models, on their `MetaData`. Its migration makes
    the table as it stands here, the same in every app. It is in the schema that the app
    names, and else in that of the `MetaData`."""

    def __init__(self, metadata: MetaData, *, schema: str | None = None) -> None:
        self.table = Table(
            _TABLE,
            metadata,
            Column("id", BigInteger, Identity(always=True), primary_key=True),
            Column("kind", Text, nullable=False),
            Column("data", JSONB, nullable=False),
            # The moment of the saving. now() is that of the transaction's begin.
            Column(
                "saved_at",
                DateTime(timezone=True),
                server_default=func.clock_timestamp(),
                nullable=False,
            ),
            schema=schema,
        )
        last_given_out = f"""
            SELECT CASE WHEN is_called THEN last_value ELSE 0 END AS given_out
            FROM {_its_sequence(self.table)}
        """
        self._given_out = text(last_given_out)
        # Takes the transaction's lock where it has none. PostgreSQL is asked whether it
        # has, since a savepoint that is rolled back takes a lock along that was taken
        # behind it. One lock and not one for each event, since the server has room for
        # some thousands in all.
        self._hold = text(f"""
            SELECT pg_advisory_xact_lock_shared({_FLOORS} + given_out)
            FROM ({last_given_out})
            WHERE NOT EXISTS (SELECT FROM ({_THE_LOCKS}) WHERE pid = pg_backend_pid())
        """)

    def save(self, session: Session, kind: str, data: Mapping[str, Any]) -> None:
        """Save an event in the session's transaction, with the change that it tells of.

        `kind` is a word of the app's for what sort of change it is, and `data` how the
        thing is after it, whole. The changes that the session still holds are written
        first: the event then gets its number behind the locks on their rows, so that the
        events of one thing have the order of its changes."""
        session.flush()
        session.execute(self._hold)
        session.execute(insert(self.table).values(kind=kind, data=data))

    def up_to(self, session: Session) -> int:
        """Up to which event that is current which the session reads from here on.

        It is for whoever gives a follower the whole to start with: this first, and then
        the whole, which has the change of every event up to this number. It can have
        a later one's too, which the follower then gets once more with its event. An event
        that is not to be seen yet is not counted, and none behind it."""
        return self._settled(session.connection())

    def given_out(self, connection: Connection) -> int:
        """The last number that was given out, also to an event that is gone since or that
        never came to be, and 0 before the first."""
        return connection.execute(self._given_out).scalar_one()

    def after(
        self, connection: Connection, number: int, limit: int
    ) -> tuple[Sequence[Event], int]:
        """The first events after a number, in their order and `limit` at most, and the
        number to go on from. That can be above the last of them, and above `number` where
        there are none: those up to it never came to be."""
        settled = self._settled(connection)
        if settled <= number:
            return [], number
        events = self.table.c
        found = [
            Event(row.id, row.kind, row.data)
            for row in connection.execute(
                select(events.id, events.kind, events.data)
                .where(events.id > number, events.id <= settled)
                .order_by(events.id)
                .limit(limit)
            )
        ]
        return found, found[-1].id if len(found) == limit else settled

    def delete_before(self, connection: Connection, moment: datetime) -> int:
        """Delete the events that were saved before a moment, and say how many went. Which
        number was the last given out is known without them."""
        saved_at = self.table.c.saved_at
        return connection.execute(delete(self.table).where(saved_at < moment)).rowcount

    def _settled(self, connection: Connection) -> int:
        """The highest number up to which each is an event that can be seen, or never
        comes to be."""
        # In this order. One that is saved between the two has a number above the first.
        given_out = self.given_out(connection)
        floor: int | None = connection.execute(_LOWEST_FLOOR).scalar_one()
        return given_out if floor is None else min(given_out, floor)


def _its_sequence(table: Table) -> str:
    """The sequence that numbers the events, by the name that PostgreSQL gives it, as SQL
    has it."""
    name = f"{table.name}_id_seq"
    if table.schema is None:
        return name
    return f"{dialect().identifier_preparer.quote_schema(table.schema)}.{name}"
