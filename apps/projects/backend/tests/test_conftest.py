"""The suite's own fixtures in tests/conftest.py: `pool_guard` fails a test
that leaves a nesting of the app's to it, `statement_cap` one that leaves a
statement of the app's over its bound, `line_guard` one that leaves a statement with
tables of both sides of the line between Agents' side and the rest, and
`unrouted_requests` one that leaves a request no route took; the detect-flakes mode it registers in
a session's run (tests/support/detect_flakes.py); its hook's check that
PostgreSQL answers; and the filter of pyproject.toml that turns SQLAlchemy's
warning of a cartesian product into a failure.

Each test of the four fixtures runs one of its own on a pytester run inside this
one, which takes them as they are, on the guards, the cap and the notes this run's
session fixtures installed. The app's code that nests or sends is a module compiled
as one of app/, none on disk, so that `backend_stack()` reads its frames as
the app's, on an engine of the inner run's own: that run has no app."""

from collections.abc import Callable
from pathlib import Path

import pytest
from flask import Flask
from sqlalchemy import select
from sqlalchemy.exc import SAWarning
from sqlalchemy.orm import Session

from app.extensions import db
from app.models import Project, User
from tests import conftest

pytest_plugins = ["pytester"]

_CONFTEST = '''
from collections.abc import Generator

import pytest
from sqlalchemy import Engine, create_engine

from tests.conftest import (  # noqa: F401
    line_guard,
    pool_guard,
    statement_cap,
    unrouted_requests,
)


@pytest.fixture(scope="session")
def pool_guard_installed() -> Generator[None]:
    """The run's around this one."""
    yield


@pytest.fixture(scope="session")
def statement_cap_installed() -> Generator[None]:
    """The run's around this one."""
    yield


@pytest.fixture(scope="session")
def line_guard_installed() -> Generator[None]:
    """The run's around this one."""
    yield


@pytest.fixture(scope="session")
def unrouted_requests_installed() -> Generator[None]:
    """The run's around this one."""
    yield


@pytest.fixture
def engine() -> Generator[Engine]:
    engine = create_engine({url!r})
    try:
        yield engine
    finally:
        engine.dispose()
'''

_TESTS = '''
from pathlib import Path

from sqlalchemy import Engine

import app
from app.app import App
from app.utils.statement_cap import CAP

_APP_CODE = """
def nest(engine):
    with engine.connect(), engine.connect():
        pass


def send(engine, statement):
    with engine.connect() as connection:
        connection.exec_driver_sql(statement)
"""

the_apps: dict = {}
exec(compile(_APP_CODE, str(Path(app.__file__).parent / "faults.py"), "exec"), the_apps)


def test_it_leaves_a_nesting(engine: Engine) -> None:
    the_apps["nest"](engine)


def test_it_leaves_a_long_statement(engine: Engine) -> None:
    the_apps["send"](engine, "SELECT 1 -- " + "-" * CAP)


def test_it_leaves_a_statement_across_the_line(engine: Engine) -> None:
    the_apps["send"](engine, "SELECT 1 FROM users, agents.app_events")


def orchard() -> App:
    """An app of Pilot's with one route, which holds no tree."""
    application = App("orchard")
    application.add_url_rule("/trees/<uuid:tree_id>", "tree", lambda tree_id: ("", 404))
    return application


def test_it_asks_a_path_no_route_has() -> None:
    assert orchard().test_client().get("/pears").status_code == 404


def test_it_asks_for_a_tree_that_is_gone() -> None:
    path = "/trees/00000000-0000-4000-8000-000000000000"
    assert orchard().test_client().get(path).status_code == 404


def test_it_asks_with_no_id(unrouted_requests) -> None:
    assert orchard().test_client().get("/trees/plum").status_code == 404
    unrouted_requests.expect_no_id("plum")


def test_it_asks_with_no_id_where_no_route_takes_one(unrouted_requests) -> None:
    assert orchard().test_client().get("/pears/plum").status_code == 404
    unrouted_requests.expect_no_id("plum")
'''


# The mode as a session's run registers it, on a cap of 2.
_FLAKES_CONFTEST = """
from tests.support.detect_flakes import DetectFlakes


def pytest_configure(config):
    config.pluginmanager.register(DetectFlakes(cap=2), "detect_flakes")
"""

# On one process, in this order: the third test's first failure is the run's
# third, past the cap of 2.
_FLAKES = '''
from pathlib import Path


def _attempt(name: str) -> int:
    """How many times the test ran before, across the run's processes."""
    file = Path(__file__).parent / f"{name}.attempts"
    attempts = int(file.read_text()) if file.exists() else 0
    file.write_text(str(attempts + 1))
    return attempts


def test_a_passes_on_a_rerun() -> None:
    assert _attempt("a") > 0


def test_b_fails_every_attempt() -> None:
    _attempt("b")
    assert False


def test_c_fails_past_the_cap() -> None:
    _attempt("c")
    assert False
'''

# A test that fails twice, prints a line of a pytest's summary, and logs in its
# call and in its teardown.
_FAILS_TWICE = """
import logging
from collections.abc import Generator

import pytest
from test_flakes import _attempt

logger = logging.getLogger("orchard")


@pytest.fixture
def basket() -> Generator[None]:
    yield
    logger.warning("the basket is back")


def test_e_passes_on_its_second_rerun(basket: None) -> None:
    attempt = _attempt("e") + 1
    print("FAILED tests/test_plums.py::test_a_plum_is_ripe - assert False")
    logger.warning(f"no ladder, on attempt {attempt}")
    assert attempt > 2, f"no pear, on attempt {attempt}"
"""

_RED = (
    "🔁 The run is red: 1 test passed only on a rerun, named FLAKY above. "
    "A test named FAILED failed every attempt."
)

_BACKEND_DIR = Path(__file__).resolve().parent.parent


@pytest.fixture
def run_reports(
    app: Flask, pytester: pytest.Pytester
) -> Callable[[str], list[pytest.TestReport]]:
    """Runs the test `name` of `_TESTS` on the session app's database, and
    gives its reports, its setup's, its call's and its teardown's."""
    with app.app_context():
        url = db.engine.url.render_as_string(hide_password=False)
    pytester.makeconftest(_CONFTEST.format(url=url))
    pytester.makepyfile(test_faults=_TESTS)

    def run(name: str) -> list[pytest.TestReport]:
        reprec = pytester.inline_run(
            "-p", "no:cacheprovider", f"test_faults.py::{name}"
        )
        return reprec.getreports("pytest_runtest_logreport")

    return run


@pytest.fixture
def run_one(
    run_reports: Callable[[str], list[pytest.TestReport]],
) -> Callable[[str], pytest.TestReport]:
    """Runs the test `name` of `_TESTS`, which passes up to its teardown, and
    gives its teardown's report."""

    def run(name: str) -> pytest.TestReport:
        reports = run_reports(name)
        assert [(r.when, r.outcome) for r in reports[:2]] == [
            ("setup", "passed"),
            ("call", "passed"),
        ]
        [teardown] = reports[2:]
        return teardown

    return run


class TestConfigure:
    def test_ends_the_run_where_postgresql_does_not_answer(
        self, pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        config = pytester.parseconfig()
        # Nothing serves port 1.
        monkeypatch.setenv(
            "TEST_DATABASE_ADMIN_URL", "postgresql+psycopg://ada@localhost:1/postgres"
        )

        with pytest.raises(
            pytest.exit.Exception, match="^PostgreSQL is not reachable at "
        ) as ended:
            conftest.pytest_configure(config)

        assert ended.value.returncode == 1


class TestSuiteFixtures:
    def test_the_pool_guard_fails_a_test_that_leaves_a_nesting(
        self, run_one: Callable[[str], pytest.TestReport]
    ) -> None:
        teardown = run_one("test_it_leaves_a_nesting")

        assert teardown.failed
        assert (
            "checked out a second connection of a pool while it held one"
            in teardown.longreprtext
        )
        assert "app/faults.py:3 in nest" in teardown.longreprtext

    def test_the_statement_cap_fails_a_test_that_leaves_a_long_statement(
        self, run_one: Callable[[str], pytest.TestReport]
    ) -> None:
        teardown = run_one("test_it_leaves_a_long_statement")

        assert teardown.failed
        assert (
            "A statement of 2,012 characters, over its bound of 2,000, sent at:"
            in teardown.longreprtext
        )
        assert "app/faults.py:9 in send" in teardown.longreprtext

    def test_the_line_guard_fails_a_test_that_leaves_a_statement_across_the_line(
        self, run_one: Callable[[str], pytest.TestReport]
    ) -> None:
        teardown = run_one("test_it_leaves_a_statement_across_the_line")

        assert teardown.failed
        assert "A statement names tables of both sides of the" in teardown.longreprtext
        assert "app/faults.py:9 in send" in teardown.longreprtext

    def test_a_request_that_no_route_took_fails_the_test_that_leaves_it(
        self, run_one: Callable[[str], pytest.TestReport]
    ) -> None:
        teardown = run_one("test_it_asks_a_path_no_route_has")

        assert teardown.failed
        assert teardown.longreprtext == "No route of the app has: GET /pears"

    @pytest.mark.parametrize(
        "name", ["test_it_asks_for_a_tree_that_is_gone", "test_it_asks_with_no_id"]
    )
    def test_a_404_for_what_is_gone_or_for_want_of_an_id_fails_none(
        self, run_one: Callable[[str], pytest.TestReport], name: str
    ) -> None:
        assert run_one(name).passed

    def test_a_test_of_an_id_fails_where_no_route_takes_one(
        self, run_reports: Callable[[str], list[pytest.TestReport]]
    ) -> None:
        [_, call, _] = run_reports("test_it_asks_with_no_id_where_no_route_takes_one")

        assert call.failed
        assert (
            "No route of the app has GET /pears/plum with an id for plum"
            in call.longreprtext
        )


class TestWarningFilters:
    def test_a_statement_that_crosses_two_tables_raises(self, session: Session) -> None:
        with pytest.raises(SAWarning, match="has a cartesian product between"):
            session.execute(select(User.id, Project.id))


class TestDetectFlakes:
    @pytest.fixture
    def flakes(self, pytester: pytest.Pytester) -> pytest.Pytester:
        pytester.makeconftest(_FLAKES_CONFTEST)
        pytester.makepyfile(test_flakes=_FLAKES)
        return pytester

    @staticmethod
    def attempts(pytester: pytest.Pytester) -> dict[str, int]:
        """Each test's attempts, by its letter."""
        return {
            file.stem: int(file.read_text())
            for file in sorted(pytester.path.glob("*.attempts"))
        }

    @staticmethod
    def shown(result: pytest.RunResult) -> list[str]:
        """The lines of the failed attempts the summary shows, without their
        margin."""
        return [line[2:] for line in result.outlines if line.startswith("| ")]

    def test_names_a_test_that_passed_only_on_a_rerun_and_keeps_the_run_red(
        self, flakes: pytest.Pytester
    ) -> None:
        result = flakes.runpytest("-p", "no:cacheprovider", "-k", "a_passes")

        assert self.attempts(flakes) == {"a": 2}
        assert result.ret == pytest.ExitCode.TESTS_FAILED
        result.stdout.fnmatch_lines(
            [
                "*= detect-flakes =*",
                "FLAKY test_flakes.py::test_a_passes_on_a_rerun - passed only on a rerun",
                _RED,
            ]
        )

    def test_reruns_a_failing_test_twice_and_none_past_the_cap_saying_so(
        self, flakes: pytest.Pytester
    ) -> None:
        result = flakes.runpytest("-p", "no:cacheprovider")

        assert self.attempts(flakes) == {"a": 2, "b": 3, "c": 1}
        assert result.parseoutcomes() == {"passed": 1, "failed": 2, "rerun": 3}
        assert result.ret == pytest.ExitCode.TESTS_FAILED
        result.stdout.fnmatch_lines(
            [
                "*= detect-flakes =*",
                "FLAKY test_flakes.py::test_a_passes_on_a_rerun - passed only on a rerun",
                "FAILED test_flakes.py::test_b_fails_every_attempt - failed every attempt",
                "NOT RERUN test_flakes.py::test_c_fails_past_the_cap"
                " - failed once, past the cap",
                _RED,
                "🔁 The cap of 2 failed tests a run was reached: past it, 1 test failed"
                " once and was not rerun, named NOT RERUN above.",
            ]
        )
        # pytest shows the failures of the two others itself.
        shown = self.shown(result)
        assert any("test_a_passes_on_a_rerun - attempt 1" in line for line in shown)
        assert not any("test_b" in line or "test_c" in line for line in shown)

    @pytest.mark.parametrize(
        "workers", [(), ("-n", "2")], ids=["one process", "two workers"]
    )
    def test_shows_each_failed_attempt_of_a_test_that_passed_only_on_a_rerun(
        self,
        flakes: pytest.Pytester,
        monkeypatch: pytest.MonkeyPatch,
        workers: tuple[str, ...],
    ) -> None:
        monkeypatch.setenv("PYTHONPATH", str(_BACKEND_DIR))
        flakes.makepyfile(test_fails_twice=_FAILS_TWICE)

        result = flakes.runpytest_subprocess(
            "-p", "no:cacheprovider", *workers, "-k", "e_passes"
        )

        assert self.attempts(flakes) == {"e": 3}
        test = "test_fails_twice.py::test_e_passes_on_its_second_rerun"
        a_plum = "FAILED tests/test_plums.py::test_a_plum_is_ripe - assert False"
        result.stdout.fnmatch_lines(
            [
                "*= detect-flakes =*",
                *(
                    line
                    for attempt in (1, 2)
                    for line in (
                        f"| _* {test} - attempt {attempt} failed at call _*",
                        f"| E * no pear, on attempt {attempt}",
                        "| -* Captured stdout call -*",
                        f"| {a_plum}",
                        "| -* Captured log call -*",
                        f"| WARNING * no ladder, on attempt {attempt}",
                        "| -* Captured log teardown -*",
                        "| WARNING * the basket is back",
                    )
                ),
                f"FLAKY {test} - passed only on a rerun",
                _RED,
            ]
        )
        # What was captured goes with its own attempt alone, and no line of it
        # begins as one of the run's own summary.
        assert self.shown(result).count(a_plum) == 2
        assert a_plum not in result.outlines

    def test_shows_a_failed_attempt_by_the_runs_own_options(
        self, flakes: pytest.Pytester
    ) -> None:
        flakes.makepyfile(test_fails_twice=_FAILS_TWICE)
        run = ("-p", "no:cacheprovider", "-k", "e_passes")

        captured_no = flakes.runpytest(*run, "--show-capture=no")
        (flakes.path / "e.attempts").unlink()
        tb_no = flakes.runpytest(*run, "--tb=no")

        shown = "\n".join(self.shown(captured_no))
        assert "AssertionError: no pear, on attempt 1" in shown
        assert "AssertionError: no pear, on attempt 2" in shown
        assert "Captured" not in shown
        assert "no ladder, on attempt 1" not in shown
        assert self.shown(tb_no) == []
        tb_no.stdout.fnmatch_lines(["FLAKY *", _RED])

    def test_keeps_a_run_on_xdist_workers_red_naming_its_tests_on_the_controller(
        self, flakes: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # The run's conftest imports the mode from this backend's tests.
        monkeypatch.setenv("PYTHONPATH", str(_BACKEND_DIR))
        flakes.makepyfile(
            test_store="""
from pytest_rerunfailures import StatusDB


def test_d_a_worker_keeps_its_rerun_store_local(request) -> None:
    # Not the controller's, two calls a test away (detect_flakes.py).
    assert type(request.config.failures_db) is StatusDB
"""
        )

        result = flakes.runpytest_subprocess(
            "-p",
            "no:cacheprovider",
            "-n",
            "2",
            "-k",
            "a_passes or b_fails or d_a_worker",
        )

        assert self.attempts(flakes) == {"a": 2, "b": 3}
        assert result.parseoutcomes() == {"passed": 2, "failed": 1, "rerun": 3}
        assert result.ret == pytest.ExitCode.TESTS_FAILED
        result.stdout.fnmatch_lines(
            [
                "*= detect-flakes =*",
                "FLAKY test_flakes.py::test_a_passes_on_a_rerun - passed only on a rerun",
                "FAILED test_flakes.py::test_b_fails_every_attempt - failed every attempt",
                _RED,
            ]
        )
