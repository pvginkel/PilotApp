"""The PostgreSQL that the suite runs on, and the databases that it makes there."""

import os
import time
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager

import psycopg
import pytest
from psycopg.sql import SQL, Identifier

_PREFIX = "pilot_tools_test_"

_WAITS_SECONDS = 30
"""For how long the suite waits for a server, which in the build starts beside it."""


def _server() -> str:
    """The server: the environment's `postgres`, or the one that the setting names, in
    the form that the backends' suites take it in."""
    return os.environ.get(
        "TEST_DATABASE_ADMIN_URL",
        "postgresql+psycopg://postgres:postgres@localhost:5432/postgres",
    )


def _connect(name: str = "") -> psycopg.Connection:
    return psycopg.connect(
        _server().replace("+psycopg", ""),
        autocommit=True,
        connect_timeout=3,
        application_name=name,
    )


def wait_for_the_server() -> None:
    """Ends the run where no server answers."""
    until = time.monotonic() + _WAITS_SECONDS
    while True:
        try:
            _connect().close()
            return
        except psycopg.OperationalError as error:
            if time.monotonic() > until:
                pytest.exit(
                    f"PostgreSQL is not reachable: {error}. Set TEST_DATABASE_ADMIN_URL"
                    " to a server that the suite may make databases on.",
                    returncode=1,
                )
            time.sleep(1)


@contextmanager
def of_a_run() -> Iterator[Callable[[str], str]]:
    """Makes an empty database for the app of a name, and gives its address. Those that
    are made in the block are gone behind it, and so are those of runs that died."""
    run = f"{_PREFIX}{uuid.uuid4().hex[:8]}"
    # By the name of its connection another run knows that this one is alive.
    with _connect(run) as admin:

        def make(app: str) -> str:
            name = f"{run}_{app}"
            admin.execute(SQL("CREATE DATABASE {}").format(Identifier(name)))
            return f"{_server().rpartition('/')[0]}/{name}"

        _drop_what_is_not_of(admin, "SELECT application_name FROM pg_stat_activity")
        try:
            yield make
        finally:
            _drop_what_is_not_of(
                admin,
                "SELECT application_name FROM pg_stat_activity"
                " WHERE pid <> pg_backend_pid()",
            )


def _drop_what_is_not_of(admin: psycopg.Connection, alive: str) -> None:
    """Drops each database of a run that the query has not."""
    dead = admin.execute(
        "SELECT datname FROM pg_database WHERE starts_with(datname, %s)"
        f" AND left(datname, %s) NOT IN ({alive})".encode(),
        [_PREFIX, len(_PREFIX) + 8],
    ).fetchall()
    for (name,) in dead:
        drop = SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)")
        admin.execute(drop.format(Identifier(name)))
