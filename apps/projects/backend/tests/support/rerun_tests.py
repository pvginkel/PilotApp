"""The run of a list of tests alone, ``python -m tests.support.rerun_tests``,
the backend's side (frontend/tests/support/listed-tests.ts). The backend's
``test:`` statement (.kubecoder/project.yaml) is this run where
``DEV_RERUN_TESTS`` names a file of tests, one name a line, as failed_tests.py
lists them. The run loop's driver sets it to measure a red gate: is the red the
phase's, or older?

The run is on one process, so it takes no test suite lock, and executes each
listed test REPEATS times and no other. No test is rerun, so that no red is
hidden: the detect-flakes mode stays off. It lists its own reds as any run
does, a repeat under the test's own name.

The backend's names are those that begin with its folder. One that the tree does
not have is skipped and named in the output, since the driver runs the same list
on the commit before the phase. A name under another folder of an app's, or under
that of the root's own suite, is another suite's, and is skipped without a word.
Any other is no suite's, and is named too: passed over in silence, it would make a
green run of nothing. With nothing left to execute, the run passes.
"""

import os
import re
import sys
from collections.abc import Iterable
from pathlib import Path
from typing import Any

import pytest

from tests.support.failed_tests import (
    BACKEND,
    FailedTests,
    add_failed_tests,
    take_failed_tests_file,
)

RERUN_TESTS_VARIABLE = "DEV_RERUN_TESTS"

# How many times each listed test runs. listed-tests.ts's REPEATS.
REPEATS = 5


def lines_of(file: Path) -> list[str]:
    """The lines of one of the driver's files, a name or a path each."""
    return [line for line in file.read_text().split("\n") if line]


def is_under_a_suites_folder(name: str) -> bool:
    """Whether ``name`` begins with a folder that a suite is in: an app's, or that
    of the root's own suite."""
    return re.match(r"(?:apps/[^/]+|scripts/tests)/", name) is not None


class ListedTests:
    """Keeps the backend's tests of a list's ``names`` of the collected ones, and
    says which of them the tree does not have, and which names are no suite's."""

    def __init__(self, names: Iterable[str]) -> None:
        listed = list(dict.fromkeys(names))
        # By node id.
        self._names = [
            name.removeprefix(BACKEND) for name in listed if name.startswith(BACKEND)
        ]
        self._of_no_suite = [
            name for name in listed if not is_under_a_suites_folder(name)
        ]
        self._found: set[str] = set()

    def pytest_collection_modifyitems(
        self, config: pytest.Config, items: list[pytest.Item]
    ) -> None:
        others = [item for item in items if item.nodeid not in self._names]
        items[:] = [item for item in items if item.nodeid in self._names]
        self._found = {item.nodeid for item in items}
        config.hook.pytest_deselected(items=others)

    def pytest_terminal_summary(self, terminalreporter: Any) -> None:
        terminalreporter.write_sep("=", "listed tests")
        for line in self.summary():
            terminalreporter.write_line(line)

    def files(self) -> list[str]:
        """The listed tests' files that the tree has, each once."""
        files = dict.fromkeys(name.partition("::")[0] for name in self._names)
        return [file for file in files if Path(file).is_file()]

    def summary(self) -> list[str]:
        gone = [name for name in self._names if name not in self._found]
        return [
            *(f"SKIPPED {BACKEND}{name} - not in this tree" for name in gone),
            *(
                f"SKIPPED {name} - under no suite's folder"
                for name in self._of_no_suite
            ),
            f"🔂 {len(self._found)} of the backend's {len(self._names)} listed tests "
            f"ran, {REPEATS} times each and never rerun.",
        ]


def main() -> int:
    # Both leave the environment before a test can start a pytest of its own.
    list_file = Path(os.environ.pop(RERUN_TESTS_VARIABLE))
    failed_tests_file = take_failed_tests_file()

    listed = ListedTests(lines_of(list_file))
    files = listed.files()
    if not files:
        # A pytest given no file would run the whole suite.
        print("\n".join(listed.summary()))
        if failed_tests_file:
            add_failed_tests(failed_tests_file, [])
        return 0

    plugins: list[object] = [listed]
    if failed_tests_file:
        plugins.append(FailedTests(failed_tests_file))
    ended = pytest.main(
        [
            # The suite's own settings and root, and so its names, where every
            # file is one of a package in packages/, which has a pytest table
            # of its own.
            *("-c", "pyproject.toml"),
            # The detect-flakes mode, which tests/conftest.py registers.
            *("-p", "no:detect_flakes"),
            # Each file as often as its tests run: every repeat is collected
            # afresh, so it has the test's own name, where a parameter would
            # change it.
            "--keep-duplicates",
            *(file for file in files for _ in range(REPEATS)),
        ],
        plugins=plugins,
    )
    return 0 if ended == pytest.ExitCode.NO_TESTS_COLLECTED else int(ended)


if __name__ == "__main__":
    sys.exit(main())
