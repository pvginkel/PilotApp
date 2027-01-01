"""Apps that run one after the other on one database, as a server's processes do, and
the end of one between two of its transactions, as a kill leaves it. The fixture is
`app_runs`.

Each app is a whole one, with all that a server runs in the background. A test says
behind or before which commit it is to end:

    run = app_runs.start(controller_url=fake.url, controller_token=...)
    with run.ended(behind="lease_registrations"):
        ...  # what has the app write there, on this thread or on another
    app_runs.start(first="timers")

From that commit on nothing of the app gets anywhere: what it has open in the database
is rolled back and its locks are free, whatever it is about to ask of the database or of
KubeCoder raises `AppEnded` on the thread that asks, no `after_commit()` callback of that
commit runs, and its threads end. What KubeCoder was asked before that it does.

**An environment of the fleet is inserted before the app starts,** by
`app_runs.on_its_own()`. An app on the fleet makes Agents' row of each by itself, and a test
that inserts one beside it meets the same key, by whichever is first. Beside a running app,
a test has the app make the rows (`EnvironmentCopies.touch`).
"""

import re
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any, Literal, NoReturn

import psycopg
from flask import Flask
from sqlalchemy import Engine, create_engine, event, make_url
from sqlalchemy.orm import Session

from app.app_config import AppSettings
from app.config import Settings
from app.services.container import ServiceContainer, start_background_services
from app.services.supervisor import Supervisor
from tests.support.supervisor import WAIT_SECONDS

_WRITES = re.compile(
    r'\b(?:INSERT\s+INTO|UPDATE|DELETE\s+FROM)\s+(?:ONLY\s+)?([\w."]+)', re.IGNORECASE
)


class AppEnded(SystemExit):
    """Raised in an app that has ended, in place of what it was about to ask. No
    `except Exception` of the app's takes it for a failure."""


class AppRun:
    """One app, running until it is ended or stopped."""

    def __init__(self, app: Flask, engine: Engine, url: str) -> None:
        self.app = app
        self.container: ServiceContainer = app.container
        self._engine = engine
        self._url = url
        self._over = threading.Event()
        self._ends_behind: str | None = None
        self._ends_before: str | None = None
        self._lock = threading.Lock()
        self._backends: set[int] = set()
        # The tables that each connection has written since its last commit.
        self._written: dict[int, set[str]] = {}
        self.is_running = True

        self._commit = engine.dialect.do_commit
        setattr(engine.dialect, "do_commit", self._do_commit)  # noqa: B010
        event.listen(engine, "do_connect", self._before_connecting)
        event.listen(engine, "connect", self._connected)
        event.listen(engine, "before_cursor_execute", self._before_a_statement)
        event.listen(engine, "handle_error", self._at_an_error)

    @contextmanager
    def ended(
        self, *, behind: str | None = None, before: str | None = None
    ) -> Iterator[None]:
        """The app ends at the first commit from here on of a transaction that has
        written a table, one of Agents' by its whole name: right behind it, or before
        it, so that nothing of the transaction is there. Once the block is left the
        app is over, and another one can start."""
        self._ends_behind, self._ends_before = behind, before
        try:
            yield
        except AppEnded:
            pass
        assert self._over.wait(WAIT_SECONDS), (
            f"the app committed nothing to {behind or before} in {WAIT_SECONDS} s"
        )
        self.end()

    @contextmanager
    def ended_at(
        self, owner: Any, call: str, *, behind: bool = False
    ) -> Iterator[None]:
        """The app ends at the first `call`, a method's name, that is made of `owner` from
        here on: as it is made, or right `behind` what it did, whose answer nobody gets."""
        made = getattr(owner, call)

        def ends(*args: Any, **kwargs: Any) -> Any:
            if behind:
                made(*args, **kwargs)
            self._end_here()
            self._give_up()

        setattr(owner, call, ends)
        try:
            yield
        except AppEnded:
            pass
        assert self._over.wait(WAIT_SECONDS), (
            f"the app made no {call} in {WAIT_SECONDS} s"
        )
        self.end()

    def end(self) -> None:
        """End the app at once, wherever it is."""
        self._end_here()
        self._wind_up()

    def stop(self) -> None:
        """Stop the app as a deploy does."""
        self._wind_up()

    @contextmanager
    def on_its_own(self) -> Iterator[Session]:
        """A session on the database of the app, once that is over."""
        with _session_on(self._url) as db:
            yield db

    def _wind_up(self) -> None:
        self.is_running = False
        self.container.lifecycle_coordinator().shutdown()
        supervisor = self.container.supervisor()
        left = [
            thread.name
            for thread in (*supervisor._threads, *supervisor._loop_threads)
            if thread.is_alive()
        ]
        self._engine.dispose()
        assert not left, f"still running of the app: {left}"

    def _end_here(self) -> None:
        with self._lock:
            self._over.set()
            backends = list(self._backends)
        url = make_url(self._url).set(drivername="postgresql")
        with psycopg.connect(url.render_as_string(hide_password=False)) as another:
            another.execute(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity"
                " WHERE pid = ANY(%s) AND datname = current_database()",
                [backends],
            )

    def give_up_if_over(self) -> None:
        if self._over.is_set():
            self._give_up()

    def _give_up(self) -> NoReturn:
        raise AppEnded("The app has ended")

    def _before_connecting(self, *_: Any) -> None:
        self.give_up_if_over()

    def _connected(self, dbapi_connection: Any, _record: Any) -> None:
        with self._lock:
            self._backends.add(dbapi_connection.info.backend_pid)

    def _before_a_statement(
        self,
        connection: Any,
        _cursor: Any,
        statement: str,
        _parameters: Any,
        _context: Any,
        _executemany: bool,
    ) -> None:
        self.give_up_if_over()
        if written := _WRITES.findall(statement):
            pid = connection.connection.dbapi_connection.info.backend_pid
            self._written.setdefault(pid, set()).update(written)

    def _at_an_error(self, _context: Any) -> None:
        # What the end of its connections does to a statement that is under way.
        self.give_up_if_over()

    def _do_commit(self, connection: Any) -> None:
        self.give_up_if_over()
        pid = connection.dbapi_connection.info.backend_pid
        written = self._written.pop(pid, set())
        if self._ends_before in written:
            self._end_here()
            self._give_up()
        self._commit(connection)
        if self._ends_behind in written:
            self._end_here()
            self._give_up()


class AppRuns:
    """Starts apps on one database. The one started last serves the requests, whichever
    app's `test_client()` they are made with."""

    def __init__(
        self,
        create: Callable[[Settings, AppSettings], Flask],
        url: str,
        settings: Settings,
        app_settings: AppSettings,
    ) -> None:
        self._create = create
        self._url = url
        self._settings = settings.model_copy(
            update={
                "database_url": url,
                "graceful_shutdown_timeout": int(WAIT_SECONDS),
            }
        )
        self._app_settings = app_settings
        self._runs: list[AppRun] = []

    @contextmanager
    def on_its_own(self) -> Iterator[Session]:
        """A session on the database while none of the apps runs, for what is to be there
        before the next one starts."""
        assert not any(run.is_running for run in self._runs), "an app is running"
        with _session_on(self._url) as db:
            yield db

    def start(
        self,
        *,
        first: Literal["timers", "loops"] | None = None,
        plug_in: Callable[[ServiceContainer], None] = lambda container: None,
        **app_settings: Any,
    ) -> AppRun:
        """An app, started.

        Args:
            first: What comes before the other: the first round of the timers, or the
                reconciles, which start the loops. None is as it falls out, as on a
                server
            plug_in: What the test puts into the app's container before any of its
                services is there
            app_settings: The app's settings beside the suite's
        """
        app = self._create(
            self._settings, self._app_settings.model_copy(update=app_settings)
        )
        container: ServiceContainer = app.container
        run = AppRun(app, container.engine(), self._url)
        self._runs.append(run)
        plug_in(container)
        start_background_services(container)
        if container.app_config().controller_url is not None:
            _hold_calls(container, run)
        if first is not None:
            _in_turn(container.supervisor(), first)
        container.lifecycle_coordinator().fire_startup()
        return run

    def end(self) -> None:
        """Stop what still runs."""
        for run in self._runs:
            if run.is_running:
                run.stop()


@contextmanager
def _session_on(url: str) -> Iterator[Session]:
    engine = create_engine(url)
    try:
        with Session(engine) as db:
            yield db
            db.commit()
    finally:
        engine.dispose()


@contextmanager
def ends_of_threads_let_be() -> Iterator[None]:
    """A thread that ends with its app is no failure of the test's."""
    before = threading.excepthook

    def hook(args: threading.ExceptHookArgs) -> None:
        if not issubclass(args.exc_type, AppEnded):
            before(args)

    threading.excepthook = hook
    try:
        yield
    finally:
        threading.excepthook = before


def _hold_calls(container: ServiceContainer, run: AppRun) -> None:
    """No call of an app that has ended reaches KubeCoder."""
    transport = container.controller_transport()
    made = transport.call

    def call(*args: Any, **kwargs: Any) -> Any:
        run.give_up_if_over()
        return made(*args, **kwargs)

    setattr(transport, "call", call)  # noqa: B010


def _in_turn(supervisor: Supervisor, first: Literal["timers", "loops"]) -> None:
    """The first round of the timers before the reconciles, or behind them: the
    supervisor begins both at once, on a thread each."""
    done = threading.Event()
    parts = {"timers": "_schedule", "loops": "_reconcile_jobs"}
    [second] = parts.keys() - {first}
    run_first = getattr(supervisor, parts[first])
    run_second = getattr(supervisor, parts[second])

    def waits() -> None:
        while not done.wait(0.01):
            if supervisor._stop.is_set():
                return
        run_second()

    def is_waited_for() -> None:
        run_first()
        done.set()

    if first == "timers":
        # The timers go on, round after round, so the last of them says that one is over.
        supervisor.register_timer(
            "first-round", lambda db: done.set(), needs_controller=False
        )
    else:
        setattr(supervisor, parts[first], is_waited_for)
    setattr(supervisor, parts[second], waits)
