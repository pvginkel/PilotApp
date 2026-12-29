"""For how long an app has been without trouble, the problems its parts report, and the
look at its checks that nobody asks for."""

import logging
import threading
import time
from collections.abc import Callable, Iterator

import pytest
from dependency_injector import providers
from flask import Flask
from flask.testing import FlaskClient

from app import create_app
from app.app_config import AppSettings
from app.config import Settings
from app.services import health_service
from app.services.container import ServiceContainer
from app.services.health_service import CheckResult, CheckStatus, HealthService
from app.utils.lifecycle_coordinator import LifecycleCoordinator
from tests.conftest_infrastructure import _clear_prometheus_registry, _dispose_app
from tests.support.clock import clock_by_hand

type MoveOn = Callable[[float], None]

# The longest a test waits for the watch to get somewhere. None passes by it.
_WAIT_SECONDS = 30


class Depended:
    """A system that an app depends on, and the check of it."""

    def __init__(self) -> None:
        self.answers: Callable[[], CheckResult] = self.is_up

    def check(self) -> CheckResult:
        return self.answers()

    @staticmethod
    def is_up() -> CheckResult:
        return CheckResult(CheckStatus.OK)

    @staticmethod
    def is_down() -> CheckResult:
        return CheckResult(CheckStatus.ERROR, "it is down")

    @staticmethod
    def raises() -> CheckResult:
        raise ConnectionError("refused")


@pytest.fixture
def system() -> Depended:
    return Depended()


@pytest.fixture
def move_on() -> Iterator[MoveOn]:
    """Moves the health service's clock on, which stands still else."""
    with clock_by_hand(health_service) as move_on:
        yield move_on


@pytest.fixture
def coordinator() -> Iterator[LifecycleCoordinator]:
    coordinator = LifecycleCoordinator(graceful_shutdown_timeout=0)
    yield coordinator
    coordinator.shutdown()


@pytest.fixture
def health(
    move_on: MoveOn, coordinator: LifecycleCoordinator, test_settings: Settings
) -> HealthService:
    """One of the test's own, by the clock that the test moves on."""
    return HealthService(coordinator, test_settings)


@pytest.fixture
def look(app: Flask, health: HealthService) -> Callable[[], None]:
    """Has the checks run, as somebody who asks for readyz does."""

    def look() -> None:
        health.clear_cache()
        with app.app_context():
            health.check_readyz()

    return look


@pytest.fixture
def quick_watch(monkeypatch: pytest.MonkeyPatch) -> None:
    """The watch looks at the checks again at once."""
    monkeypatch.setattr(health_service, "WATCH_INTERVAL_SECONDS", 0.005)


def wait_until(condition: Callable[[], bool]) -> None:
    deadline = time.perf_counter() + _WAIT_SECONDS
    while not condition():
        assert time.perf_counter() < deadline
        time.sleep(0.005)


def watches() -> list[threading.Thread]:
    return [each for each in threading.enumerate() if each.name == "health-watch"]


class TestReportProblem:
    @pytest.fixture
    def readyz(
        self, client: FlaskClient, container: ServiceContainer, health: HealthService
    ) -> Callable[[], tuple[int, dict[str, object]]]:
        """What `/health/readyz` answers of `health`: its status and its body."""
        container.health_service.override(providers.Object(health))

        def ask() -> tuple[int, dict[str, object]]:
            answer = client.get("/health/readyz")
            return answer.status_code, answer.get_json()

        return ask

    def test_readyz_has_it_beside_the_checks_until_it_is_over(
        self,
        health: HealthService,
        system: Depended,
        readyz: Callable[[], tuple[int, dict[str, object]]],
        test_settings: Settings,
    ) -> None:
        health.register_check("system", system.check, critical=True)
        as_ever = {
            "status": "ok",
            "ready": True,
            "stage": test_settings.stage,
            "checks": {"system": {"status": "ok", "critical": True}},
        }

        assert readyz() == (200, as_ever)
        health.report_problem("following", "the connection is lost")
        health.report_problem("tidying", "nobody says how the apps are")
        assert readyz() == (
            200,
            {
                **as_ever,
                "status": "degraded",
                "problems": {
                    "following": "the connection is lost",
                    "tidying": "nobody says how the apps are",
                },
            },
        )
        health.end_problem("following")
        assert readyz()[1]["problems"] == {"tidying": "nobody says how the apps are"}
        health.end_problem("tidying")
        assert readyz() == (200, as_ever)

    def test_an_app_is_not_ready_by_its_critical_check_and_never_by_a_problem(
        self,
        health: HealthService,
        system: Depended,
        readyz: Callable[[], tuple[int, dict[str, object]]],
    ) -> None:
        system.answers = system.is_down
        health.register_check("system", system.check, critical=True)
        health.report_problem("following", "the connection is lost")

        status, body = readyz()

        assert (status, body["status"], body["ready"]) == (503, "not_ready", False)
        assert body["problems"] == {"following": "the connection is lost"}

    def test_the_words_last_reported_stand(
        self,
        health: HealthService,
        readyz: Callable[[], tuple[int, dict[str, object]]],
    ) -> None:
        health.report_problem("following", "the connection is lost")
        health.report_problem("following", "event 41 cannot be handled")

        assert readyz()[1]["problems"] == {"following": "event 41 cannot be handled"}
        health.end_problem("following")
        assert "problems" not in readyz()[1]

    def test_the_log_has_each_change_of_it_once(
        self, health: HealthService, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.INFO, logger=health_service.__name__):
            health.end_problem("following")
            health.report_problem("following", "the connection is lost")
            health.report_problem("following", "the connection is lost")
            health.report_problem("following", "event 41 cannot be handled")
            health.end_problem("following")
            health.end_problem("following")

        assert [(each.levelname, each.getMessage()) for each in caplog.records] == [
            ("WARNING", "Problem following: the connection is lost"),
            ("WARNING", "Problem following: event 41 cannot be handled"),
            ("INFO", "Problem following is over"),
        ]


class TestSecondsWithoutTrouble:
    def test_it_counts_from_the_apps_start(
        self, health: HealthService, move_on: MoveOn
    ) -> None:
        assert health.seconds_without_trouble() == 0
        move_on(75)
        assert health.seconds_without_trouble() == 75

    @pytest.mark.parametrize("critical", [True, False])
    @pytest.mark.parametrize("answers", [Depended.is_down, Depended.raises])
    def test_there_is_none_while_a_check_fails_and_it_counts_from_zero_after(
        self,
        health: HealthService,
        system: Depended,
        look: Callable[[], None],
        move_on: MoveOn,
        critical: bool,
        answers: Callable[[], CheckResult],
    ) -> None:
        health.register_check("system", system.check, critical=critical)
        look()
        move_on(75)
        assert health.seconds_without_trouble() == 75

        system.answers = answers
        look()
        assert health.seconds_without_trouble() is None
        move_on(75)
        look()
        assert health.seconds_without_trouble() is None

        system.answers = system.is_up
        look()
        assert health.seconds_without_trouble() == 0
        move_on(20)
        look()
        assert health.seconds_without_trouble() == 20

    def test_a_check_that_runs_out_of_time_is_trouble(
        self,
        health: HealthService,
        system: Depended,
        look: Callable[[], None],
        move_on: MoveOn,
    ) -> None:
        answered = threading.Event()

        def answers_late() -> CheckResult:
            assert answered.wait(_WAIT_SECONDS)
            return CheckResult(CheckStatus.OK)

        system.answers = answers_late
        health.register_check("system", system.check, critical=False, timeout=0.01)
        move_on(75)

        try:
            look()
            assert health.seconds_without_trouble() is None
        finally:
            answered.set()

        def is_over() -> bool:
            look()
            return health.seconds_without_trouble() == 0

        wait_until(is_over)

    def test_a_check_that_is_switched_off_is_no_trouble(
        self,
        health: HealthService,
        look: Callable[[], None],
        move_on: MoveOn,
    ) -> None:
        health.register_check(
            "system", lambda: CheckResult(CheckStatus.DISABLED), critical=False
        )
        move_on(75)

        look()

        assert health.seconds_without_trouble() == 75

    def test_there_is_none_while_a_problem_is_reported_and_it_counts_from_zero_after(
        self, health: HealthService, look: Callable[[], None], move_on: MoveOn
    ) -> None:
        move_on(75)
        health.report_problem("following", "the connection is lost")
        assert health.seconds_without_trouble() is None
        move_on(75)
        look()
        assert health.seconds_without_trouble() is None

        health.end_problem("following")
        assert health.seconds_without_trouble() == 0
        move_on(20)
        assert health.seconds_without_trouble() == 20

    def test_a_problem_that_came_and_went_between_two_looks_counts(
        self, health: HealthService, look: Callable[[], None], move_on: MoveOn
    ) -> None:
        look()
        move_on(75)
        health.report_problem("following", "the connection is lost")
        health.end_problem("following")
        move_on(5)
        look()

        assert health.seconds_without_trouble() == 5

    def test_the_end_of_a_problem_that_nobody_reported_is_nothing(
        self, health: HealthService, move_on: MoveOn
    ) -> None:
        move_on(75)

        health.end_problem("following")

        assert health.seconds_without_trouble() == 75

    @pytest.mark.parametrize("last", ["the check", "a problem"])
    def test_it_counts_from_the_end_of_the_last_trouble(
        self,
        health: HealthService,
        system: Depended,
        look: Callable[[], None],
        move_on: MoveOn,
        last: str,
    ) -> None:
        system.answers = system.is_down
        health.register_check("system", system.check, critical=False)
        health.report_problem("following", "the connection is lost")
        health.report_problem("tidying", "nobody says how the apps are")
        look()

        def end_the_check() -> None:
            system.answers = system.is_up
            look()

        def end_a_problem() -> None:
            health.end_problem("tidying")

        health.end_problem("following")
        ends = [end_the_check, end_a_problem]
        for end in ends if last == "a problem" else reversed(ends):
            assert health.seconds_without_trouble() is None
            move_on(10)
            end()

        assert health.seconds_without_trouble() == 0


@pytest.mark.usefixtures("quick_watch")
class TestStartWatching:
    def test_it_finds_out_that_a_check_fails_and_works_again(
        self, app: Flask, health: HealthService, system: Depended, move_on: MoveOn
    ) -> None:
        health.register_check("system", system.check, critical=False)
        health.start_watching(app)

        def is_found_out() -> bool:
            # What passed is kept for so long, for readyz and for the watch.
            move_on(health_service.CACHE_TTL_SECONDS)
            return health.seconds_without_trouble() is None

        system.answers = system.is_down
        wait_until(is_found_out)
        system.answers = system.is_up
        wait_until(lambda: health.seconds_without_trouble() == 0)
        system.answers = system.is_down
        wait_until(is_found_out)

    def test_it_ends_with_the_app(
        self,
        app: Flask,
        health: HealthService,
        coordinator: LifecycleCoordinator,
    ) -> None:
        health.start_watching(app)
        assert len(watches()) == 1

        coordinator.shutdown()

        assert watches() == []


class TestWatchInterval:
    def test_a_check_that_begins_to_fail_is_found_out_within_a_minute(self) -> None:
        # What passed just before is kept, and the check then runs out of time.
        assert (
            health_service.CACHE_TTL_SECONDS
            + health_service.WATCH_INTERVAL_SECONDS
            + health_service.DEFAULT_CHECK_TIMEOUT_SECONDS
        ) < 60


@pytest.mark.usefixtures("quick_watch")
class TestTheWatchOfAnApp:
    @pytest.fixture
    def make(
        self,
        app: Flask,
        test_settings: Settings,
        test_app_settings: AppSettings,
        monkeypatch: pytest.MonkeyPatch,
    ) -> Iterator[Callable[[bool], HealthService]]:
        """Makes an app, one that serves or a command's, without the services that the
        first starts, and gives its health service."""
        monkeypatch.setattr(
            "app.services.container.start_background_services", lambda container: None
        )
        settings = test_settings.model_copy(
            update={"database_url": app.config["SQLALCHEMY_DATABASE_URI"]}
        )
        made: list[Flask] = []

        def make(serves: bool) -> HealthService:
            _clear_prometheus_registry()
            application = create_app(
                settings,
                app_settings=test_app_settings,
                skip_background_services=not serves,
            )
            made.append(application)
            health: HealthService = application.container.health_service()
            return health

        yield make
        for application in made:
            _dispose_app(application)

    def test_one_that_serves_finds_out_by_itself_that_a_check_fails(
        self, make: Callable[[bool], HealthService]
    ) -> None:
        health = make(True)

        health.register_check("system", Depended.is_down, critical=False)

        wait_until(lambda: health.seconds_without_trouble() is None)

    def test_a_command_has_no_watch(
        self, make: Callable[[bool], HealthService]
    ) -> None:
        make(False)

        assert watches() == []
