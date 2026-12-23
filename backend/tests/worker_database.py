"""The one database a test process keeps for the tests that commit.

Template-owned, as conftest_infrastructure.py is, whose ``committed_app`` runs
on it. Each test gets it as a fresh clone of the run's template is: once a test
is over, whatever it left running is shut out of the database, and the database
is then emptied. That costs about 50 ms, where a clone and its drop cost 90 on
an idle server and a second or more beside other workers, since the drop of a
database asks PostgreSQL for a checkpoint.
"""

from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import TYPE_CHECKING

import psycopg
from sqlalchemy import make_url

if TYPE_CHECKING:
    from tests.conftest_infrastructure import RunDatabases

# Every table of the database, and whether its file holds anything: a row, or
# what a transaction that was rolled back left.
_TABLES = """
    SELECT name, pg_relation_size(name::regclass) > 0
    FROM (
        SELECT format('%I.%I', schemaname, tablename) AS name
        FROM pg_tables
        WHERE schemaname NOT IN ('pg_catalog', 'information_schema')
    )
"""

_SEQUENCES = """
    SELECT format('%I.%I', schemaname, sequencename) FROM pg_sequences
"""


def _connect(url: str) -> psycopg.Connection:
    """A connection to the database of an app's URL, which commits as its
    ``with`` block ends."""
    return psycopg.connect(
        make_url(url).set(drivername="postgresql").render_as_string(hide_password=False)
    )


@dataclass(frozen=True)
class _Content:
    """What a fresh clone of the run's template holds: the rows the revisions
    and the app's ``post_migration_hook`` wrote."""

    tables: frozenset[str]
    # By table, as COPY writes them. A table that holds none is not in it.
    rows: dict[str, bytes]
    # Each sequence's last value, and whether it has handed that one out.
    sequences: dict[str, tuple[int, bool]]

    @classmethod
    def read(cls, url: str) -> "_Content":
        with _connect(url) as connection:
            tables = dict(connection.execute(_TABLES).fetchall())
            rows = {}
            for table, holds_any in tables.items():
                if holds_any:
                    with connection.cursor().copy(f"COPY {table} TO STDOUT") as copy:
                        rows[table] = b"".join(copy)
            sequences = {
                name: connection.execute(
                    f"SELECT last_value, is_called FROM {name}"
                ).fetchone()
                for (name,) in connection.execute(_SEQUENCES).fetchall()
            }
        return cls(frozenset(tables), rows, sequences)

    def restore(self, url: str) -> None:
        """Empty a database that a test wrote to, and put this content back."""
        with _connect(url) as connection:
            connection.execute("SET LOCAL synchronous_commit = off")
            # No foreign key is checked as the rows come back, in any order.
            connection.execute("SET LOCAL session_replication_role = replica")
            tables = dict(connection.execute(_TABLES).fetchall())
            for table in tables.keys() - self.tables:
                connection.execute(f"DROP TABLE {table} CASCADE")
            written = [
                table
                for table, holds_any in tables.items()
                if holds_any and table in self.tables
            ]
            # CASCADE: PostgreSQL truncates no table another one refers to
            # without that one, empty or not.
            connection.execute(f"TRUNCATE {', '.join(written)} CASCADE")
            for table, rows in self.rows.items():
                with connection.cursor().copy(f"COPY {table} FROM STDIN") as copy:
                    copy.write(rows)
            connection.cursor().executemany(
                "SELECT setval(%s::regclass, %s, %s)",
                [(name, *state) for name, state in self.sequences.items()],
            )


class WorkerDatabase:
    """The test process's database, lent to one test at a time."""

    def __init__(self, run_databases: "RunDatabases") -> None:
        self._run_databases = run_databases
        self._content: _Content | None = None
        # None while a test has it, and after one that it could not be taken
        # back from: the next test then gets a new clone.
        self._url: str | None = None

    @contextmanager
    def lend(self) -> Generator[str]:
        """The database's URL, for the block; what the block writes is gone
        after it. Each block has a URL of its own."""
        url = self._url or self._run_databases.clone()
        self._url = None
        if self._content is None:
            self._content = _Content.read(url)
        try:
            yield url
        finally:
            # In this order: a thread the test left running would write into
            # the emptied database.
            url = self._run_databases.shut_out(url)
            self._content.restore(url)
            self._url = url
