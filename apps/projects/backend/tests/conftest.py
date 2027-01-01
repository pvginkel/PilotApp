"""Pytest configuration and fixtures.

Infrastructure fixtures (app, client, session, sign-in, SSE) are defined in
conftest_infrastructure.py. This file re-exports them and adds app-specific
domain fixtures.

A fixture defined here after the import replaces the template's fixture of
the same name. To change the settings the test apps are built from, replace
``test_settings`` or ``test_app_settings``. With a database they are
session-scoped, because the app is, and a replacement keeps that scope.

A process the suite starts builds its app from the environment and ``.env``
alone, not from these fixtures (``tests/test_openapi_cache.py`` builds one
for the OpenAPI document). A setting the app cannot start without, which
only a fixture here gives, gets a default for those processes at the top of
this file, after the imports: ``os.environ.setdefault("MY_SETTING", "value")``.
Without one the suite passes where ``.env`` sets it, and fails in CI.
"""

from collections.abc import Generator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from dependency_injector import providers
from flask import Flask
from flask.testing import FlaskClient
from pilot_platform.events.saved import Events
from sqlalchemy.orm import Session as DbSession

from app import models
from app.app_config import AppSettings
from app.config import Settings
from app.dashboard.readings import ReadingsService
from app.engine.bus import EngineEvent
from app.models import Document, Environment, Item, Project, User
from app.models.reference import DocumentRole, SessionState, UserKind
from app.services import controller_transport
from app.services.container import ServiceContainer
from app.services.controller_outage import ControllerOutage
from app.services.health_service import HealthService
from app.services.supervisor import Supervisor
from app.services.web_push import WebPushService
from app.utils.after_commit import clear_after_commit_callbacks
from app.utils.lifecycle_coordinator import LifecycleCoordinator
from app.utils.line_guard import LineGuard
from app.utils.pool_guard import PoolGuard
from app.utils.statement_cap import StatementCap

# Import all infrastructure fixtures
from tests.conftest_infrastructure import *  # noqa: F403
from tests.conftest_infrastructure import RunDatabases, _app_on, _create_test_app
from tests.conftest_infrastructure import pytest_configure as check_infrastructure
from tests.support.app_runs import AppRuns, ends_of_threads_let_be
from tests.support.core import OwnCore, as_the_app_of
from tests.support.detect_flakes import DetectFlakes
from tests.support.environments import store_environment, told
from tests.support.failed_tests import FailedTests, take_failed_tests_file
from tests.support.fake_collector import ServedFakeCollector
from tests.support.fake_controller import (
    ControllerClient,
    ServedFakeController,
    client_of,
)
from tests.support.fake_push_service import (
    ServedFakePushService,
    mint_vapid_key,
    web_push_of,
)
from tests.support.fake_sidecar import STORE_ENVIRONMENT_ID, SYNC_TOKEN, FakeSidecar
from tests.support.halves import (  # noqa: F401 - pytest's hooks, called here
    pytest_addoption,
    pytest_collection_modifyitems,
)
from tests.support.publications import COLLECTOR_TOKEN
from tests.support.select_tests import selected_tests_of
from tests.support.suite_lock import HeldLock, hold_suite_lock, suite_lock_file
from tests.support.supervisor import WAIT_SECONDS, Supervise
from tests.support.unrouted_requests import UnroutedRequests
from tests.support.uses import ProbeUse, plug_in
from tests.worker_database import WorkerDatabase

# The run's test suite lock, held while the run's config references it.
_SUITE_LOCK = pytest.StashKey[HeldLock | None]()

_POOL_GUARD = PoolGuard()

_STATEMENT_CAP = StatementCap()

_LINE_GUARD = LineGuard()

_UNROUTED_REQUESTS = UnroutedRequests()


def pytest_configure(config: pytest.Config) -> None:
    """The template's check that PostgreSQL answers, first: this hook takes the
    place of conftest_infrastructure.py's of the same name. Then the list of the
    tests that went red (tests/support/failed_tests.py), where the run is asked
    for one: on the controller, which takes the variable out of the environment
    before it starts a worker. And the detect-flakes mode
    (tests/support/detect_flakes.py) in every run a session makes, on the
    controller and on each worker: where the test suite lock is taken, so never
    in CI, a run on one process included. A run of listed tests alone blocks it
    (tests/support/rerun_tests.py). And on each worker of a gate's selection,
    what keeps its tests (tests/support/select_tests.py)."""
    check_infrastructure(config)
    failed_tests_file = take_failed_tests_file()
    if failed_tests_file is not None:
        config.pluginmanager.register(FailedTests(failed_tests_file), "failed_tests")
    if suite_lock_file() is not None:
        config.pluginmanager.register(DetectFlakes(), "detect_flakes")
    selected_tests = selected_tests_of(config)
    if selected_tests is not None:
        config.pluginmanager.register(selected_tests, "selected_tests")


def pytest_sessionstart(session: pytest.Session) -> None:
    """A run on xdist's workers, as ``kc project test`` runs the suite and a
    gate's selection of it, takes the test suite lock
    (tests/support/suite_lock.py) and holds it until the run ends. A run on one
    process takes none."""
    config = session.config
    # xdist's own test of a distributed run, whose workers carry `workerinput`.
    # It starts them in its own pytest_sessionstart, which runs last.
    if (
        not hasattr(config, "workerinput")
        and config.getoption("dist", "no") != "no"
        and not config.getoption("collectonly")
    ):
        config.stash[_SUITE_LOCK] = hold_suite_lock()


@pytest.fixture(scope="session", autouse=True)
def pool_guard_installed() -> Generator[None]:
    """The pool guard (app/utils/pool_guard.py) on every pool, for the
    run."""
    _POOL_GUARD.install()
    try:
        yield
    finally:
        _POOL_GUARD.uninstall()


@pytest.fixture(autouse=True)
def no_leftover_after_commit_callbacks() -> Generator[None]:
    """The test's thread holds no `after_commit()` callback a test before it
    left uncommitted: the `ContextVar` outlives a test, and the next
    `scoped_session` block would deliver them, on the shared bus."""
    clear_after_commit_callbacks()
    yield
    clear_after_commit_callbacks()


@pytest.fixture(autouse=True)
def pool_guard(pool_guard_installed: None) -> Generator[PoolGuard]:
    """Fails the test where a thread checked out a second connection of a
    pool while it held one: in the test, its fixtures, or a thread a test
    before it left running, whose stacks say so. A test that has the app
    nest drains it from the guard this hands it."""
    yield _POOL_GUARD
    nestings = _POOL_GUARD.drain()
    if nestings:
        pytest.fail("\n\n".join(n.describe() for n in nestings), pytrace=False)


@pytest.fixture(scope="session", autouse=True)
def statement_cap_installed() -> Generator[None]:
    """The statement cap (app/utils/statement_cap.py) on every engine, for
    the run."""
    _STATEMENT_CAP.install()
    try:
        yield
    finally:
        _STATEMENT_CAP.uninstall()


@pytest.fixture(autouse=True)
def statement_cap(statement_cap_installed: None) -> Generator[StatementCap]:
    """Fails the test where the app sent a statement over its bound: in the
    test, its fixtures, or a thread a test before it left running, whose
    stack says so. A test that has the app send one drains it from the cap
    this hands it."""
    yield _STATEMENT_CAP
    statements = _STATEMENT_CAP.drain()
    if statements:
        pytest.fail("\n\n".join(s.describe() for s in statements), pytrace=False)


@pytest.fixture(scope="session", autouse=True)
def line_guard_installed() -> Generator[None]:
    """The line guard (app/utils/line_guard.py) on every engine, for the run."""
    _LINE_GUARD.install()
    try:
        yield
    finally:
        _LINE_GUARD.uninstall()


@pytest.fixture(autouse=True)
def line_guard(line_guard_installed: None) -> Generator[LineGuard]:
    """Fails the test where the app read or wrote tables of both sides of the line
    between Agents' side and the rest, in one statement or, where its sessions are
    real, in one transaction: in the test, its fixtures, or a thread a test before it
    left running, whose stacks say so. A test that has the app cross drains it from
    the guard this hands it."""
    yield _LINE_GUARD
    crossings = _LINE_GUARD.drain()
    if crossings:
        pytest.fail("\n\n".join(c.describe() for c in crossings), pytrace=False)


@pytest.fixture(autouse=True)
def events_settled_on_session(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> None:
    """On ``session`` every caller is in the one transaction of the test, which has
    not ended, so that no event of it would ever count as settled. Each that was given
    out can be seen there, and an answer's number says so."""
    if "session" in request.fixturenames:
        monkeypatch.setattr(
            Events,
            "up_to",
            lambda events, session: events.given_out(session.connection()),
        )


@pytest.fixture(scope="session", autouse=True)
def unrouted_requests_installed() -> Generator[None]:
    """The unrouted requests' notes (tests/support/unrouted_requests.py), for
    the run."""
    _UNROUTED_REQUESTS.install()
    try:
        yield
    finally:
        _UNROUTED_REQUESTS.uninstall()


@pytest.fixture(autouse=True)
def unrouted_requests(
    unrouted_requests_installed: None,
) -> Generator[UnroutedRequests]:
    """Fails the test where the app took a request that no route has: in the
    test, its fixtures, or a thread a test before it left running. A test that
    is about such a path drains it from the notes this hands it."""
    yield _UNROUTED_REQUESTS
    unrouted = _UNROUTED_REQUESTS.drain()
    if unrouted:
        pytest.fail(
            "No route of the app has: " + ", ".join(map(str, unrouted)),
            pytrace=False,
        )


@pytest.fixture(scope="session")
def test_app_settings() -> AppSettings:
    """The app settings, with the store's sync configured as the fake sidecar
    calls it, and the collector's bearer. No `STORE_ENVIRONMENT_ID`: the store
    is the one the record names (`environment`), as on a switched stage."""
    # The fake sidecar reads its change stream up to a heartbeat.
    return AppSettings(
        sync_token=SYNC_TOKEN,
        collector_token=COLLECTOR_TOKEN,
        sync_heartbeat_seconds=0.01,
    )


@pytest.fixture(autouse=True)
def controller_outage(app: Flask, session_app_isolation: None) -> ControllerOutage:
    """The session app's outage for this test alone, off: the container's
    Singleton outlives the test, and a test that turns it leaves the next
    one as it found it. The isolation's teardown takes the override off. The
    condition service, a Singleton on it, is built afresh on it."""
    outage = ControllerOutage()
    app.container.controller_outage.override(providers.Object(outage))
    app.container.condition_service.reset()
    return outage


@pytest.fixture(autouse=True)
def no_catalogue_held(app: Flask) -> None:
    """The process holds no catalogue of the dashboard's a test before this
    one assembled from rows its transaction then rolled back."""
    app.container.catalogue_service().drop()


@pytest.fixture
def own_core(
    run_databases: RunDatabases, new_core_database: str, tmp_path: Path
) -> Generator[OwnCore]:
    """A Core of the test's own, which it starts. For whatever changes Core's Users,
    since the process's Core keeps them from test to test."""
    core = OwnCore(run_databases, new_core_database, tmp_path)
    try:
        yield core
    finally:
        core.end()


@pytest.fixture
def app_of_own_core(
    own_core: OwnCore,
    worker_database: WorkerDatabase,
    test_settings: Settings,
    test_app_settings: AppSettings,
) -> Generator[Flask]:
    """An app that stands on ``own_core``, which may not be there yet, on a database
    as ``committed_app``'s is. Nothing of it runs in the background: a test starts
    what it needs."""
    app_settings = test_app_settings.model_copy(update=as_the_app_of(own_core.url))
    with (
        worker_database.lend() as url,
        _app_on(url, test_settings, app_settings) as application,
    ):
        yield application


@pytest.fixture
def app_runs(
    request: pytest.FixtureRequest,
    worker_database: WorkerDatabase,
    test_settings: Settings,
    test_app_settings: AppSettings,
) -> Generator[AppRuns]:
    """Whole apps that a test starts, one after the other, on a database as
    ``committed_app``'s is, and ends between two of their transactions.

    The test's fake controller, ``fake_controller`` or a ``fake`` of its own, still
    serves as the apps stop, in whichever order the test asks for the two. A stream
    that the controller ends as its app closes it can have that close raise, and the
    app's later loops are then never told to stop."""
    for fake in ("fake_controller", "fake"):
        if fake in request.fixturenames:
            # What is there before this fixture is torn down behind it.
            request.getfixturevalue(fake)
    with worker_database.lend() as url, ends_of_threads_let_be():
        runs = AppRuns(_create_test_app, url, test_settings, test_app_settings)
        try:
            yield runs
        finally:
            runs.end()


@pytest.fixture
def person(session: DbSession) -> User:
    """A person who has signed in."""
    user = User(
        kind_code=UserKind.PERSON,
        subject="subject-ada",
        handle="ada",
        name="Ada Example",
        avatar_slot=1,
    )
    session.add(user)
    session.flush()
    return user


@pytest.fixture
def service_user(session: DbSession) -> User:
    """A service user, as Core has one of a command's (DB 338)."""
    user = User(
        kind_code=UserKind.SERVICE,
        subject="subject-fleet",
        handle="fleet",
        name="KubeCoder fleet",
    )
    session.add(user)
    session.flush()
    return user


@pytest.fixture
def project(session: DbSession, person: User) -> Project:
    """A draft, created by ``person``."""
    draft = Project(created_by_user_id=person.id)
    session.add(draft)
    session.flush()
    return draft


@pytest.fixture
def probe_use(container: ServiceContainer) -> Generator[ProbeUse]:
    """The tests' own use, on no project, plugged into the container's lookup
    for the test (tests/support/uses.py)."""
    use = ProbeUse()
    plug_in(container, use)
    try:
        yield use
    finally:
        container.session_uses.reset_last_overriding()


@pytest.fixture
def store(session: DbSession) -> Environment:
    """The store the record names (F170.2), with no report of the
    controller's on its row yet: Pilot's first touch takes one
    (`EnvironmentService.ensure_environment`)."""
    return store_environment(
        session, name=STORE_ENVIRONMENT_ID, exempt=False, state=None, seen=False
    )


@pytest.fixture
def environment(session: DbSession, store: Environment) -> Environment:
    """An environment Pilot has touched: the store, its row as a report of the
    controller's left it."""
    store.name = "Example-1"
    told(session, store, server_created_at=datetime.now(UTC) - timedelta(days=1))
    return store


@pytest.fixture
def project_session(
    session: DbSession, project: Project, environment: Environment
) -> models.Session:
    """A work Session of ``project``, running in ``environment``."""
    # The infrastructure's star import shadows the model's name here.
    run = models.Session(
        project_id=project.id,
        environment_id=environment.id,
        kind_code="work",
        cwd="/work/Example",
        token_hash="1" * 64,
        state_code=SessionState.RUNNING,
    )
    session.add(run)
    session.flush()
    return run


@pytest.fixture
def item(session: DbSession, project: Project, project_session: models.Session) -> Item:
    """The first Item of ``project``, a decision ``project_session`` added."""
    entry = Item(
        project_id=project.id,
        seq=1,
        kind_code="decision",
        title="Which colour for the badge?",
        created_by_session_id=project_session.id,
    )
    session.add(entry)
    session.flush()
    return entry


@pytest.fixture
def draft_document(session: DbSession, project: Project) -> Document:
    """``project``'s draft, with no text yet."""
    draft = Document(
        path="project.md",
        project_id=project.id,
        role_code=DocumentRole.DRAFT,
    )
    session.add(draft)
    session.flush()
    return draft


@pytest.fixture
def fake_sidecar(
    client: FlaskClient, environment: Environment
) -> Generator[FakeSidecar]:
    """The store's sidecar, with an empty tree, calling the sync routes
    through ``client``; its change stream is open from the start, so it
    drains what the engine's bus delivers during the test."""
    clear_after_commit_callbacks()
    sidecar = FakeSidecar(client)
    sidecar.listen()
    try:
        yield sidecar
    finally:
        sidecar.close()
        clear_after_commit_callbacks()


@pytest.fixture
def engine_events(container: ServiceContainer) -> Generator[list[EngineEvent]]:
    """Every event the engine's bus delivers during the test, in order.

    The bus delivers once a commit runs the ``after_commit()`` callbacks: a
    request's teardown, or ``scoped_session(container)``. Callbacks a test
    leaves uncommitted are dropped at both ends.
    """
    events: list[EngineEvent] = []
    bus = container.engine_bus()
    clear_after_commit_callbacks()
    bus.subscribe(events.append)
    try:
        yield events
    finally:
        bus.unsubscribe(events.append)
        clear_after_commit_callbacks()


@pytest.fixture
def fake_controller() -> Generator[ServedFakeController]:
    """The KubeCoder controller's fake, served over HTTP with no environment;
    the test drives it through its verbs. Its keepalive is 0.2 s."""
    fake = ServedFakeController(keepalive_seconds=0.2)
    try:
        yield fake
    finally:
        fake.close()


@pytest.fixture
def ample_checks(monkeypatch: pytest.MonkeyPatch) -> None:
    """No readiness check of the test's runs out of time, however busy the
    host: readyz waits 0.8 s for one, and the controller's client 2 s for the
    controller's answer, and here each waits `WAIT_SECONDS`."""
    defaults = HealthService.register_check.__kwdefaults__
    monkeypatch.setitem(defaults, "timeout", WAIT_SECONDS)
    monkeypatch.setattr(
        controller_transport, "_READINESS_TIMEOUT_SECONDS", WAIT_SECONDS
    )


@pytest.fixture
def controller_client(
    container: ServiceContainer, fake_controller: ServedFakeController
) -> ControllerClient:
    """The real client, talking to ``fake_controller``: the container's client
    for the test."""
    return client_of(container, fake_controller)


@pytest.fixture
def committed_controller_client(
    committed_app: Flask, fake_controller: ServedFakeController
) -> ControllerClient:
    """The real client, talking to ``fake_controller``: ``committed_app``'s
    container's client."""
    return client_of(committed_app.container, fake_controller)


@pytest.fixture
def fake_collector(app: Flask) -> Generator[ServedFakeCollector]:
    """The collector's fake, served over HTTP with no reading, the
    container's for the test: a scenario a test loads is handed to it."""
    fake = ServedFakeCollector()
    app.container.fake_collector.override(providers.Object(fake))
    try:
        yield fake
    finally:
        fake.close()


@pytest.fixture
def readings_service(
    app: Flask, fake_collector: ServedFakeCollector, tmp_path: Path
) -> ReadingsService:
    """The real reads of a conversation's reading, from ``fake_collector``,
    kept in a folder of the test's: the container's for the test."""
    service = ReadingsService(
        fake_collector.url, COLLECTOR_TOKEN, tmp_path / "readings", 64 * 1024 * 1024
    )
    app.container.readings_service.override(providers.Object(service))
    return service


@pytest.fixture
def fake_push_service() -> Generator[ServedFakePushService]:
    """The push service's fake, served over HTTP with no subscription; the
    test subscribes its browsers there."""
    fake = ServedFakePushService()
    try:
        yield fake
    finally:
        fake.close()


@pytest.fixture
def vapid_key() -> str:
    """A stage's VAPID key, minted for the test."""
    return mint_vapid_key()


@pytest.fixture
def web_push_service(container: ServiceContainer, vapid_key: str) -> WebPushService:
    """The real web push service under ``vapid_key``: the container's for the
    test."""
    return web_push_of(container, vapid_key)


@pytest.fixture
def supervise() -> Generator[Supervise]:
    """Builds a supervisor on a lifecycle coordinator of its own, whose
    shutdown the teardown runs if the test did not."""
    coordinators: list[LifecycleCoordinator] = []

    def build(
        container: ServiceContainer,
        *,
        controller_configured: bool = True,
        tick: float = 0.05,
        backoff: tuple[float, float] = (0.05, 0.2),
        budget: int = 20,
    ) -> tuple[Supervisor, LifecycleCoordinator]:
        coordinator = LifecycleCoordinator(graceful_shutdown_timeout=budget)
        coordinators.append(coordinator)
        supervisor = Supervisor(
            container=container,
            lifecycle_coordinator=coordinator,
            controller_configured=controller_configured,
            scheduler_tick_seconds=tick,
            restart_backoff_initial_seconds=backoff[0],
            restart_backoff_max_seconds=backoff[1],
        )
        return supervisor, coordinator

    yield build

    for coordinator in coordinators:
        if not coordinator.is_shutting_down():
            coordinator.shutdown()
