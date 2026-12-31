"""The bounds every statement of the dashboard's engine runs under (F154.5).

- **A read-only transaction under a timeout**, of the engine's own: a read
  ends the caller's transaction first, so that it waits for its slot
  holding no connection of the database's, then opens one, read only, and
  rolls it back at its end. The timeout bounds the read whole, its wait for
  a slot and every statement it runs: each statement's `statement_timeout`
  is set, as it is sent, to what is left of it. The reads of one answer
  share one deadline, an entry's and the answer's own, so that an answer
  behind the proxies in front of `/api/` is given or refused before they
  stop waiting (nginx's `proxy_read_timeout`, 60 s). The digest's reads
  each have a deadline of their own, and nginx gives it 300 s, as it does
  a view in words. Every setting of a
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
  (`max_parallel_workers_per_gather`), its numbers coming after the view,
  and so does a view's read its caller asks `serial`, one the workers only
  slow (D334).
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
  they leave. A slot that frees goes to the read that has waited for one
  longest, so that a task reading statement after statement takes its slot
  again only behind the reads already waiting. A read that finds no slot
  free within the timeout is refused.
- **A read stops when whoever asked for it is gone** (F154.11): a view's
  read when its request's client has closed the connection, as Waitress
  tells while the request runs (`backend/run.py`,
  "channel_request_lookahead=1,"), a count's when its task is cancelled.
  The read checks before it waits, while it waits for a slot and before
  each statement, and every `POLL` while it runs, the statement running
  then cancelled through the database's cancel request; it is refused
  (`ReadStoppedException`) and frees its slot.
"""

import threading
import time
from collections import deque
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any, Literal, get_args

from flask import has_request_context, request
from sqlalchemy import event, text
from sqlalchemy.engine import Connection
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.exceptions import (
    ConfigurationError,
    QueryRefusedException,
    ReadStoppedException,
)

TIMEOUT = "57014"
"""PostgreSQL's code for a statement cancelled, at its timeout among others."""

TEMP_FILE_LIMIT = "53400"
"""PostgreSQL's code for a limit of its configuration exceeded, the one on
temporary files among them."""

POLL = 0.1
"""How often, in seconds, a read that runs or waits for a slot checks
whether whoever asked for it is gone."""

Gone = Callable[[], bool]
"""Whether whoever asked for a read is gone."""

Holdable = Literal["counts", "strip"]
"""The reads a spec may hold or have refused by themselves: By's counts after
their first statement, and a series' events strip."""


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
        self._slots = _Slots(at_once)
        self._counts = _Slots(at_once - 1)
        self._refused: frozenset[Holdable] = frozenset()
        self._unheld = {name: threading.Event() for name in get_args(Holdable)}
        self.hold()

    def hold(self, *held: Holdable) -> None:
        """For a spec, through `PUT /api/projects/testing/dashboard-bounds`: from now
        on each read `held` waits, before its slot, until a later call leaves
        it out, refused where its deadline passes first; every other goes
        on."""
        for name, unheld in self._unheld.items():
            if name in held:
                unheld.clear()
            else:
                unheld.set()

    def refuse(self, *refused: Holdable) -> None:
        """For a spec, as `hold`: from now on each read `refused`, one that
        was held among them, is refused as past its deadline; no other
        is."""
        self._refused = frozenset(refused)

    def deadline(self) -> float:
        """The end of the timeout from now, on `time.monotonic()`'s clock,
        for the reads of one answer to share."""
        return time.monotonic() + self.timeout_seconds

    @contextmanager
    def read(
        self,
        db: Session,
        deadline: float | None = None,
        holdable: Holdable | None = None,
        count: bool = False,
        gone: Gone | None = None,
        serial: bool = False,
    ) -> Iterator[Session]:
        """`db` in a read-only transaction of its own, once a slot is free,
        for the engine's statements, the wait and the statements together
        before `deadline`, the timeout from now where none is given; the
        caller's transaction committed first, so a caller with writes of its
        own makes them after; a `holdable` read waiting first while a spec
        holds it (`hold`), and refused where one refuses it (`refuse`); a `count` task's read in one of the counts' slots
        and serial, a `serial` view's read in a slot of the engine's; stopped
        once `gone`, the request's client gone where none is given and
        Waitress serves the request.
        `QueryRefusedException` where the deadline had passed, no slot
        freed, or a statement ran past what was left of the deadline or the
        limit on temporary files; `ReadStoppedException` where it stopped."""
        db.commit()
        if deadline is None:
            deadline = self.deadline()
        if gone is None:
            gone = _client_gone()
        if gone is not None and gone():
            raise ReadStoppedException()
        if holdable is not None and (
            not self._unheld[holdable].wait(max(deadline - time.monotonic(), 0))
            or holdable in self._refused
        ):
            raise self._timeout()
        waiting = time.monotonic()
        if deadline - waiting <= 0:
            raise self._timeout()
        with self._slot(deadline, count, gone):
            given = time.monotonic()
            try:
                db.execute(text("SET TRANSACTION READ ONLY"))
                if count or serial:
                    db.execute(text("SET LOCAL max_parallel_workers_per_gather = 0"))
                connection = db.connection()
                watch = _Watch(connection, gone, deadline)

                def bounded(
                    conn: Connection,
                    cursor: Any,
                    statement: str,
                    parameters: Any,
                    context: Any,
                    executemany: bool,
                ) -> None:
                    if watch.check():
                        raise ReadStoppedException()
                    # A statement_timeout of 0 is none at all: one sent with
                    # nothing left of the read gets 1 ms.
                    left = round((deadline - time.monotonic()) * 1000)
                    cursor.execute(f"SET LOCAL statement_timeout = {max(left, 1)}")

                event.listen(connection, "before_cursor_execute", bounded)
                try:
                    with watch.watching():
                        yield db
                except DBAPIError as error:
                    if watch.stopped:
                        raise ReadStoppedException() from error
                    refusal = self._refusal(error, given - waiting, given)
                    if refusal is None:
                        raise
                    raise refusal from error
                finally:
                    event.remove(connection, "before_cursor_execute", bounded)
            finally:
                db.rollback()

    @contextmanager
    def _slot(self, deadline: float, count: bool, gone: Gone | None) -> Iterator[None]:
        """One of the engine's slots, a count's read taking one of the
        counts' first, each before `deadline`."""
        if not count:
            with self._taken(self._slots, deadline, f"its {self.at_once}", gone):
                yield
            return
        with (
            self._taken(
                self._counts, deadline, f"the counts' {self.at_once - 1}", gone
            ),
            self._taken(self._slots, deadline, f"its {self.at_once}", gone),
        ):
            yield

    @contextmanager
    def _taken(
        self, slots: "_Slots", deadline: float, held: str, gone: Gone | None
    ) -> Iterator[None]:
        ended = slots.take(deadline, gone)
        if ended is not None:
            if gone is not None and gone():
                raise ReadStoppedException()
            raise QueryRefusedException(
                "busy",
                f"the engine already runs {held} statements at once and "
                + _went(ended, _seconds(self.timeout_seconds)),
            )
        try:
            yield
        finally:
            slots.give()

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


class _Slots:
    """`count` slots, each one that frees handed to the read that has waited
    for one longest."""

    def __init__(self, count: int) -> None:
        self._free = count
        self._waiting: deque[threading.Event] = deque()
        self._ended = 0
        self._lock = threading.Lock()

    def take(self, deadline: float, gone: Gone | None) -> int | None:
        """A slot, waited for before `deadline` and while `gone` is false:
        none where one was taken, else how many ended while it waited, each
        handed to a read that had waited longer."""
        with self._lock:
            if self._free:
                self._free -= 1
                return None
            given = threading.Event()
            self._waiting.append(given)
            ended = self._ended
        while not given.wait(max(min(deadline - time.monotonic(), POLL), 0)):
            if time.monotonic() < deadline and (gone is None or not gone()):
                continue
            with self._lock:
                if given.is_set():
                    return None
                self._waiting.remove(given)
                return self._ended - ended
        return None

    def give(self) -> None:
        """A slot ended: handed to the read waiting longest, else free."""
        with self._lock:
            self._ended += 1
            if self._waiting:
                self._waiting.popleft().set()
            else:
                self._free += 1


class _Watch:
    """A read's watch, while it runs, on whether whoever asked for it is
    gone, every `POLL`: once gone, the statement running on the read's
    connection cancelled, again each `POLL` until the read ends."""

    def __init__(
        self, connection: Connection, gone: Gone | None, deadline: float
    ) -> None:
        self.stopped = False
        self._gone = gone
        self._deadline = deadline
        self._driver: Any = connection.connection.driver_connection
        self._ended = threading.Event()
        self._thread = (
            None
            if gone is None
            else threading.Thread(
                target=self._watch, name="dashboard-read-watch", daemon=True
            )
        )

    def check(self) -> bool:
        """Whether the read is stopped, whoever asked for it gone."""
        if not self.stopped and self._gone is not None and self._gone():
            self.stopped = True
        return self.stopped

    @contextmanager
    def watching(self) -> Iterator[None]:
        """The watch kept while the block runs."""
        if self._thread is not None:
            self._thread.start()
        try:
            yield
        finally:
            # Ended before the read's rollback hands its connection on: a
            # cancel sent after it would stop whatever statement runs on it
            # next.
            self._ended.set()
            if self._thread is not None:
                self._thread.join()

    def _watch(self) -> None:
        while not self._ended.wait(POLL):
            if self.check():
                self._driver.cancel_safe(
                    timeout=max(self._deadline - time.monotonic(), POLL)
                )


def _client_gone() -> Gone | None:
    """Whether the request's client has closed its connection, as Waitress
    tells while the request runs; none outside a request, or where the
    server does not tell, Werkzeug's among them."""
    if not has_request_context():
        return None
    gone: Gone | None = request.environ.get("waitress.client_disconnected")
    return gone


def _went(ended: int, within: str) -> str:
    """Where the slots that ended while a read waited went."""
    if ended == 0:
        return f"none ended within {within}"
    if ended == 1:
        return (
            f"the one that ended within {within} went to a read that had waited longer"
        )
    return (
        f"the {ended} that ended within {within} went to reads that had waited longer"
    )


def _seconds(seconds: float) -> str:
    whole = int(seconds)
    return f"{whole} s" if whole == seconds else f"{seconds:g} s"
