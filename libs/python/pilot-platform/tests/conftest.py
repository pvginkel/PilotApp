"""The fixtures of the suite: an app's database with a thing of its own in it, whose
changes the events tell of."""

from collections.abc import Iterator

import pytest
from sqlalchemy import URL, Engine, text
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

from pilot_platform.events.saved import Events
from pilot_platform.events.stream import EventStream
from tests import databases
from tests.following import Site, serving


class Model(DeclarativeBase):
    pass


class Lamp(Model):
    __tablename__ = "lamps"

    name: Mapped[str] = mapped_column(primary_key=True)
    state: Mapped[str]


_EVENTS = Events(Model.metadata)

Transactions = sessionmaker[Session]


def pytest_configure() -> None:
    databases.wait_for_the_server()


@pytest.fixture(scope="session")
def database() -> Iterator[URL]:
    with databases.of_a_run() as url:
        Model.metadata.create_all(databases.as_behind_the_pooler(url))
        yield url


@pytest.fixture
def engine(database: URL) -> Engine:
    """The app's engine, on its database as it is made: empty, and with no number given
    out."""
    engine = databases.as_behind_the_pooler(database)
    with engine.begin() as connection:
        # Where a test left a transaction open.
        connection.execute(text("SET LOCAL lock_timeout = '10s'"))
        connection.execute(text("TRUNCATE app_events, lamps RESTART IDENTITY"))
    return engine


@pytest.fixture
def transactions(engine: Engine) -> Transactions:
    """The app's sessions, one for each transaction."""
    return sessionmaker(engine)


@pytest.fixture
def events() -> Events:
    return _EVENTS


@pytest.fixture
def site(engine: Engine, events: Events) -> Iterator[Site]:
    """The app's stream, over HTTP. It looks for events many times a second and says so."""
    stream = EventStream(engine, events, look_every=0.02, sign_of_life_after=0.05)
    with serving(stream) as site:
        yield site
