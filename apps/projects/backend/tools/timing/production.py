"""Production's record copied into the timing's PostgreSQL (F154.9), a
database of its own beside the history's, with the figures a timing of it
reports read from production at the copy.

    URL=$(cexec iac python3 tools/timing/instance.py url)
    python3 tools/timing/production.py --into "$URL" --out tools/timing/results/production/copy.json

Production is read through its read-only login, `PILOTAPP_PRD_DB_HOST`,
`PILOTAPP_PRD_DB_NAME`, `PILOTAPP_PRD_DB_USER` and
`PILOTAPP_PRD_DB_PASSWORD`, and written nothing: `pg_dump` reads it in one
transaction, which its pooler, in transaction mode, holds on one server
connection throughout. The dump is restored into `DATABASE` on the
instance, the copy before it dropped first, then vacuumed and analysed, as
autovacuum leaves production. A restore is written dense, without the dead
rows and free space production's updates leave, so production's size on
disk and its bytes per Call are read from production itself, the copy's
beside them. The settings that bear on a plan or a time are read from both
and those that differ printed, the instance being production's settings
(`instance.yaml`). `--out` holds figures and settings alone, nothing of the
record's own.

Run where `pg_dump` and `pg_restore` are, the dev container, with the
instance up; standard library only, so that it runs with no environment of
the backend's.
"""

import argparse
import json
import os
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import unquote, urlsplit

DATABASE = "production"
"""The copy's database on the instance, beside the history's `pilot`."""

SETTINGS = (
    "server_version",
    "shared_buffers",
    "effective_cache_size",
    "work_mem",
    "hash_mem_multiplier",
    "temp_file_limit",
    "max_parallel_workers_per_gather",
    "max_parallel_workers",
    "max_worker_processes",
    "parallel_setup_cost",
    "parallel_tuple_cost",
    "min_parallel_table_scan_size",
    "min_parallel_index_scan_size",
    "seq_page_cost",
    "random_page_cost",
    "cpu_tuple_cost",
    "cpu_index_tuple_cost",
    "cpu_operator_cost",
    "effective_io_concurrency",
    "io_method",
    "jit",
    "default_statistics_target",
)
"""The settings that bear on a statement's plan or its time, the workers
per read and `work_mem` among them."""

SETTINGS_SQL = (
    "SELECT name, current_setting(name) FROM pg_settings WHERE name IN ("
    + ", ".join(f"'{name}'" for name in SETTINGS)
    + ") ORDER BY name"
)

FIGURES_SQL = (
    "SELECT count(*), pg_database_size(current_database()), "
    "pg_total_relation_size('calls'), "
    "(SELECT version_num FROM alembic_version) FROM calls"
)
"""A record's Calls, its size on disk, the Calls' table with its indexes,
and the revision its schema is at."""


def production() -> dict[str, str]:
    """The environment that reaches production through its read-only login."""
    return {
        **os.environ,
        "PGHOST": os.environ["PILOTAPP_PRD_DB_HOST"],
        "PGDATABASE": os.environ["PILOTAPP_PRD_DB_NAME"],
        "PGUSER": os.environ["PILOTAPP_PRD_DB_USER"],
        "PGPASSWORD": os.environ["PILOTAPP_PRD_DB_PASSWORD"],
    }


def instance(url: str, database: str) -> dict[str, str]:
    """The environment that reaches `database` on the instance at `url`,
    as `instance.py url` gives it."""
    parts = urlsplit(url)
    assert parts.hostname and parts.username and parts.password
    return {
        **os.environ,
        "PGHOST": parts.hostname,
        "PGPORT": str(parts.port or 5432),
        "PGUSER": unquote(parts.username),
        "PGPASSWORD": unquote(parts.password),
        "PGDATABASE": database,
    }


def _query(env: dict[str, str], sql: str) -> list[list[str]]:
    found = subprocess.run(
        ["psql", "-X", "-A", "-t", "-F", "\t", "-v", "ON_ERROR_STOP=1", "-c", sql],
        env=env,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    return [line.split("\t") for line in found.splitlines() if line]


def figures(row: list[str]) -> dict[str, object]:
    """A record's figures from `FIGURES_SQL`'s row: its bytes per Call are
    those of the Calls' table with its indexes."""
    calls, database_bytes, calls_bytes, revision = row
    return {
        "calls": int(calls),
        "database_bytes": int(database_bytes),
        "calls_bytes": int(calls_bytes),
        "bytes_per_call": round(int(calls_bytes) / int(calls)),
        "revision": revision,
    }


def differing(
    one: dict[str, str], other: dict[str, str]
) -> dict[str, tuple[str | None, str | None]]:
    """The settings `one` and `other` hold differently, with both values."""
    return {
        name: (one.get(name), other.get(name))
        for name in sorted(one.keys() | other.keys())
        if one.get(name) != other.get(name)
    }


def copy(source: dict[str, str], admin: dict[str, str], into: dict[str, str]) -> None:
    """Production dumped and restored into `into`'s database, which `admin`
    drops and creates first, then vacuumed and analysed."""
    database = into["PGDATABASE"]
    _query(admin, f"DROP DATABASE IF EXISTS {database} WITH (FORCE)")
    _query(admin, f"CREATE DATABASE {database}")
    dump = subprocess.Popen(
        ["pg_dump", "--format=custom", "--compress=0", "--no-owner", "--no-privileges"],
        env=source,
        stdout=subprocess.PIPE,
    )
    assert dump.stdout is not None
    restored = subprocess.run(
        [
            "pg_restore",
            "--no-owner",
            "--no-privileges",
            "--exit-on-error",
            f"--dbname={database}",
        ],
        env=into,
        stdin=dump.stdout,
    )
    dump.stdout.close()
    if dump.wait() or restored.returncode:
        raise SystemExit(
            f"the copy failed: pg_dump {dump.returncode}, "
            f"pg_restore {restored.returncode}"
        )
    _query(into, "VACUUM (ANALYZE)")


def settings(env: dict[str, str]) -> dict[str, str]:
    return {row[0]: row[1] for row in _query(env, SETTINGS_SQL)}


def main(argv: list[str]) -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--into", required=True, help="the instance's URL")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)

    source = production()
    into = instance(args.into, DATABASE)
    taken_at = datetime.now(UTC)
    at_production = figures(_query(source, FIGURES_SQL)[0])
    production_settings = settings(source)
    copy(source, instance(args.into, "postgres"), into)
    at_copy = figures(_query(into, FIGURES_SQL)[0])
    copy_settings = settings(into)
    moved = differing(production_settings, copy_settings)
    for name, (there, here) in moved.items():
        print(f"{name}: production {there}, the instance {here}")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(
        json.dumps(
            {
                "taken_at": taken_at.isoformat(),
                "database": DATABASE,
                "production": {**at_production, "settings": production_settings},
                "copy": {**at_copy, "settings": copy_settings},
                "differing": moved,
            },
            indent=1,
        )
        + "\n"
    )


if __name__ == "__main__":
    main(sys.argv[1:])
