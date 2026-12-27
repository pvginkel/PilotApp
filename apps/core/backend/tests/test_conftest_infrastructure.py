"""The suite's infrastructure, conftest_infrastructure.py and
worker_database.py: app.api is wired once in the process, whichever app it
serves, and the worker's database reaches every test as a fresh clone is.

Template-owned. What one test leaves to the next is shown by two tests of a
pytester run inside this one, which runs them on this run's app and databases.
"""

import logging
import threading
import time
from collections.abc import Callable, Generator
from types import ModuleType
from typing import Any
from unittest.mock import Mock

import pytest
from dependency_injector import containers
from flask import Flask
from psycopg.errors import ObjectInUse
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.pool import NullPool

from app import create_app
from app.app_config import AppSettings
from app.config import Settings
from app.services.container import ServiceContainer
from app.services.health_service import CheckResult, CheckStatus
from tests.conftest_infrastructure import (
    RunDatabases,
    _clear_prometheus_registry,
    _dispose_app,
)
from tests.worker_database import WorkerDatabase, _connect

pytest_plugins = ["pytester"]

_CONFTEST = """
from tests.conftest_infrastructure import (  # noqa: F401
    committed_app,
    session_app_isolation,
)
from tests.test_conftest_infrastructure import second_app  # noqa: F401
"""

_APPS = """
from tests.test_conftest_infrastructure import checks


def test_a_builds_an_app_of_its_own(app, second_app) -> None:
    # app.api serves every app of the process from one container.
    assert "second" in checks(app)


def test_b_finds_the_session_app(app) -> None:
    served_by = checks(app)

    assert "database" in served_by
    assert "second" not in served_by
"""

_STRAGGLERS = """
from app.extensions import db


def test_a_leaves_threads_writing(committed_app, stragglers) -> None:
    with committed_app.app_context():
        stragglers.start(db.engine)


def test_b_finds_its_database_free_of_them(committed_app, stragglers) -> None:
    stragglers.try_again()

    with committed_app.app_context():
        assert stragglers.rows(db.engine) == 0
"""

# The rows the stragglers write, on the one table every app has.
_STRAGGLER = "straggler-"

_WAIT_SECONDS = 10


def checks(app: Flask) -> set[str]:
    """The readiness checks an app's request reports: those registered in the
    container that serves it."""
    return set(app.test_client().get("/health/readyz").get_json()["checks"])


@pytest.fixture
def second_app(
    app: Flask, test_settings: Settings, test_app_settings: AppSettings
) -> Generator[Flask]:
    """An app a test builds itself, whose container has a check of its own."""
    _clear_prometheus_registry()
    application = create_app(
        test_settings.model_copy(
            update={"database_url": app.config["SQLALCHEMY_DATABASE_URI"]}
        ),
        app_settings=test_app_settings,
        skip_background_services=True,
    )
    application.container.health_service().register_check(
        "second", lambda: CheckResult(CheckStatus.OK), critical=False
    )
    try:
        yield application
    finally:
        _dispose_app(application)


class Stragglers:
    """Two threads that write to a database in a loop, connecting again
    whenever their connection has ended: one on the engine of the app that
    started them, one with a new connection for each row. No more, as the
    run's workers share the server's connections."""

    def __init__(self) -> None:
        self._stopped = threading.Event()
        # By thread.
        self._written = [0, 0]
        self._failed = [0, 0]
        self._threads: list[threading.Thread] = []

    def start(self, engine: Engine) -> None:
        """Start them, until each has written."""
        anew = create_engine(engine.url, poolclass=NullPool)
        for number, its_engine in enumerate((engine, anew)):
            thread = threading.Thread(
                target=self._write, args=(number, its_engine), daemon=True
            )
            self._threads.append(thread)
            thread.start()
        self._wait(self._written, [0, 0])

    def try_again(self) -> None:
        """Wait until each has twice more failed to write."""
        self._wait(self._failed, [count + 1 for count in self._failed])

    @staticmethod
    def rows(engine: Engine) -> int:
        with engine.connect() as connection:
            count: int = connection.scalar(
                text(
                    "SELECT count(*) FROM alembic_version"
                    " WHERE starts_with(version_num, :straggler)"
                ),
                {"straggler": _STRAGGLER},
            )
            return count

    def stop(self) -> None:
        self._stopped.set()
        for thread in self._threads:
            thread.join(_WAIT_SECONDS)

    def _write(self, number: int, engine: Engine) -> None:
        while not self._stopped.wait(0.002):
            try:
                with engine.begin() as connection:
                    connection.execute(
                        text("INSERT INTO alembic_version VALUES (:version_num)"),
                        {
                            "version_num": f"{_STRAGGLER}{number}-{self._written[number]}"
                        },
                    )
                self._written[number] += 1
            except DBAPIError:
                self._failed[number] += 1

    @staticmethod
    def _wait(counts: list[int], past: list[int]) -> None:
        deadline = time.perf_counter() + _WAIT_SECONDS
        while any(count <= each for count, each in zip(counts, past, strict=True)):
            assert time.perf_counter() < deadline, f"{counts}, waiting for past {past}"
            time.sleep(0.005)


@pytest.fixture
def stragglers() -> Generator[Stragglers]:
    threads = Stragglers()
    try:
        yield threads
    finally:
        threads.stop()


@pytest.fixture
def run_two(
    app: Flask,
    worker_database: WorkerDatabase,
    test_settings: Settings,
    test_app_settings: AppSettings,
    stragglers: Stragglers,
    pytester: pytest.Pytester,
) -> Callable[[str], None]:
    """Runs a module's two tests, one after the other, with this run's session
    fixtures for theirs; both pass."""
    outer_run = ModuleType("outer_run")
    for name, value in {
        "app": app,
        "worker_database": worker_database,
        "test_settings": test_settings,
        "test_app_settings": test_app_settings,
        "stragglers": stragglers,
    }.items():
        fixture = pytest.fixture(scope="session", name=name)
        setattr(outer_run, name, fixture(lambda value=value: value))
    pytester.makeconftest(_CONFTEST)

    def run(tests: str) -> None:
        pytester.makepyfile(test_two=tests)
        # An app built in there logs to that run's stderr, closed once it ends.
        root_logger = logging.getLogger()
        handlers = list(root_logger.handlers)
        try:
            result = pytester.inline_run("-p", "no:cacheprovider", plugins=[outer_run])
        finally:
            root_logger.handlers[:] = handlers
        result.assertoutcome(passed=2)

    return run


class TestApiWiring:
    def test_a_second_app_costs_no_second_wiring(
        self, monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest
    ) -> None:
        wire = Mock(wraps=containers.wire)
        monkeypatch.setattr(containers, "wire", wire)

        second = request.getfixturevalue("second_app")

        wire.assert_not_called()
        assert "second" in checks(second)
        # A wiring is seen here: of a module with nothing to wire.
        ServiceContainer().wire(modules=["app.extensions"])
        wire.assert_called_once()

    def test_the_next_test_has_the_session_app_again(
        self, run_two: Callable[[str], None]
    ) -> None:
        run_two(_APPS)


def _content(url: str) -> dict[str, Any]:
    """What a database holds, by name: every table's rows as they lie in it,
    and every sequence's state."""
    with _connect(url) as connection:
        relations = connection.execute(
            "SELECT c.oid::regclass::text, c.relkind = 'S' FROM pg_class c"
            " JOIN pg_namespace n ON n.oid = c.relnamespace"
            " WHERE c.relkind IN ('r', 'p', 'm', 'S')"
            " AND n.nspname <> 'information_schema' AND n.nspname !~ '^pg_'"
        ).fetchall()
        return {
            name: connection.execute(
                f"SELECT last_value, is_called FROM {name}"
                if is_sequence
                else f"SELECT t::text FROM {name} t"
            ).fetchall()
            for name, is_sequence in relations
        }


def _write_everywhere(url: str) -> None:
    """Replace the rows of every table by one of its defaults, move every
    sequence on, and add a table."""
    names = _content(url)
    with _connect(url) as connection:
        # A row of defaults is let in: no column refuses NULL, and no check or
        # foreign key holds.
        connection.execute("SET allow_system_table_mods = on")
        connection.execute("SET session_replication_role = replica")
        connection.execute(
            "UPDATE pg_attribute SET attnotnull = false"
            " WHERE attnum > 0 AND attrelid::regclass::text = ANY(%s)",
            [list(names)],
        )
        connection.execute(
            "UPDATE pg_class SET relchecks = 0 WHERE oid::regclass::text = ANY(%s)",
            [list(names)],
        )
        sequences = {
            name
            for (name,) in connection.execute(
                "SELECT oid::regclass::text FROM pg_class WHERE relkind = 'S'"
            )
        }
        for name in names.keys() - sequences:
            connection.execute(f"DELETE FROM {name}")
            connection.execute(f"INSERT INTO {name} DEFAULT VALUES")
        for name in sequences:
            connection.execute("SELECT nextval(%s::regclass)", [name])
        connection.execute("CREATE TABLE made_by_a_test (id serial)")


def _oid(url: str) -> int:
    with _connect(url) as connection:
        [oid] = connection.execute(
            "SELECT oid FROM pg_database WHERE datname = current_database()"
        ).fetchone()
        return oid


class TestWorkerDatabase:
    def test_an_emptied_database_holds_what_a_fresh_clone_holds(
        self, run_databases: RunDatabases
    ) -> None:
        """Over every table and sequence the revisions make: one that a later
        revision adds and the emptying misses is named here."""
        worker_database = WorkerDatabase(run_databases)

        with worker_database.lend() as url:
            fresh = _content(url)
            _write_everywhere(url)
            written = _content(url)
        with worker_database.lend() as url:
            emptied = _content(url)

        assert [name for name in fresh if written[name] == fresh[name]] == []
        assert sorted(emptied) == sorted(fresh)
        assert [name for name in fresh if emptied[name] != fresh[name]] == []

    def test_every_test_has_the_one_database_under_a_name_of_its_own(
        self, worker_database: WorkerDatabase
    ) -> None:
        with worker_database.lend() as first:
            oid = _oid(first)
        with worker_database.lend() as second:
            assert _oid(second) == oid

        assert first != second

    def test_a_thread_left_writing_reaches_no_later_tests_database(
        self, run_two: Callable[[str], None]
    ) -> None:
        run_two(_STRAGGLERS)

    def test_a_database_that_cannot_be_taken_back_is_not_handed_on(
        self,
        run_databases: RunDatabases,
        worker_database: WorkerDatabase,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        with monkeypatch.context() as patched:
            # PostgreSQL's refusal, as it is of a connection that does not end.
            patched.setattr(
                run_databases, "shut_out", Mock(side_effect=ObjectInUse("in use"))
            )
            with pytest.raises(ObjectInUse), worker_database.lend() as url:
                refused = _oid(url)

        with worker_database.lend() as url:
            assert _oid(url) != refused
