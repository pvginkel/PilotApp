"""An app's events in a schema of its database."""

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import Engine, MetaData, inspect, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.schema import CreateSchema, DropSchema

from pilot_platform.events.saved import Event, Events
from pilot_platform.events.stream import EventStream, NeverGivenOutError
from tests import databases
from tests.conftest import Transactions
from tests.following import Told, serving


@pytest.fixture(scope="module")
def its_database() -> Iterator[Engine]:
    """An app's, without a table of events outside the schema."""
    with databases.of_a_run() as url:
        yield databases.as_behind_the_pooler(url)


@pytest.fixture(params=["lighting", "The Lamps"])
def schema(request: pytest.FixtureRequest, its_database: Engine) -> Iterator[str]:
    """The second one is a name that SQL has in quotes alone."""
    name: str = request.param
    with its_database.begin() as connection:
        connection.execute(CreateSchema(name))
    yield name
    with its_database.begin() as connection:
        connection.execute(DropSchema(name, cascade=True))


@pytest.fixture(params=["named by the app", "that of the MetaData"])
def its_events(
    request: pytest.FixtureRequest, its_database: Engine, schema: str
) -> Events:
    if request.param == "named by the app":
        events = Events(MetaData(), schema=schema)
    else:
        events = Events(MetaData(schema=schema))
    events.table.create(its_database)
    return events


@pytest.fixture
def its_transactions(its_database: Engine) -> Transactions:
    return sessionmaker(its_database)


def test_the_table_is_there_and_nowhere_else(
    its_database: Engine, schema: str, its_events: Events
) -> None:
    looked = inspect(its_database)

    assert looked.get_table_names(schema=schema) == ["app_events"]
    assert looked.get_table_names() == []


def test_its_numbers_are_known(
    its_database: Engine, its_transactions: Transactions, its_events: Events
) -> None:
    with its_database.connect() as connection:
        assert its_events.given_out(connection) == 0

    with its_transactions.begin() as session:
        its_events.save(session, "lamp_changed", {"name": "hall"})
    with its_transactions() as slow:
        its_events.save(slow, "lamp_changed", {"name": "attic"})
        with its_transactions.begin() as session:
            its_events.save(session, "lamp_changed", {"name": "stairs"})

        with its_transactions() as session:
            # The second isn't to be seen yet, and holds the third back.
            assert its_events.up_to(session) == 1
            assert its_events.given_out(session.connection()) == 3
        slow.commit()
    with its_transactions() as session:
        assert its_events.up_to(session) == 3


def test_its_stream_gives_them_and_passes_over_none(
    its_database: Engine, its_transactions: Transactions, its_events: Events
) -> None:
    stream = EventStream(
        its_database, its_events, look_every=0.02, sign_of_life_after=0.05
    )
    with (
        its_transactions() as low,
        serving(stream) as site,
        site.follow() as follower,
    ):
        its_events.save(low, "low", {})
        with its_transactions.begin() as session:
            its_events.save(session, "high", {})
        assert follower.told_meanwhile() == []

        low.commit()
        assert follower.next_event() == Told(1, "low", {})
        assert follower.next_event() == Told(2, "high", {})

    with pytest.raises(NeverGivenOutError), stream.opened(3):
        pass


def test_the_clean_up_takes_its_old_ones(
    its_database: Engine, its_transactions: Transactions, its_events: Events
) -> None:
    with its_transactions.begin() as session:
        its_events.save(session, "old", {})
        session.execute(its_events.table.update().values(saved_at=text("'epoch'")))
        its_events.save(session, "new", {})

    with its_database.begin() as connection:
        before = datetime.now(UTC) - timedelta(hours=1)
        assert its_events.delete_before(connection, before) == 1
        assert its_events.after(connection, 0, 10) == ([Event(2, "new", {})], 2)
