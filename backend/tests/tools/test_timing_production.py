"""Production's copy (`tools/timing/production.py`, F154.9): the instance
reached as its URL names it, a record's figures read from its row, the
settings that differ named with both values, and every setting read one
PostgreSQL has."""

from sqlalchemy import text
from sqlalchemy.orm import Session as DbSession

from tools.timing.production import SETTINGS, SETTINGS_SQL, differing, figures, instance


def test_the_instance_is_reached_as_its_url_names_it() -> None:
    found = instance(
        "postgresql+psycopg://postgres:p%40ss@pilot-timing.development.svc:5432",
        "production",
    )

    assert (
        found["PGHOST"],
        found["PGPORT"],
        found["PGUSER"],
        found["PGPASSWORD"],
        found["PGDATABASE"],
    ) == ("pilot-timing.development.svc", "5432", "postgres", "p@ss", "production")


def test_a_records_bytes_per_call_are_its_calls_table_s() -> None:
    assert figures(["740063", "2326320831", "735322112", "0060"]) == {
        "calls": 740063,
        "database_bytes": 2326320831,
        "calls_bytes": 735322112,
        "bytes_per_call": 994,
        "revision": "0060",
    }


def test_the_settings_held_otherwise_are_named_with_both_values() -> None:
    found = differing(
        {"work_mem": "4MB", "jit": "on"},
        {"work_mem": "8MB", "jit": "on", "io_method": "worker"},
    )

    assert found == {"io_method": (None, "worker"), "work_mem": ("4MB", "8MB")}


def test_every_setting_read_is_one_postgresql_has(session: DbSession) -> None:
    found = {row[0]: row[1] for row in session.execute(text(SETTINGS_SQL))}

    assert found.keys() == set(SETTINGS)
