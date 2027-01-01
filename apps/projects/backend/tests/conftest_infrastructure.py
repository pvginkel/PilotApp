"""Infrastructure test fixtures for the test suite.

This module contains all infrastructure fixtures (app factory, database,
client, session, sign-in) that the template owns. App-specific fixtures
(domain objects, domain builders) live in conftest.py.

The suite runs on PostgreSQL. At session start it builds one template database
for the run with the Alembic revisions, in production's locale, and every
database a test runs on is a clone of it. Tests come in three tiers:

- **Rollback, the default.** The session-scoped ``app`` runs on the run's main
  database. Each test's ``session`` lives in a transaction that is rolled back
  at teardown, and ``container`` and ``client`` hand that session to services
  and requests, so nothing a test writes outlives it. ``commit()`` and
  ``rollback()`` are real (the session runs on savepoints), so after-commit
  callbacks run as in production; only ``close()`` is a no-op.
- **A database to itself.** ``committed_app`` is an app on the worker's
  database (worker_database.py), which one test has at a time and which is
  emptied after it, for tests whose commits must be seen by another
  connection: other threads, row locks, code that opens its own sessions.
- **A clone of its own.** ``cloned_app`` is an app on a database no test has
  written to, for the few tests that read a statement's plan.

The server is ``TEST_DATABASE_ADMIN_URL``, by default the environment's
``postgres`` sidecar. The suite uses its maintenance database and the
databases it creates, nothing else.
"""

import itertools
import os
import time
import uuid
from collections.abc import Callable, Generator
from contextlib import contextmanager
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest
from dependency_injector import wiring
from dotenv import load_dotenv
from flask import Flask
from prometheus_client import REGISTRY
from psycopg.errors import ObjectInUse
from sqlalchemy import create_engine, make_url, text
from sqlalchemy.engine import URL
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import NullPool

from app import create_app
from app.app_config import AppSettings
from app.config import TEST_DB_POOL_MAX_OVERFLOW, TEST_DB_POOL_SIZE, Settings
from app.database import scoped_session, upgrade_database
from app.exceptions import AuthenticationException, SignInUnavailableException
from app.extensions import db
from app.services.auth_service import AuthService
from app.services.container import ServiceContainer
from app.services.health_service import HealthService
from app.startup import create_container, post_migration_hook
from app.utils.lifecycle_coordinator import LifecycleCoordinator
from app.utils.line_guard import ONE_FOR_ALL
from tests.support.core import (
    RunningCore,
    a_port_where_nobody_answers,
    as_the_app_of,
    migrate_core,
    start_core,
)
from tests.support.people import in_the_copy, put_pilot
from tests.support.sign_in import Gate, the_tests
from tests.worker_database import WorkerDatabase

# .env holds the base configuration and .env.test overrides it for tests: the
# same two layers scripts/testing-server.sh gives the Playwright backends.
_PROJECT_ROOT = Path(__file__).parent.parent
_ENV_FILE = _PROJECT_ROOT / ".env"
_TEST_ENV_FILE = _PROJECT_ROOT / ".env.test"
if _ENV_FILE.exists():
    load_dotenv(_ENV_FILE)
if _TEST_ENV_FILE.exists():
    load_dotenv(_TEST_ENV_FILE, override=True)

# The server the suite creates its databases on: the environment's postgres
# sidecar locally, the validation Job's postgres container in CI. Keep in step
# with scripts/wait-for-services.py.
_DEFAULT_ADMIN_URL = "postgresql+psycopg://postgres:postgres@localhost:5432/postgres"

# Every database the suite creates is named <prefix><run id>_<name>.
_DATABASE_PREFIX = "pilot_test_"

# How long an app waits for a Core that answers.
_CORE_SECONDS = 30

# How long the connections to a database that is taken from a test have to end.
_SHUT_OUT_SECONDS = 5

# Production's locale: the clusters are initialised with ICU 'und' and C. The
# server's default (libc en_US.utf8 on the sidecar) sorts text differently.
_DATABASE_LOCALE = (
    "ENCODING 'UTF8' LOCALE_PROVIDER icu ICU_LOCALE 'und' LC_COLLATE 'C' LC_CTYPE 'C'"
)


def _admin_url() -> URL:
    return make_url(os.environ.get("TEST_DATABASE_ADMIN_URL", _DEFAULT_ADMIN_URL))


def _database_url(name: str) -> str:
    """The URL of a database on the suite's server.

    Rendered with its password: ``str(url)`` masks it, and an app built from
    the masked URL cannot log in.
    """
    return _admin_url().set(database=name).render_as_string(hide_password=False)


def pytest_configure(config: pytest.Config) -> None:
    """Verify required infrastructure is available before running any tests.

    Checks PostgreSQL connectivity at session start and aborts with a
    clear message if a service is unreachable. This prevents confusing
    scattered errors throughout the suite.

    PostgreSQL is the server at ``TEST_DATABASE_ADMIN_URL``.
    """
    admin_url = _admin_url()
    engine = create_engine(
        admin_url, poolclass=NullPool, connect_args={"connect_timeout": 3}
    )
    try:
        with engine.connect():
            pass
    except DBAPIError as exc:
        pytest.exit(
            "PostgreSQL is not reachable at "
            f"{admin_url.render_as_string(hide_password=True)}: {exc.orig}. "
            "Set TEST_DATABASE_ADMIN_URL to a server the suite may create "
            "databases on.",
            returncode=1,
        )
    finally:
        engine.dispose()


def _clear_prometheus_registry() -> None:
    """Unregister every collector from the Prometheus registry."""
    for collector in list(REGISTRY._collector_to_names.keys()):
        try:
            REGISTRY.unregister(collector)
        except (KeyError, ValueError):
            # Collector may have already been unregistered or not exist
            pass


@pytest.fixture
def clear_prometheus_registry() -> Generator[None]:
    """Clear the Prometheus registry before and after a test.

    Not autouse: the session app's metrics are registered once, and clearing
    after every test would unregister them for the rest of the run. Every app
    the fixtures build clears the registry before it is created. Request this
    in a test that constructs a service that registers its metrics in its
    constructor, which would otherwise collide with the app's.
    """
    _clear_prometheus_registry()
    yield
    _clear_prometheus_registry()


def _build_test_settings() -> Settings:
    """Construct base Settings object for tests."""
    return Settings(
        # The fixture that builds an app sets its database; this one does not
        # exist.
        database_url=_database_url("test_database_unset"),
        db_pool_size=TEST_DB_POOL_SIZE,
        db_pool_max_overflow=TEST_DB_POOL_MAX_OVERFLOW,
        db_pool_timeout=10,
        db_pool_echo=False,
        # The whole dict, as Settings.load() builds it: Settings() leaves it
        # empty, and an engine without options takes SQLAlchemy's own pool
        # (5 + 10), not db_pool_*.
        sqlalchemy_engine_options={
            "pool_size": TEST_DB_POOL_SIZE,
            "max_overflow": TEST_DB_POOL_MAX_OVERFLOW,
            "pool_timeout": 10,
            "pool_pre_ping": True,
            "echo_pool": False,
        },
        diagnostics_enabled=False,
        diagnostics_slow_query_threshold_ms=100,
        diagnostics_slow_request_threshold_ms=500,
        diagnostics_log_all_queries=False,
        secret_key="test-secret-key",
        debug=True,
        flask_env="testing",
        cors_origins=["http://localhost:3500"],
        # Tasks
        task_max_workers=4,
        task_timeout_seconds=300,
        task_cleanup_interval_seconds=600,
        # Metrics
        metrics_update_interval=60,
        # Shutdown
        graceful_shutdown_timeout=600,
        drain_auth_key="",
        # SSE
        sse_heartbeat_interval=1,
        frontend_version_url="http://localhost:3500/ui/projects/version.json",
        # Sign-in is off for most tests: `oidc_app` has it on.
        baseurl="http://localhost:3500",
    )


def _build_test_app_settings() -> AppSettings:
    """Construct base AppSettings object for tests."""
    return AppSettings()


# Session-scoped: the session app is built from them. An override in the app's
# conftest.py must be session-scoped as well (pytest says so if it is not).
@pytest.fixture(scope="session")
def test_settings() -> Settings:
    """Create test settings."""
    return _build_test_settings()


@pytest.fixture(scope="session")
def test_app_settings() -> AppSettings:
    """Create test app settings."""
    return _build_test_app_settings()


# ---------------------------------------------------------------------------
# Database fixtures
# ---------------------------------------------------------------------------


def _create_test_app(settings: Settings, app_settings: AppSettings) -> Flask:
    """Build an app for the suite, without background services.

    Clears the Prometheus registry first, so that services which register
    their metrics when they are constructed don't collide with the previous
    app's.
    """
    _clear_prometheus_registry()
    return create_app(
        settings, app_settings=app_settings, skip_background_services=True
    )


def _dispose_app(app: Flask) -> None:
    """Shut an app down and close its database connections."""
    # Shut down all background services via the lifecycle coordinator.
    # This fires PREPARE_SHUTDOWN then SHUTDOWN, which MetricsService,
    # TempFileManager, TaskService (and any other registered service)
    # handle in their _on_lifecycle_event callbacks.
    try:
        app.container.lifecycle_coordinator().shutdown()
    except Exception:
        pass

    with app.app_context():
        db.session.remove()
        db.engine.dispose()


class _ApiWiring:
    """app.api, wired once in the process and bound to one container at a time.

    Wiring is per module, not per app: the container app.api was wired to last
    serves the requests of every app in the process. A wiring inspects every
    member of app.api's modules, which takes some 200 ms. The process's first
    app gets its wiring from ``create_app()``, as in production; every later
    one binds the functions that wiring registered to its own container, in
    under 1 ms.

    The registry of the wired functions and the binding, the step of
    dependency-injector's ``wire()`` that hands a function its providers, are
    not its public API. A version that moves them fails here.
    """

    def __init__(self) -> None:
        self._bound: ServiceContainer | None = None

    def bind(self, container: ServiceContainer) -> None:
        """Have app.api's requests served by the container."""
        if container is self._bound:
            return
        providers_map = wiring.ProvidersMap(container)
        for function, patched in wiring._patched_registry._callables.items():
            if patched.injections:
                wiring._bind_injections(function, providers_map)
        self._bound = container

    def create_container(self) -> ServiceContainer:
        """The app's own hook, for ``create_app()``: once the process is
        wired, the container it returns binds where it would wire."""
        container = create_container()
        if any(
            patched.injections
            for patched in wiring._patched_registry._callables.values()
        ):
            container.wire = lambda **_: self.bind(container)
        return container


_API_WIRING = _ApiWiring()


@pytest.fixture(scope="session", autouse=True)
def api_wired_once() -> Generator[None]:
    """Every app of the run, however a test builds it, takes its container
    from ``_API_WIRING``."""
    with patch("app.startup.create_container", _API_WIRING.create_container):
        yield


class RunDatabases:
    """The run's databases: a template built by the revisions, and its clones.

    The run holds one connection to the server's maintenance database for as
    long as it lasts, with its prefix as the connection's application_name.
    That is how a run tells another live run's databases, which it must leave
    alone, from the ones a run that died left behind.
    """

    def __init__(self) -> None:
        self.prefix = f"{_DATABASE_PREFIX}{uuid.uuid4().hex[:8]}"
        self.template = f"{self.prefix}_tpl"
        # Whom a deploy leaves in a new database, by their handles.
        self.of_a_deploy: set[str] | None = None
        self._numbers = itertools.count(1)
        self._engine = create_engine(
            _admin_url(),
            isolation_level="AUTOCOMMIT",
            poolclass=NullPool,
            connect_args={
                "application_name": self.prefix,
                # No statement waits for a disk: the run's databases end with it.
                "options": "-c synchronous_commit=off",
            },
        )
        self._connection = self._engine.connect()

    def sweep(self) -> None:
        """Drop the databases that runs which are no longer alive left behind.

        A database that still has connections is skipped. The drop is without
        FORCE, so one that gains a connection meanwhile refuses with
        ObjectInUse, and is skipped too (after the server's 5 s wait).
        """
        live_runs = set(
            self._connection.execute(
                text(
                    "SELECT application_name FROM pg_stat_activity "
                    "WHERE starts_with(application_name, :prefix)"
                ),
                {"prefix": _DATABASE_PREFIX},
            ).scalars()
        )
        in_use = set(
            self._connection.execute(
                text(
                    "SELECT datname FROM pg_stat_activity "
                    "WHERE starts_with(datname, :prefix)"
                ),
                {"prefix": _DATABASE_PREFIX},
            ).scalars()
        )
        for name in self._database_names(_DATABASE_PREFIX):
            if name[: len(self.prefix)] in live_runs or name in in_use:
                continue
            try:
                self._connection.execute(text(f'DROP DATABASE IF EXISTS "{name}"'))
            except DBAPIError as exc:
                if not isinstance(exc.orig, ObjectInUse):
                    raise

    def build_template(self, settings: Settings, app_settings: AppSettings) -> None:
        """Create the template and build it as ``cli upgrade-db`` does.

        That is the revisions, then the app's ``post_migration_hook``. A
        revision that fails stops the run here. Pilot's own row comes on top,
        which a deploy leaves to Core.
        """
        self._connection.execute(
            text(
                f'CREATE DATABASE "{self.template}" TEMPLATE template0 {_DATABASE_LOCALE}'
            )
        )
        template_app = _create_test_app(
            settings.model_copy(update={"database_url": _database_url(self.template)}),
            app_settings,
        )
        try:
            with template_app.app_context():
                upgrade_database()
                post_migration_hook(template_app)
                with scoped_session(template_app.container) as session:
                    self.of_a_deploy = set(in_the_copy(session))
                    put_pilot(session)
        finally:
            # A database cannot be cloned while it has connections.
            _dispose_app(template_app)

    def clone(self, name: str | None = None) -> str:
        """Create a database from the template, and return its URL."""
        return self._create_from(self.template, name)

    def copy(self, url: str) -> str:
        """Create a database from one of the run's that nobody is connected to,
        and return its URL."""
        source = make_url(url).database
        assert source is not None
        return self._create_from(source, None)

    def _create_from(self, source: str, name: str | None) -> str:
        database = f"{self.prefix}_{name or next(self._numbers)}"
        self._connection.execute(
            text(f'CREATE DATABASE "{database}" TEMPLATE "{source}"')
        )
        return _database_url(database)

    def empty(self, name: str) -> str:
        """Create a database with nothing in it, and return its URL."""
        database = f"{self.prefix}_{name}"
        self._connection.execute(
            text(f'CREATE DATABASE "{database}" TEMPLATE template0 {_DATABASE_LOCALE}')
        )
        return _database_url(database)

    def shut_out(self, url: str) -> str:
        """End every connection to one of the run's databases, for good, and
        return the database's new URL.

        A thread that a test left running connects again once its connection
        has ended. So the database first takes no new connection, and then
        gets a name the thread does not know. PostgreSQL refuses the new name
        while anything is still connected, and that error is the caller's.
        """
        database = make_url(url).database
        renamed = f"{self.prefix}_{next(self._numbers)}"
        self._connection.execute(
            text(f'ALTER DATABASE "{database}" ALLOW_CONNECTIONS false')
        )
        # A connection being made as the database closed can still get in. It
        # holds a lock on the database until pg_stat_activity names it, so the
        # locks are read first. One that comes later is refused.
        connected = (
            self._connection.execute(
                text(
                    "SELECT pid, pg_terminate_backend(pid) FROM ("
                    "SELECT l.pid FROM pg_locks l "
                    "JOIN pg_database d ON d.oid = l.objid "
                    "WHERE l.locktype = 'object' "
                    "AND l.classid = 'pg_database'::regclass "
                    "AND d.datname = :database "
                    "UNION ALL "
                    "SELECT pid FROM pg_stat_activity WHERE datname = :database)"
                ),
                {"database": database},
            )
            .scalars()
            .all()
        )
        # The new name would wait for them as well, but look only every 100 ms.
        deadline = time.perf_counter() + _SHUT_OUT_SECONDS
        while (
            self._connection.execute(
                text("SELECT 1 FROM pg_stat_activity WHERE pid = ANY(:pids) LIMIT 1"),
                {"pids": list(connected)},
            ).all()
            and time.perf_counter() < deadline
        ):
            time.sleep(0.001)
        self._connection.execute(
            text(f'ALTER DATABASE "{database}" RENAME TO "{renamed}"')
        )
        self._connection.execute(
            text(f'ALTER DATABASE "{renamed}" ALLOW_CONNECTIONS true')
        )
        return _database_url(renamed)

    def drop(self, url: str) -> None:
        """Drop one of the run's databases, connections and all."""
        database = make_url(url).database
        self._connection.execute(
            text(f'DROP DATABASE IF EXISTS "{database}" WITH (FORCE)')
        )

    def close(self) -> None:
        """Drop every database of the run, and end its connection."""
        try:
            for name in self._database_names(self.prefix):
                self._connection.execute(
                    text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
                )
        finally:
            self._connection.close()
            self._engine.dispose()

    def _database_names(self, prefix: str) -> list[str]:
        return list(
            self._connection.execute(
                text(
                    "SELECT datname FROM pg_database WHERE starts_with(datname, :prefix)"
                ),
                {"prefix": prefix},
            ).scalars()
        )


@pytest.fixture(scope="session")
def run_databases(
    test_settings: Settings, test_app_settings: AppSettings
) -> Generator[RunDatabases]:
    """The run's databases: the sweep, then the template, once per run."""
    databases = RunDatabases()
    try:
        databases.sweep()
        databases.build_template(test_settings, test_app_settings)
        yield databases
    finally:
        databases.close()


@pytest.fixture(scope="session")
def app(
    run_databases: RunDatabases, test_settings: Settings, test_app_settings: AppSettings
) -> Generator[Flask]:
    """The session's app, on the run's main database.

    Built once and shared by every test. A test writes through ``session``, or
    through ``container`` or ``client``, which share it, and its writes are
    rolled back. What services keep in memory, such as the task service's
    tasks, lives for the whole run: a test cleans up what it starts.
    """
    settings = test_settings.model_copy(
        update={"database_url": run_databases.clone("main")}
    )
    application = _create_test_app(settings, test_app_settings)

    try:
        yield application
    finally:
        _dispose_app(application)


@pytest.fixture(autouse=True)
def session_app_isolation(app: Flask) -> Generator[None]:
    """Hand every test the session app as the previous test found it.

    - **Wiring.** A test that builds a second app (``oidc_app``,
      ``committed_app``, or ``create_app()`` called directly) has app.api
      bound to that app's container; the next test gets it back.
    - **Provider overrides.** An override a test leaves on the container
      (``app.container.some_service.override(mock)``) is undone at teardown.

    What services keep in memory is not restored: a test cleans up what it
    starts.
    """
    _API_WIRING.bind(app.container)
    overrides = [
        (provider, provider.overridden) for provider in app.container.traverse()
    ]

    yield

    for provider, overridden in overrides:
        if provider.overridden != overridden:
            provider.reset_override()
            for overriding in overridden:
                provider.override(overriding)


class _KeptOpenSession(Session):
    """A test's session: ``close()`` is a no-op, everything else is real.

    Request teardown commits the request's session and closes it. On this
    one, ``commit()`` releases a savepoint and fires the after-commit hooks,
    ``rollback()`` returns to the last savepoint, and the rows stay inside the
    test's transaction. Ignoring ``close()`` keeps objects attached across
    requests, so a test can read what a request wrote.
    """

    def close(self) -> None:
        pass


class _TestSessionMaker(sessionmaker[Session]):
    """A session maker that always returns the test's session."""

    def __init__(self, session: Session) -> None:
        super().__init__()
        self._session = session

    def __call__(self, **kwargs: Any) -> Session:
        return self._session


@pytest.fixture
def session(app: Flask) -> Generator[Session]:
    """The test's database session, rolled back at teardown.

    It runs on one connection, in a transaction that the teardown rolls back
    whatever state the session is in.
    """
    with app.app_context():
        engine = db.engine

    connection = engine.connect().execution_options(**{ONE_FOR_ALL: True})
    transaction = connection.begin()
    test_session = _KeptOpenSession(
        bind=connection,
        join_transaction_mode="create_savepoint",
        autoflush=True,
        expire_on_commit=False,
    )

    try:
        yield test_session
    finally:
        Session.close(test_session)
        transaction.rollback()
        connection.close()


@pytest.fixture
def container(app: Flask, session: Session) -> Generator[ServiceContainer]:
    """The session app's DI container, handing out the test's session."""
    container = app.container
    container.session_maker.override(_TestSessionMaker(session))
    container.db_session.reset()

    try:
        yield container
    finally:
        container.db_session.reset()
        container.session_maker.reset_last_overriding()


@contextmanager
def _app_on(
    url: str, settings: Settings, app_settings: AppSettings
) -> Generator[Flask]:
    """An app on a database of the run's, for the block."""
    application = _create_test_app(
        settings.model_copy(update={"database_url": url}), app_settings
    )
    try:
        yield application
    finally:
        _dispose_app(application)


@pytest.fixture(scope="session")
def worker_database(run_databases: RunDatabases) -> WorkerDatabase:
    """The database this test process keeps for ``committed_app``."""
    return WorkerDatabase(run_databases)


@pytest.fixture
def committed_app(
    worker_database: WorkerDatabase,
    test_settings: Settings,
    test_app_settings: AppSettings,
) -> Generator[Flask]:
    """An app on a database that no other test uses meanwhile.

    Its sessions come from its real session maker, so every commit is real
    and visible to other connections. For row locks, other threads, and code
    that opens its own sessions. The test finds the database as a fresh clone
    of the run's template, and it is emptied afterwards. A test that only
    needs to see its own commit stays on ``session``.
    """
    with (
        worker_database.lend() as url,
        _app_on(url, test_settings, test_app_settings) as application,
    ):
        yield application


@pytest.fixture
def cloned_app(
    run_databases: RunDatabases,
    test_settings: Settings,
    test_app_settings: AppSettings,
) -> Generator[Flask]:
    """``committed_app`` on a database that no test has written to.

    For a test that reads a statement's plan, which the sizes and the
    statistics of the tables sway. The clone and its drop cost a second or
    more beside other workers, so any other test is on ``committed_app``.
    """
    url = run_databases.clone()
    try:
        with _app_on(url, test_settings, test_app_settings) as application:
            yield application
    finally:
        run_databases.drop(url)


@pytest.fixture
def client(app: Flask, container: ServiceContainer):
    """Create test client. Its requests share the test's session."""
    return app.test_client()


@pytest.fixture
def runner(app: Flask):
    """Create test CLI runner."""
    return app.test_cli_runner()


# ---------------------------------------------------------------------------
# Sign-in fixtures
# ---------------------------------------------------------------------------


@pytest.fixture(scope="session")
def new_core_database(run_databases: RunDatabases) -> str:
    """A database of Core's as it is when it is new, to copy: no Core runs on it."""
    url = run_databases.empty("core")
    migrate_core(url)
    return url


@pytest.fixture(scope="session")
def core_database(run_databases: RunDatabases, new_core_database: str) -> str:
    """The database of the Cores that this test process runs."""
    return run_databases.copy(new_core_database)


@pytest.fixture(scope="session")
def core(
    core_database: str, tmp_path_factory: pytest.TempPathFactory
) -> Generator[RunningCore]:
    """The real Core, with sign-in on, once for this test process and only where a
    test needs it. A test that stops one, or has its Keycloak do other than answer,
    runs a Core of its own."""
    running = start_core(core_database, tmp_path_factory.mktemp("core"))
    try:
        yield running
    finally:
        running.stop()


def wait_for_the_sign_in_check(auth_service: AuthService) -> None:
    """Wait until it has read from Core what it checks a sign-in with."""
    deadline = time.perf_counter() + _CORE_SECONDS
    while True:
        try:
            auth_service.caller_of(None)
        except AuthenticationException:
            return
        except SignInUnavailableException:
            assert time.perf_counter() < deadline
            time.sleep(0.005)


@pytest.fixture
def gate(core: RunningCore, test_settings: Settings) -> Generator[Gate]:
    """The check of a sign-in that ``sign_in()`` (tests/support/sign_in.py) has an app
    with sign-in off make, by the process's Core."""
    coordinator = LifecycleCoordinator(graceful_shutdown_timeout=0)
    check = AuthService(
        core.url, True, HealthService(coordinator, test_settings), coordinator
    )
    check.startup()
    wait_for_the_sign_in_check(check)
    yield Gate(core, check)
    coordinator.shutdown()


@pytest.fixture(autouse=True)
def gate_of_the_test(request: pytest.FixtureRequest) -> None:
    """Has ``sign_in()`` reach the test's ``gate``, and so Core, which no other test
    waits for."""
    the_tests.gate = lambda: request.getfixturevalue("gate")


@pytest.fixture
def gated_app_of(
    app: Flask,
    session: Session,
    test_settings: Settings,
    test_app_settings: AppSettings,
) -> Generator[Callable[[str], Flask]]:
    """Creates an app with sign-in on, by the Core at an address, which may not be
    there. It is on the session app's database, and its requests get the test's
    ``session``, so what they write is rolled back with the rest. As an app that serves
    does, it starts to read from Core what it checks a sign-in with."""
    made: list[Flask] = []

    def create(core_url: str) -> Flask:
        settings = test_settings.model_copy(
            update={"database_url": app.config["SQLALCHEMY_DATABASE_URI"]}
        )
        gated = _create_test_app(
            settings, test_app_settings.model_copy(update=as_the_app_of(core_url))
        )
        made.append(gated)
        gated.container.session_maker.override(_TestSessionMaker(session))
        gated.container.auth_service().startup()
        return gated

    yield create
    for gated in made:
        _dispose_app(gated)


@pytest.fixture
def oidc_app(core: RunningCore, gated_app_of: Callable[[str], Flask]) -> Flask:
    """Create Flask app with sign-in on, by the real Core."""
    gated = gated_app_of(core.url)
    wait_for_the_sign_in_check(gated.container.auth_service())
    return gated


@pytest.fixture
def coreless_app(gated_app_of: Callable[[str], Flask]) -> Generator[Flask]:
    """An app with sign-in on whose Core is not there."""
    with a_port_where_nobody_answers() as port:
        yield gated_app_of(f"http://127.0.0.1:{port}")


@pytest.fixture
def coreless_client(coreless_app: Flask) -> Any:
    """Create test client for the app whose Core is not there."""
    return coreless_app.test_client()


@pytest.fixture
def oidc_client(oidc_app: Flask) -> Any:
    """Create test client for the app with sign-in on."""
    return oidc_app.test_client()
