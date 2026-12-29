#!/usr/bin/env python3
"""Moves data from the app that had it to the app that has it from now on, once on each
stage, while neither has a pod. `job.yaml` runs it, by the steps of `docs/data-moves.md`.

Usage:
    move.py <folder>

The folder has the script of one move, two files of SQL:

- `old_owner.sql` is one query. It runs in the old owner's database, in a transaction
  that can only read, and each row of its answer is one JSON object.
- `new_owner.sql` runs in the new owner's database, and has those objects in the
  temporary table `moved`, in its one column `data`. The answer of each query in it is
  printed as a table. What it raises ends the move.

All that is done at the new owner is one transaction: it has all of the data once the
last line says `Moved.`, and is as it was where that says `Not moved` and why. An error
of the database's own is told without its details, which can have a row's values in them.

The two databases are those of OLD_OWNER_URL and NEW_OWNER_URL.

Exit status:
    0  moved
    1  not moved
"""

import os
import sys
from pathlib import Path

import psycopg

AT_UTC = "SET LOCAL TimeZone TO 'UTC'"
"""JSON has a moment in the time zone of the session, so both have the same one."""


def _connect(url: str) -> psycopg.Connection:
    """A connection that can go through a pooler, which gives each transaction whichever
    connection to the server is free."""
    return psycopg.connect(url, prepare_threshold=None)


def _carry_over(folder: Path, old: psycopg.Connection, new: psycopg.Connection) -> None:
    """Has the old owner's objects in the table `moved` at the new one."""
    old.read_only = True
    old.execute(AT_UTC)
    new.execute(AT_UTC)
    new.execute("CREATE TEMPORARY TABLE moved (data jsonb NOT NULL) ON COMMIT DROP")
    query = (folder / "old_owner.sql").read_text()
    with (
        old.cursor().copy(f"COPY (\n{query}\n) TO STDOUT".encode()) as given,
        new.cursor().copy("COPY moved (data) FROM STDIN") as taken,
    ):
        for block in given:
            taken.write(block)


def _show(cursor: psycopg.Cursor) -> None:
    """Prints the answer that the cursor is at, under the names of its columns."""
    names = [column.name for column in cursor.description or []]
    rows = [["" if value is None else str(value) for value in row] for row in cursor]
    widths = [max(map(len, column)) for column in zip(names, *rows, strict=True)]
    print()
    for row in [names, ["-" * width for width in widths], *rows]:
        cells = zip(row, widths, strict=True)
        print("  ".join(cell.ljust(width) for cell, width in cells).rstrip())


def _move(folder: Path, old: psycopg.Connection, new: psycopg.Connection) -> None:
    print(f"From {old.info.dbname} to {new.info.dbname}.")
    _carry_over(folder, old, new)
    cursor = new.execute((folder / "new_owner.sql").read_bytes())
    while True:
        if cursor.description:
            _show(cursor)
        if not cursor.nextset():
            return


def main() -> int:
    [folder] = sys.argv[1:]
    try:
        # The new owner's is the outer one, so that nothing comes after its commit.
        with (
            _connect(os.environ["NEW_OWNER_URL"]) as new,
            _connect(os.environ["OLD_OWNER_URL"]) as old,
        ):
            _move(Path(folder), old, new)
    except psycopg.Error as error:
        print(f"\nNot moved: {error.diag.message_primary or error}")
        return 1
    print("\nMoved.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
