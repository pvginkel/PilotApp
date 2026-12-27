"""The two variables of a red gate's measurement, the backend's side: a run
lists the tests that went red in it (tests/support/failed_tests.py), and a run
of such a list executes its tests alone (tests/support/rerun_tests.py).

Each is pinned on nested runs of an invented tree, which has the suite's shape:
tests in `tests/`, whose conftest registers the list and the detect-flakes mode
as this suite's does, and tests of a package with a pytest table of its own."""

import os
import sys
from collections.abc import Callable, Iterable
from pathlib import Path

import pytest

from tests import conftest
from tests.support.failed_tests import FAILED_TESTS_VARIABLE
from tests.support.nested_runs import listed_in, outcomes_of, plant
from tests.support.rerun_tests import REPEATS, RERUN_TESTS_VARIABLE

pytest_plugins = ["pytester"]

_REDS = """
from pathlib import Path

import pytest


@pytest.fixture
def broken():
    raise RuntimeError("The fixture is broken")


@pytest.fixture
def broken_teardown():
    yield
    raise RuntimeError("The teardown is broken")


def test_fails():
    assert False


def test_fails_too():
    assert False


def test_passes_after_its_first_attempt():
    file = Path(__file__).with_suffix(".attempted")
    attempted = file.exists()
    file.touch()
    assert attempted


def test_errors(broken):
    pass


class TestInvented:
    def test_errors_at_its_end(self, broken_teardown):
        pass

    @pytest.mark.parametrize(
        "text", ["two words", "[x]", "a::b", "^.*(a|b)+$", "a › b", "one\\ntwo"]
    )
    def test_fails_on(self, text):
        assert not text
"""

_GREENS = f"""
import os


def test_passes():
    pass


def test_the_variables_are_gone():
    assert "{FAILED_TESTS_VARIABLE}" not in os.environ
    assert "{RERUN_TESTS_VARIABLE}" not in os.environ
"""

_PACKAGE = """
def test_fails():
    assert False


def test_passes():
    pass
"""

# Its exit code is that of a run with a red test.
_STOP = """
import pytest


def test_stops():
    pytest.exit("The server is down", returncode=1)
"""

# One of the two workers breaks once its last test has passed.
_WORKER_BREAKS = """
import time
from pathlib import Path

FIRST_IS_DOWN = Path("first-is-down")

worker = None
lasts = []


def pytest_configure(config):
    global worker
    # Not by the environment, which names this suite's own worker in the
    # nested run's controller too.
    worker = getattr(config, "workerinput", {}).get("workerid")


def pytest_testnodedown(node):
    # On the controller.
    if node.gateway.id == "gw0":
        FIRST_IS_DOWN.touch()


def pytest_runtest_protocol(nextitem):
    lasts.append(nextitem is None)


def pytest_runtest_logfinish():
    if worker == "gw1" and lasts[-1]:
        # Once the controller has seen the other worker end: while that one
        # still runs, xdist fails on a broken worker by an error of its own.
        deadline = time.monotonic() + 30
        while not FIRST_IS_DOWN.exists() and time.monotonic() < deadline:
            time.sleep(0.01)
        raise RuntimeError("The worker broke")
"""


def _in_list(names: Iterable[str]) -> list[str]:
    """These names of the backend's as a list has them."""
    return [f"apps/projects/backend/{name}" for name in names]


# The names as the whole suite prints them.
_FLAKY = "tests/test_reds.py::test_passes_after_its_first_attempt"
_ERRORS = "tests/test_reds.py::test_errors"
_ERRORS_AT_ITS_END = "tests/test_reds.py::TestInvented::test_errors_at_its_end"
_FAILS_ON = "tests/test_reds.py::TestInvented::test_fails_on"
_PACKAGES = "packages/invented/tests/test_package.py::test_fails"
_FAIL = [
    "tests/test_reds.py::test_fails",
    f"{_FAILS_ON}[two words]",
    f"{_FAILS_ON}[[x]]",
    f"{_FAILS_ON}[a::b]",
    f"{_FAILS_ON}[^.*(a|b)+$]",
    f"{_FAILS_ON}[a \\u203a b]",
    f"{_FAILS_ON}[one\\ntwo]",
    _PACKAGES,
]
_REDS_BUT_ONE = [*_FAIL, _FLAKY, _ERRORS, _ERRORS_AT_ITS_END]
_ALL_REDS = [*_REDS_BUT_ONE, "tests/test_reds.py::test_fails_too"]

_PASSES = "tests/test_greens.py::test_passes"

_PLAYWRIGHTS = (
    "apps/projects/frontend/tests/shell/ask.spec.ts › Asking › shows a.py::test_b"
)
_UNIT_TESTS = (
    "apps/projects/frontend/src/lib/links.test.ts > Links in text > shows a.py::test_b"
)
# Another app's, and the root's, of a test that this one has too.
_ANOTHER_APPS = f"apps/core/backend/{_PASSES}"
_ROOTS = f"scripts/{_PASSES}"
_OTHER_SUITES = [_PLAYWRIGHTS, _UNIT_TESTS, _ANOTHER_APPS, _ROOTS]

# On the run's one process, and on xdist's workers.
_PROCESSES = pytest.mark.parametrize(
    "processes", [[], ["-n", "2"]], ids=["one process", "two workers"]
)


@pytest.fixture
def tree(pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch) -> Path:
    plant(
        pytester.path,
        monkeypatch,
        {
            "tests/test_reds.py": _REDS,
            "tests/test_greens.py": _GREENS,
            "packages/invented/tests/test_package.py": _PACKAGE,
        },
    )
    return pytester.path


@pytest.fixture
def failed_tests(tree: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The file the nested runs list their reds in, not there yet."""
    file = tree / "failed-tests.txt"
    monkeypatch.setenv(FAILED_TESTS_VARIABLE, str(file))
    return file


class TestFailedTests:
    @_PROCESSES
    def test_lists_each_red_once_beside_what_another_statement_wrote(
        self, pytester: pytest.Pytester, failed_tests: Path, processes: list[str]
    ) -> None:
        failed_tests.write_text(f"{_PLAYWRIGHTS}\n")

        result = pytester.runpytest_subprocess(*processes)

        assert result.ret == pytest.ExitCode.TESTS_FAILED
        first, *listed = listed_in(failed_tests)
        assert first == _PLAYWRIGHTS
        assert sorted(listed) == sorted(_in_list(_ALL_REDS))
        # The flaky one is listed as one that passed only on a rerun.
        result.stdout.fnmatch_lines([f"FLAKY {_FLAKY} - passed only on a rerun"])

    @_PROCESSES
    def test_leaves_an_empty_file_where_none_went_red(
        self, pytester: pytest.Pytester, failed_tests: Path, processes: list[str]
    ) -> None:
        result = pytester.runpytest_subprocess(*processes, "tests/test_greens.py")

        result.assert_outcomes(passed=2)
        assert result.ret == pytest.ExitCode.OK
        assert listed_in(failed_tests) == []

    @pytest.mark.parametrize(
        ("args", "breaks", "ended"),
        [
            pytest.param(
                [],
                {"tests/test_broken.py": "import no_such_module\n"},
                pytest.ExitCode.INTERRUPTED,
                id="a file that does not collect, one process",
            ),
            # The rest ran, and the run ended as any red run does.
            pytest.param(
                ["-n", "2"],
                {"tests/test_broken.py": "import no_such_module\n"},
                pytest.ExitCode.TESTS_FAILED,
                id="a file that does not collect, two workers",
            ),
            pytest.param(
                [],
                {"tests/test_a_stop.py": _STOP},
                pytest.ExitCode.TESTS_FAILED,
                id="a run stopped by a test",
            ),
            # The tests passed on the other worker, and on this one.
            pytest.param(
                ["-n", "2", "tests/test_greens.py"],
                {"conftest.py": _WORKER_BREAKS},
                pytest.ExitCode.OK,
                id="a worker that broke",
            ),
            pytest.param(
                ["tests/test_gone.py"],
                {},
                pytest.ExitCode.USAGE_ERROR,
                id="a file that is not there",
            ),
        ],
    )
    def test_leaves_no_file_where_the_run_broke(
        self,
        pytester: pytest.Pytester,
        tree: Path,
        failed_tests: Path,
        args: list[str],
        breaks: dict[str, str],
        ended: pytest.ExitCode,
    ) -> None:
        for name, text in breaks.items():
            (tree / name).write_text(text)

        result = pytester.runpytest_subprocess(*args)

        assert result.ret == ended
        assert not failed_tests.exists()

    def test_the_suites_conftest_takes_the_variable_out_of_the_environment(
        self, pytester: pytest.Pytester, failed_tests: Path
    ) -> None:
        config = pytester.parseconfig()

        conftest.pytest_configure(config)

        assert config.pluginmanager.has_plugin("failed_tests")
        assert FAILED_TESTS_VARIABLE not in os.environ


class TestRerunTests:
    @pytest.fixture
    def rerun(
        self,
        pytester: pytest.Pytester,
        failed_tests: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> Callable[[Iterable[str]], pytest.RunResult]:
        """Runs a list of tests, as the backend's `test:` statement does."""

        def run(names: Iterable[str]) -> pytest.RunResult:
            file = pytester.path / "rerun-tests.txt"
            file.write_text("".join(f"{name}\n" for name in names))
            monkeypatch.setenv(RERUN_TESTS_VARIABLE, str(file))
            return pytester.run(sys.executable, "-m", "tests.support.rerun_tests")

        return run

    def test_runs_the_listed_tests_alone_five_times_each_and_reruns_none(
        self,
        rerun: Callable[[Iterable[str]], pytest.RunResult],
        failed_tests: Path,
    ) -> None:
        variables_gone = "tests/test_greens.py::test_the_variables_are_gone"

        result = rerun(_in_list([*_REDS_BUT_ONE, variables_gone]))

        assert result.ret == pytest.ExitCode.TESTS_FAILED
        assert outcomes_of(result) == {
            **{(name, "FAILED"): REPEATS for name in _FAIL},
            (_FLAKY, "FAILED"): 1,
            (_FLAKY, "PASSED"): REPEATS - 1,
            (_ERRORS, "ERROR"): REPEATS,
            # Each repeat passes, and then its teardown fails.
            (_ERRORS_AT_ITS_END, "PASSED"): REPEATS,
            (_ERRORS_AT_ITS_END, "ERROR"): REPEATS,
            (variables_gone, "PASSED"): REPEATS,
        }
        assert sorted(listed_in(failed_tests)) == sorted(_in_list(_REDS_BUT_ONE))

    def test_takes_the_very_list_that_a_run_left(
        self,
        pytester: pytest.Pytester,
        rerun: Callable[[Iterable[str]], pytest.RunResult],
        failed_tests: Path,
    ) -> None:
        pytester.runpytest_subprocess()
        listed = listed_in(failed_tests)
        failed_tests.unlink()

        result = rerun(listed)

        assert {test for test, _ in outcomes_of(result)} == set(_ALL_REDS)
        # The flaky one passes from its second attempt on, which was the run's.
        assert set(listed) - set(listed_in(failed_tests)) == set(_in_list([_FLAKY]))

    def test_a_packages_test_alone_keeps_the_name_the_whole_suite_gives_it(
        self,
        rerun: Callable[[Iterable[str]], pytest.RunResult],
        failed_tests: Path,
    ) -> None:
        result = rerun(_in_list([_PACKAGES]))

        assert result.ret == pytest.ExitCode.TESTS_FAILED
        assert outcomes_of(result) == {(_PACKAGES, "FAILED"): REPEATS}
        assert listed_in(failed_tests) == _in_list([_PACKAGES])

    def test_skips_and_names_what_the_tree_does_not_have_and_what_no_suite_has(
        self,
        rerun: Callable[[Iterable[str]], pytest.RunResult],
        failed_tests: Path,
    ) -> None:
        gone = _in_list(
            [
                "tests/test_greens.py::test_gone",
                f"{_FAILS_ON}[gone]",
                "tests/test_gone.py::test_passes",
            ]
        )
        # One as the suite prints it, which a list does not have, one with half a
        # folder, and one beside the root's suite.
        of_no_suite = [_FLAKY, f"backend/{_PASSES}", "scripts/test_a.py::test_passes"]

        result = rerun(
            [gone[0], *_in_list([_PASSES]), *of_no_suite, *gone[1:], *_OTHER_SUITES]
        )

        assert result.ret == pytest.ExitCode.OK
        assert outcomes_of(result) == {(_PASSES, "PASSED"): REPEATS}
        assert listed_in(failed_tests) == []
        assert [line for line in result.outlines if line.startswith("SKIPPED")] == [
            *(f"SKIPPED {name} - not in this tree" for name in gone),
            *(f"SKIPPED {name} - under no suite's folder" for name in of_no_suite),
        ]
        for name in _OTHER_SUITES:
            assert name not in result.stdout.str()

    @pytest.mark.parametrize(
        "name",
        [
            *_in_list(
                ["tests/test_greens.py::test_gone", "tests/test_gone.py::test_a"]
            ),
            *_OTHER_SUITES,
            _PASSES,
        ],
        ids=[
            "no such test",
            "no such file",
            "Playwright's",
            "the unit suite's",
            "another app's",
            "the root's",
            "no suite's",
        ],
    )
    def test_passes_with_nothing_left_to_execute(
        self,
        rerun: Callable[[Iterable[str]], pytest.RunResult],
        failed_tests: Path,
        name: str,
    ) -> None:
        result = rerun([name])

        assert result.ret == pytest.ExitCode.OK
        assert outcomes_of(result) == {}
        assert listed_in(failed_tests) == []
