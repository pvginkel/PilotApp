"""The fixtures of one app that follows another: a board's database, and the lamps."""

from collections.abc import Iterator

import pytest
from sqlalchemy import URL, Engine, text

from pilot_platform.events.saved import Events
from tests import databases
from tests.sides import BoardModel, Lamps


@pytest.fixture(scope="session")
def boards_database() -> Iterator[URL]:
    with databases.of_a_run() as url:
        BoardModel.metadata.create_all(databases.as_behind_the_pooler(url))
        yield url


@pytest.fixture
def boards_engine(boards_database: URL) -> Engine:
    engine = databases.as_behind_the_pooler(boards_database)
    with engine.begin() as connection:
        connection.execute(text("SET LOCAL lock_timeout = '10s'"))
        connection.execute(text("TRUNCATE followed_apps, copies, acts"))
    return engine


@pytest.fixture
def lamps(engine: Engine, events: Events) -> Iterator[Lamps]:
    lamps = Lamps(engine, events)
    yield lamps
    lamps.stop()
