"""The list of the tests that went red, the backend's side
(frontend/tests/support/listed-tests.ts). The run loop's driver names a file in
``DEV_FAILED_TESTS`` on a gate's ``kc project test``, and a run that completes
adds each test that went red in it to that file, one name a line: a test that
passed only on a rerun too. A name is the node id as the whole suite prints it,
with the backend's folder from the repository's root before it, since one list
may hold the tests of every suite of every app. The run adds nothing where none
went red, and leaves the file there. A run that broke leaves the file as
it found it, none where there was none, since what it could list is less than
what is red. The driver measures a red gate on the listed tests alone
(rerun_tests.py), and by full runs where it has no list.

Every statement of one ``kc project test`` is given the same file, so a run
adds its lines to what another wrote.
"""

import os
from collections.abc import Iterable
from pathlib import Path

import pytest

FAILED_TESTS_VARIABLE = "DEV_FAILED_TESTS"

# The app's folder, from the repository's root, and the backend's in it: what each
# of the backend's names in a list begins with.
APP = "apps/projects/"
BACKEND = f"{APP}backend/"

# How a run ends that ran every test it had to, by pytest's own exit code. Any
# other is a run that broke: 2 where a file does not collect on one process.
_COMPLETED = (
    pytest.ExitCode.OK,
    pytest.ExitCode.TESTS_FAILED,
    pytest.ExitCode.NO_TESTS_COLLECTED,
)


def take_failed_tests_file() -> Path | None:
    """The file this run lists its reds in, or None where none is asked for.
    The variable leaves the environment with the read, so that no pytest a
    test starts, whose tests fail on purpose, lists them as this run's."""
    file = os.environ.pop(FAILED_TESTS_VARIABLE, None)
    return Path(file) if file else None


def add_failed_tests(file: Path, names: Iterable[str]) -> None:
    """Add the lines of ``names`` to ``file``, which is there afterwards, with
    no name too."""
    with file.open("a") as lines:
        lines.write("".join(f"{name}\n" for name in names))


class FailedTests:
    """Lists the run's reds in ``file``: a plugin of the run's one process, or
    of xdist's controller, which hears its workers' reports."""

    def __init__(self, file: Path) -> None:
        self._file = file
        self._broke = False
        # By node id, in the order the reports came.
        self._red: dict[str, None] = {}

    def pytest_collectreport(self, report: pytest.CollectReport) -> None:
        # On xdist's workers the rest of the run goes on past a file that does
        # not collect and ends as any red run does, so its exit code does not
        # tell.
        if report.failed:
            self._broke = True

    def pytest_internalerror(self) -> None:
        # A worker's, past which the other workers go on.
        self._broke = True

    def pytest_keyboard_interrupt(self) -> None:
        # A pytest.exit() too, whose exit code is the caller's to choose.
        self._broke = True

    def pytest_runtest_logreport(self, report: pytest.TestReport) -> None:
        if report.failed or report.outcome == "rerun":
            self._red[report.nodeid] = None

    def pytest_sessionfinish(self, exitstatus: int) -> None:
        if not self._broke and exitstatus in _COMPLETED:
            add_failed_tests(self._file, (f"{BACKEND}{test}" for test in self._red))
