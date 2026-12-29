"""The PostgreSQL that the suite runs on, and the databases that it makes there."""

import os
import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager

import pytest
from sqlalchemy import Connection, Engine, create_engine, make_url, text
from sqlalchemy.engine import URL
from sqlalchemy.exc import OperationalError
from sqlalchemy.pool import NullPool

_PREFIX = "pilot_platform_test_"

_WAITS_SECONDS = 30
"""For how long the suite waits for a server, which in the build starts beside it."""


def server() -> URL:
    """The server: the environment's `postgres`, or the one that the setting names."""
    return make_url(
        os.environ.get(
            "TEST_DATABASE_ADMIN_URL",
            "postgresql+psycopg://postgres:postgres@localhost:5432/postgres",
        )
    )


def wait_for_the_server() -> None:
    """Ends the run where no server answers."""
    engine = create_engine(
        server(), poolclass=NullPool, connect_args={"connect_timeout": 3}
    )
    until = time.monotonic() + _WAITS_SECONDS
    while True:
        try:
            engine.connect().close()
            return
        except OperationalError as error:
            if time.monotonic() > until:
                shown = server().render_as_string(hide_password=True)
                pytest.exit(
                    f"PostgreSQL is not reachable at {shown}: {error.orig}. Set"
                    " TEST_DATABASE_ADMIN_URL to a server that the suite may make"
                    " databases on.",
                    returncode=1,
                )
            time.sleep(1)


@contextmanager
def of_a_run() -> Iterator[URL]:
    """A database for the time of a run, for a role of its name that owns it and has no
    other right, as an app's on a stage. Those of runs that died are dropped."""
    run = f"{_PREFIX}{uuid.uuid4().hex[:8]}"
    engine = create_engine(
        server(),
        isolation_level="AUTOCOMMIT",
        poolclass=NullPool,
        # By this another run knows that this one is alive.
        connect_args={"application_name": run},
    )
    with engine.connect() as connection:
        for left in _left_behind(connection):
            _drop(connection, left)
        connection.execute(text(f"CREATE ROLE \"{run}\" LOGIN PASSWORD '{run}'"))
        connection.execute(text(f'CREATE DATABASE "{run}" OWNER "{run}"'))
        try:
            yield server().set(database=run, username=run, password=run)
        finally:
            _drop(connection, run)


def _left_behind(connection: Connection) -> list[str]:
    return list(
        connection.execute(
            text(
                "SELECT rolname FROM pg_roles WHERE starts_with(rolname, :prefix)"
                " AND rolname NOT IN (SELECT application_name FROM pg_stat_activity)"
            ),
            {"prefix": _PREFIX},
        ).scalars()
    )


def _drop(connection: Connection, run: str) -> None:
    connection.execute(text(f'DROP DATABASE IF EXISTS "{run}" WITH (FORCE)'))
    connection.execute(text(f'DROP ROLE IF EXISTS "{run}"'))


def as_behind_the_pooler(url: URL) -> Engine:
    """An engine with a connection of its own for each transaction. The apps' pooler
    gives them whichever is free, so nothing may rest on having the same one again."""
    return create_engine(url, poolclass=NullPool)


def until_one_waits_for_a_row(engine: Engine) -> None:
    """Until a transaction in the engine's database waits for another one's lock."""
    waiting = text(
        "SELECT count(*) FROM pg_stat_activity"
        " WHERE datname = current_database() AND wait_event_type = 'Lock'"
    )
    until = time.monotonic() + 10
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as connection:
        while not connection.scalar(waiting):
            assert time.monotonic() < until, "nobody waits"
            time.sleep(0.005)
