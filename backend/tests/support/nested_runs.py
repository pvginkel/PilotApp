"""An invented tree for the tests that start a pytest of their own on it. It has
the suite's shape: tests in `tests/`, whose conftest registers the list of the
tests that went red and the detect-flakes mode as this suite's does, and tests of
a package with a pytest table of its own."""

import re
from collections import Counter
from collections.abc import Mapping
from pathlib import Path

import pytest

_BACKEND_DIR = Path(__file__).resolve().parents[2]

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


def pytest_configure(config):
    failed_tests_file = take_failed_tests_file()
    if failed_tests_file is not None:
        config.pluginmanager.register(FailedTests(failed_tests_file), "failed_tests")
    config.pluginmanager.register(DetectFlakes(), "detect_flakes")
""",
}


def plant(
    folder: Path, monkeypatch: pytest.MonkeyPatch, files: Mapping[str, str]
) -> None:
    """Writes the tree into ``folder``, ``files`` in it, by path. Its conftest
    imports from this backend's tests."""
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
    """How often each test had each outcome, from the run's output."""
    lines = (
        re.match(r"((?:tests|packages)/.+) (PASSED|FAILED|ERROR|RERUN) ", line)
        for line in result.outlines
    )
    return Counter((line[1], line[2]) for line in lines if line)
