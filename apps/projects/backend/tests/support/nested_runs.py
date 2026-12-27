"""An invented tree for the tests that start a pytest of their own on it. It has
the suite's shape: tests in `tests/`, whose conftest registers the list of the
tests that went red, the detect-flakes mode and a selection as this suite's does,
and tests of a package with a pytest table of its own."""

import re
from collections import Counter
from collections.abc import Mapping
from pathlib import Path

import pytest

_BACKEND_DIR = Path(__file__).resolve().parents[2]

_OUTCOME = "PASSED|FAILED|ERROR|RERUN"

_XDIST_VARIABLES = (
    "PYTEST_XDIST_TESTRUNUID",
    "PYTEST_XDIST_WORKER",
    "PYTEST_XDIST_WORKER_COUNT",
)

_SHAPE = {
    "pyproject.toml": """
[tool.pytest.ini_options]
testpaths = ["tests", "packages/invented/tests"]
addopts = "-v"
""",
    "packages/invented/pyproject.toml": """
[tool.pytest.ini_options]
testpaths = ["tests"]
""",
    "tests/conftest.py": """
from tests.support.detect_flakes import DetectFlakes
from tests.support.failed_tests import FailedTests, take_failed_tests_file
from tests.support.select_tests import selected_tests_of


def pytest_configure(config):
    failed_tests_file = take_failed_tests_file()
    if failed_tests_file is not None:
        config.pluginmanager.register(FailedTests(failed_tests_file), "failed_tests")
    config.pluginmanager.register(DetectFlakes(), "detect_flakes")
    selected_tests = selected_tests_of(config)
    if selected_tests is not None:
        config.pluginmanager.register(selected_tests, "selected_tests")
""",
}


def plant(
    folder: Path, monkeypatch: pytest.MonkeyPatch, files: Mapping[str, str]
) -> None:
    """Writes the tree into ``folder``, ``files`` in it, by path. Its conftest
    imports from this backend's tests. A run on it takes none of xdist's
    variables from a worker this test may be on: xdist sets them in a worker
    and in no controller, so a controller would pass for that worker."""
    for variable in _XDIST_VARIABLES:
        monkeypatch.delenv(variable, raising=False)
    monkeypatch.setenv("PYTHONPATH", str(_BACKEND_DIR))
    write(folder, {**_SHAPE, **files})


def write(folder: Path, files: Mapping[str, str]) -> None:
    for name, text in files.items():
        file = folder / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text)


def listed_in(file: Path) -> list[str]:
    """The names a run left in ``file``, a whole line each."""
    text = file.read_text()
    assert text == "" or text.endswith("\n")
    return text.split("\n")[:-1]


def outcomes_of(result: pytest.RunResult) -> Counter[tuple[str, str]]:
    """How often each test had each outcome, from the run's output: on one
    process ``<test> PASSED``, on xdist's workers ``[gw0] [ 50%] PASSED <test>``."""
    outcomes = Counter[tuple[str, str]]()
    for line in result.outlines:
        if on_one := re.match(rf"((?:tests|packages)/.+) ({_OUTCOME}) ", line):
            outcomes[on_one[1], on_one[2]] += 1
        elif on_worker := re.match(rf"\[gw\d+\] \[.+?\] ({_OUTCOME}) (.+?) *$", line):
            outcomes[on_worker[2], on_worker[1]] += 1
    return outcomes
