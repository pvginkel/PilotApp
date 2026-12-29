"""Helpers for tests of what the database refuses, and of who waits in it."""

import time

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session


def violated_constraint(session: Session) -> str:
    """Flush, and return the name of the constraint the flush violates."""
    with pytest.raises(IntegrityError) as raised:
        session.flush()
    return raised.value.orig.diag.constraint_name


def wait_until_one_waits(engine: Engine) -> None:
    """Until a transaction in this database waits for a lock that another one holds."""
    deadline = time.perf_counter() + 10
    waiting = text(
        "SELECT count(*) FROM pg_stat_activity"
        " WHERE datname = current_database() AND wait_event_type = 'Lock'"
    )
    while True:
        with engine.connect() as connection:
            if connection.execute(waiting).scalar_one():
                return
        assert time.perf_counter() < deadline, "nobody waits"
        time.sleep(0.01)
