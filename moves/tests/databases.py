"""The PostgreSQL that the suite runs on, and the databases that it makes there."""

import os
import time
import uuid
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from typing import Any, NamedTuple

import psycopg
import pytest
from psycopg.conninfo import conninfo_to_dict, make_conninfo
from psycopg.rows import dict_row
from psycopg.sql import SQL, Identifier, Placeholder

_PREFIX = "pilot_moves_test_"

_WAITS_SECONDS = 30
"""For how long the suite waits for a server, which in the build starts beside it."""

Row = dict[str, Any]


def _server() -> str:
    """The server: the environment's `postgres`, or the one that the setting names, in
    the form that the backends' suites take it in."""
    named = os.environ.get(
        "TEST_DATABASE_ADMIN_URL",
        "postgresql+psycopg://postgres:postgres@localhost:5432/postgres",
    )
    return named.replace("+psycopg", "")


def host() -> str:
    """The server as a URL has it."""
    server = conninfo_to_dict(_server())
    return f"{server['host']}:{server.get('port', 5432)}"


def wait_for_the_server() -> None:
    """Ends the run where no server answers."""
    until = time.monotonic() + _WAITS_SECONDS
    while True:
        try:
            psycopg.connect(_server(), connect_timeout=3).close()
            return
        except psycopg.OperationalError as error:
            if time.monotonic() > until:
                pytest.exit(
                    f"PostgreSQL is not reachable at {host()}: {error}. Set"
                    " TEST_DATABASE_ADMIN_URL to a server that the suite may make"
                    " databases on.",
                    returncode=1,
                )
            time.sleep(1)


class Database(NamedTuple):
    """A database of an app's, whose role of the same name owns it and has no other
    right, as on a stage."""

    name: str
    role: str

    @property
    def secret(self) -> dict[str, str]:
        """The keys of the Secret that has its login on a stage."""
        return {"database": self.name, "username": self.role, "password": self.role}

    def _connect(self) -> psycopg.Connection[Row]:
        login = {"dbname": self.name, "user": self.role, "password": self.role}
        return psycopg.connect(make_conninfo(_server(), **login), row_factory=dict_row)

    def rows(self, table: str) -> list[Row]:
        """The whole table, in the order of its ids."""
        query = SQL("SELECT * FROM {} ORDER BY id").format(Identifier(table))
        with self._connect() as connection:
            return connection.execute(query).fetchall()

    def put(self, table: str, *rows: Mapping[str, Any]) -> None:
        with self._connect() as connection:
            for row in rows:
                insert = SQL("INSERT INTO {} ({}) VALUES ({})").format(
                    Identifier(table),
                    SQL(", ").join(map(Identifier, row)),
                    SQL(", ").join(map(Placeholder, row)),
                )
                connection.execute(insert, row)

    def run(self, statement: str) -> None:
        with self._connect() as connection:
            connection.execute(statement.encode())


class Databases:
    """The databases of a run."""

    def __init__(self, admin: psycopg.Connection, run: str) -> None:
        self._admin = admin
        self._run = run
        self._made = 0

    def make(self, app: str, like: Database | None = None) -> Database:
        """An empty database of an app's, or one with all that another one has."""
        role = f"{self._run}_{app}"
        if not self._admin.execute(
            "SELECT FROM pg_roles WHERE rolname = %s", [role]
        ).rowcount:
            login = SQL("CREATE ROLE {} LOGIN PASSWORD {}")
            self._admin.execute(login.format(Identifier(role), role))
        self._made += 1
        made = Database(f"{role}_{self._made}", role)
        self._admin.execute(
            SQL("CREATE DATABASE {} OWNER {} TEMPLATE {}").format(
                Identifier(made.name),
                Identifier(role),
                Identifier(like.name if like else "template1"),
            )
        )
        return made


@contextmanager
def of_a_run() -> Iterator[Databases]:
    """The databases that are made in the block are gone behind it, and so are those of
    runs that died."""
    run = f"{_PREFIX}{uuid.uuid4().hex[:8]}"
    # By the name of its connection another run knows that this one is alive.
    with psycopg.connect(_server(), autocommit=True, application_name=run) as admin:
        _drop_what_is_not_of(admin, "SELECT application_name FROM pg_stat_activity")
        try:
            yield Databases(admin, run)
        finally:
            _drop_what_is_not_of(
                admin,
                "SELECT application_name FROM pg_stat_activity"
                " WHERE pid <> pg_backend_pid()",
            )


def _drop_what_is_not_of(admin: psycopg.Connection, alive: str) -> None:
    """Drops each database and each role of a run that the query has not."""
    length = len(_PREFIX) + 8
    for kind, column, table in (
        ("DATABASE", "datname", "pg_database"),
        ("ROLE", "rolname", "pg_roles"),
    ):
        dead = admin.execute(
            f"SELECT {column} FROM {table} WHERE starts_with({column}, %s)"
            f" AND left({column}, %s) NOT IN ({alive})".encode(),
            [_PREFIX, length],
        ).fetchall()
        force = SQL(" WITH (FORCE)" if kind == "DATABASE" else "")
        for (name,) in dead:
            drop = SQL("DROP {} IF EXISTS {}{}")
            admin.execute(drop.format(SQL(kind), Identifier(name), force))
