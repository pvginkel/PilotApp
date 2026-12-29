"""An event is saved with the change that it tells of, and what the app knows of its
numbers."""

import threading
import time
from collections.abc import Callable
from typing import Any

import pytest
from sqlalchemy import URL, Engine, event, func, inspect, select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from pilot_platform.events.saved import Event, Events
from tests import databases
from tests.conftest import Lamp, Transactions

LOCKS = text("""
    SELECT count(*) FROM pg_locks WHERE locktype = 'advisory'
        AND database = (SELECT oid FROM pg_database WHERE datname = current_database())
""")


def _all(engine: Engine, events: Events) -> list[Event]:
    with engine.connect() as connection:
        found, _ = events.after(connection, 0, 100)
    return list(found)


class TestTheTable:
    def test_it_is_as_the_data_model_has_it(self, engine: Engine) -> None:
        columns = inspect(engine).get_columns("app_events")

        assert [(each["name"], str(each["type"])) for each in columns] == [
            ("id", "BIGINT"),
            ("kind", "TEXT"),
            ("data", "JSONB"),
            ("saved_at", "TIMESTAMP"),
        ]
        assert not any(each["nullable"] for each in columns)

    def test_nobody_gives_an_event_a_number_but_the_database(
        self, transactions: Transactions, events: Events
    ) -> None:
        with transactions() as session, pytest.raises(DBAPIError, match="GENERATED"):
            session.execute(events.table.insert().values(id=7, kind="a", data={}))


class TestSaving:
    def test_an_event_is_there_exactly_when_its_change_is(
        self, engine: Engine, transactions: Transactions, events: Events
    ) -> None:
        with transactions() as session:
            session.add(Lamp(name="hall", state="lit"))
            events.save(session, "lamp_changed", {"name": "hall", "state": "lit"})
            session.commit()
        with transactions() as session:
            session.add(Lamp(name="attic", state="lit"))
            events.save(session, "lamp_changed", {"name": "attic", "state": "lit"})
            session.rollback()

        assert _all(engine, events) == [
            Event(1, "lamp_changed", {"name": "hall", "state": "lit"})
        ]
        with transactions() as session:
            assert session.scalars(select(Lamp.name)).all() == ["hall"]

    def test_the_events_of_one_thing_have_the_order_of_its_changes(
        self, engine: Engine, transactions: Transactions, events: Events
    ) -> None:
        with transactions.begin() as session:
            session.add(Lamp(name="hall", state="off"))

        def change(session: Session, state: str) -> None:
            # The change isn't in the database yet, and the session doesn't see to it.
            with session.no_autoflush:
                session.get_one(Lamp, "hall").state = state
                events.save(session, "lamp_changed", {"state": state})

        def change_too() -> None:
            with transactions.begin() as session:
                change(session, "dim")

        second = threading.Thread(target=change_too)
        with transactions.begin() as session:
            change(session, "lit")
            second.start()
            _until_one_waits_for_a_row(engine)
        second.join(10)

        assert [each.data["state"] for each in _all(engine, events)] == ["lit", "dim"]
        with transactions() as session:
            assert session.get_one(Lamp, "hall").state == "dim"

    def test_it_has_the_moment_of_its_saving_and_not_of_the_transactions_begin(
        self, transactions: Transactions, events: Events
    ) -> None:
        # The clean-up goes by it, and a transaction can be long.
        with transactions() as session:
            begun = session.scalar(select(func.now()))
            time.sleep(0.02)
            events.save(session, "lamp_changed", {})
            saved = session.scalar(select(events.table.c.saved_at))

        assert begun is not None and saved is not None
        assert (saved - begun).total_seconds() >= 0.02

    def test_a_transaction_with_thousands_takes_one_lock_and_leaves_none(
        self, engine: Engine, transactions: Transactions, events: Events
    ) -> None:
        # The server's room for locks is shared by all its databases.
        with transactions() as session:
            for number in range(3000):
                events.save(session, "lamp_changed", {"number": number})
            assert session.scalar(LOCKS) == 1
            session.commit()

        with engine.connect() as connection:
            assert connection.scalar(LOCKS) == 0


class TestTheNumbers:
    def test_the_last_given_out_is_known_without_its_event(
        self, engine: Engine, transactions: Transactions, events: Events
    ) -> None:
        with engine.connect() as connection:
            assert events.given_out(connection) == 0

        with transactions.begin() as session:
            events.save(session, "lamp_changed", {})
            events.save(session, "lamp_changed", {})
        with transactions() as session:
            events.save(session, "lamp_changed", {})
            session.rollback()
        with transactions.begin() as session:
            session.execute(events.table.delete())

        with engine.connect() as connection:
            assert events.given_out(connection) == 3

    def test_the_whole_is_current_up_to_the_last_event_that_none_can_come_before(
        self, transactions: Transactions, events: Events
    ) -> None:
        def up_to() -> int:
            with transactions() as session:
                return events.up_to(session)

        assert up_to() == 0
        with transactions.begin() as session:
            events.save(session, "lamp_changed", {"number": 1})
        assert up_to() == 1

        with transactions() as slow, transactions() as quick:
            events.save(slow, "lamp_changed", {"number": 2})
            events.save(quick, "lamp_changed", {"number": 3})
            quick.commit()
            # The third is in the whole and not counted: the second is not to be seen.
            assert up_to() == 1

            slow.commit()
            assert up_to() == 3

    def test_an_event_that_is_saved_as_the_whole_is_read_is_not_counted(
        self, transactions: Transactions, events: Events
    ) -> None:
        with transactions() as reading:
            number = events.up_to(reading)
            with transactions.begin() as session:
                session.add(Lamp(name="hall", state="lit"))
                events.save(session, "lamp_changed", {"name": "hall"})
            whole = reading.scalars(select(Lamp.name)).all()

        # It comes again with its event, and is not lost.
        assert (number, whole) == (0, ["hall"])


class TestALookWhileOthersSave:
    """A look at the events takes some statements, and so does a saving. Whatever comes
    between two of them, no event is passed over."""

    @pytest.fixture
    def apart(self, database: URL) -> Engine:
        """An engine of its own for the side that something comes between."""
        return databases.as_behind_the_pooler(database)

    def test_a_look_between_any_two_statements_of_a_saving(
        self, engine: Engine, apart: Engine, events: Events
    ) -> None:
        looks = []

        def look(*_: Any) -> None:
            with engine.connect() as connection:
                looks.append(events.after(connection, 0, 10))

        with Session(apart) as session:
            event.listen(apart, "after_cursor_execute", look)
            events.save(session, "lamp_changed", {})
            event.remove(apart, "after_cursor_execute", look)
            session.commit()

        # None of them went on past the number of the one that was still to come.
        assert len(looks) >= 2
        assert looks == [([], 0)] * len(looks)

    @pytest.mark.parametrize("statement", [1, 2, 3])
    def test_a_commit_between_any_two_statements_of_a_look(
        self,
        apart: Engine,
        transactions: Transactions,
        events: Events,
        statement: int,
    ) -> None:
        with transactions.begin() as session:
            events.save(session, "first", {})
        with transactions() as low:
            events.save(low, "low", {})
            with transactions.begin() as session:
                events.save(session, "high", {})

            told = _two_looks(apart, events, statement, low.commit)
            assert told == ["first", "low", "high"]

    @pytest.mark.parametrize("statement", [1, 2, 3])
    def test_a_saving_between_any_two_statements_of_a_look(
        self,
        apart: Engine,
        transactions: Transactions,
        events: Events,
        statement: int,
    ) -> None:
        with transactions.begin() as session:
            events.save(session, "first", {})
        with transactions() as low:

            def save_two() -> None:
                events.save(low, "low", {})
                with transactions.begin() as session:
                    events.save(session, "high", {})

            told = _two_looks(apart, events, statement, save_two, low.commit)
            assert told == ["first", "low", "high"]


def _two_looks(
    engine: Engine,
    events: Events,
    statement: int,
    comes: Callable[[], None],
    between: Callable[[], None] = lambda: None,
) -> list[str]:
    """The kinds of the events that two looks give, the second from where the first one
    ended. Something comes behind one statement of the first."""
    done = 0

    def count(*_: Any) -> None:
        nonlocal done
        done += 1
        if done == statement:
            comes()

    with engine.connect() as connection:
        event.listen(engine, "after_cursor_execute", count)
        first, number = events.after(connection, 0, 10)
        event.remove(engine, "after_cursor_execute", count)
    assert done == 3
    between()
    with engine.connect() as connection:
        second, _ = events.after(connection, number, 10)
    return [each.kind for each in [*first, *second]]


def _until_one_waits_for_a_row(engine: Engine) -> None:
    waiting = text(
        "SELECT count(*) FROM pg_stat_activity"
        " WHERE datname = current_database() AND wait_event_type = 'Lock'"
    )
    until = time.monotonic() + 10
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as connection:
        while not connection.scalar(waiting):
            assert time.monotonic() < until, "nobody waits"
            time.sleep(0.005)
