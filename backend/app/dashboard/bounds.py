"""The bounds every statement of the dashboard's engine runs under (F154.5).

- **A read-only transaction under a timeout**, of the engine's own: a read
  ends the caller's transaction first, so that it waits for its slot
  holding no connection of the database's, then opens one, read only, and
  rolls it back at its end. The timeout bounds the read whole, its wait for
  a slot and every statement it runs: each statement's `statement_timeout`
  is set, as it is sent, to what is left of it. The reads of one answer
  share one deadline, an entry's and the answer's own, so that an answer
  behind the proxies in front of `/api/` is given or refused before they
  stop waiting (nginx's `proxy_read_timeout`, 60 s). Every setting of a
  read is made per transaction, `SET LOCAL` as `configure_engine()` sets
  JIT off (app/startup.py): the stages reach PostgreSQL through a pooler in
  transaction mode. In the suite the transaction is a savepoint of the
  test's, and its rollback restores the test's own settings.
- **`work_mem` is never raised**: every statement runs at the cluster's own,
  4MB in production, since past an instance's memory limit there is no
  refusal to give, PostgreSQL restarting and every app's connections
  dropping.
- **A view's reads parallel, a count's serial**: a view's read, the one a
  person waits on, runs at the cluster's own parallel workers per
  statement; a read of a count's task at none
  (`max_parallel_workers_per_gather`), its numbers coming after the view.
- **A refusal with a reason**: a statement past the timeout, PostgreSQL's
  57014, and one the cluster ended at its `temp_file_limit`, 53400, are each
  refused as what they are (`QueryRefusedException`); a statement past the
  timeout of a read whose wait for a slot took longer than its statements
  then ran is refused as the engine busy, the wait having taken their time.
- **Statements at once**: the engine's reads hold a slot each, at most
  `at_once` of them, fewer than the app's pool holds, so that a burst from
  several tabs and tools leaves the pool to the rest of the app; and since
  the cluster's limit on temporary files is per process, the slots also cap
  the disk a burst can take. The reads of the count tasks, all of them
  together, hold one slot fewer, so that a view's read always finds one
  they leave. A read that finds no slot free within the timeout is refused.
"""

import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from sqlalchemy import event, text
from sqlalchemy.engine import Connection
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.exceptions import ConfigurationError, QueryRefusedException

TIMEOUT = "57014"
"""PostgreSQL's code for a statement cancelled, at its timeout among others."""

TEMP_FILE_LIMIT = "53400"
"""PostgreSQL's code for a limit of its configuration exceeded, the one on
temporary files among them."""


class Bounds:
    """The engine's bounds, the process's one: its timeout, and its slots,
    `at_once` of them, fewer than `pool`, the connections the app's pool
    holds, and at least two, the count tasks' reads holding one fewer."""

    def __init__(self, timeout_seconds: float, at_once: int, pool: int) -> None:
        if at_once >= pool:
            raise ConfigurationError(
                f"DASHBOARD_STATEMENTS_AT_ONCE is {at_once}, and the app's pool "
                f"holds {pool} connections: the engine's statements at once "
                "must leave the pool some"
            )
        self.timeout_seconds = timeout_seconds
        self.at_once = at_once
        self._slots = threading.BoundedSemaphore(at_once)
        self._counts = threading.BoundedSemaphore(at_once - 1)
        self._unheld = threading.Event()
        self._unheld.set()

    def hold(self, held: bool) -> None:
        """For a spec, through `PUT /api/testing/dashboard-bounds`: while
        held, each read that may be held waits, before its slot, until the
        hold ends, refused where its deadline passes first."""
        if held:
            self._unheld.clear()
        else:
            self._unheld.set()

    def deadline(self) -> float:
        """The end of the timeout from now, on `time.monotonic()`'s clock,
        for the reads of one answer to share."""
        return time.monotonic() + self.timeout_seconds

    @contextmanager
    def read(
        self,
        db: Session,
        deadline: float | None = None,
        holdable: bool = False,
        count: bool = False,
    ) -> Iterator[Session]:
        """`db` in a read-only transaction of its own, once a slot is free,
        for the engine's statements, the wait and the statements together
        before `deadline`, the timeout from now where none is given; the
        caller's transaction committed first, so a caller with writes of its
        own makes them after; a `holdable` read waiting first while a spec
        holds it (`hold`); a `count` task's read in one of the counts' slots
        and serial. `QueryRefusedException` where the deadline had passed,
        no slot freed, or a statement ran past what was left of the deadline
        or the limit on temporary files."""
        db.commit()
        if deadline is None:
            deadline = self.deadline()
        if holdable and not self._unheld.wait(
            timeout=max(deadline - time.monotonic(), 0)
        ):
            raise self._timeout()
        waiting = time.monotonic()
        if deadline - waiting <= 0:
            raise self._timeout()
        with self._slot(deadline, count):
            given = time.monotonic()
            try:
                db.execute(text("SET TRANSACTION READ ONLY"))
                if count:
                    db.execute(text("SET LOCAL max_parallel_workers_per_gather = 0"))
                connection = db.connection()

                def bounded(
                    conn: Connection,
                    cursor: Any,
                    statement: str,
                    parameters: Any,
                    context: Any,
                    executemany: bool,
                ) -> None:
                    # A statement_timeout of 0 is none at all: one sent with
                    # nothing left of the read gets 1 ms.
                    left = round((deadline - time.monotonic()) * 1000)
                    cursor.execute(f"SET LOCAL statement_timeout = {max(left, 1)}")

                event.listen(connection, "before_cursor_execute", bounded)
                try:
                    yield db
                except DBAPIError as error:
                    refusal = self._refusal(error, given - waiting, given)
                    if refusal is None:
                        raise
                    raise refusal from error
                finally:
                    event.remove(connection, "before_cursor_execute", bounded)
            finally:
                db.rollback()

    @contextmanager
    def _slot(self, deadline: float, count: bool) -> Iterator[None]:
        """One of the engine's slots, a count's read taking one of the
        counts' first, each before `deadline`."""
        if not count:
            with self._taken(self._slots, deadline, f"its {self.at_once}"):
                yield
            return
        with (
            self._taken(self._counts, deadline, f"the counts' {self.at_once - 1}"),
            self._taken(self._slots, deadline, f"its {self.at_once}"),
        ):
            yield

    @contextmanager
    def _taken(
        self, slots: threading.BoundedSemaphore, deadline: float, held: str
    ) -> Iterator[None]:
        if not slots.acquire(timeout=max(deadline - time.monotonic(), 0)):
            raise QueryRefusedException(
                "busy",
                f"the engine already runs {held} statements at once and none "
                f"ended within {_seconds(self.timeout_seconds)}",
            )
        try:
            yield
        finally:
            slots.release()

    def _refusal(
        self, error: DBAPIError, waited: float, given: float
    ) -> QueryRefusedException | None:
        code = getattr(error.orig, "sqlstate", None)
        if code == TIMEOUT:
            if waited > time.monotonic() - given:
                return QueryRefusedException(
                    "busy",
                    f"its read waited {waited:.1f} s for one of the engine's "
                    f"{self.at_once} statements at once, which left its "
                    "statements too little of the timeout of "
                    f"{_seconds(self.timeout_seconds)}",
                )
            return self._timeout()
        if code == TEMP_FILE_LIMIT:
            return QueryRefusedException(
                "temp_file_limit",
                "a statement needed more temporary disk than the database "
                "allows one: a shorter time range or a narrower scope reads less",
            )
        return None

    def _timeout(self) -> QueryRefusedException:
        return QueryRefusedException(
            "timeout",
            "its read ran past the engine's timeout of "
            f"{_seconds(self.timeout_seconds)}: a shorter time range or a "
            "narrower scope reads less",
        )


def _seconds(seconds: float) -> str:
    whole = int(seconds)
    return f"{whole} s" if whole == seconds else f"{seconds:g} s"
