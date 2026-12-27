"""The two halves CI runs the suite in (tests/support/halves.py): together they are
the whole suite, and no test is in both. On nested runs of an invented tree of the
suite's shape, and, of the build, that it runs both."""

import re
from collections import Counter
from pathlib import Path

import pytest

from tests.support.halves import HALVES
from tests.support.nested_runs import outcomes_of, plant

pytest_plugins = ["pytester"]

_CONFTEST = """
from tests.support.halves import pytest_addoption, pytest_collection_modifyitems
"""

_TESTS = """
import pytest


def test_alone():
    pass


class TestInvented:
    @pytest.mark.parametrize("number", range(20))
    def test_of_a_number(self, number):
        pass

    @pytest.mark.parametrize("text", ["two words", "[x]", "a::b", "a › b"])
    def test_of_a_text(self, text):
        pass
"""


@pytest.mark.parametrize(
    "processes", [[], ["-n", "2"]], ids=["one process", "two workers"]
)
def test_the_two_halves_are_the_whole_suite_and_share_no_test(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch, processes: list[str]
) -> None:
    plant(
        pytester.path,
        monkeypatch,
        {
            "tests/conftest.py": _CONFTEST,
            "tests/test_invented.py": _TESTS,
            "tests/deeper/test_invented_too.py": _TESTS,
            "packages/invented/tests/test_package.py": _TESTS,
        },
    )

    def run(*half: str) -> Counter[tuple[str, str]]:
        return outcomes_of(pytester.runpytest_subprocess(*processes, *half))

    whole = run()
    first, second = (run("--half", half) for half in HALVES)

    assert len(whole) == whole.total() == 3 * 25
    assert first and second
    assert first + second == whole


def test_a_half_there_is_none_of_ends_the_run(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    plant(
        pytester.path,
        monkeypatch,
        {"tests/conftest.py": _CONFTEST, "tests/test_invented.py": _TESTS},
    )

    ended = pytester.runpytest_subprocess("--half", "2/3")

    assert ended.ret == pytest.ExitCode.USAGE_ERROR


def test_the_build_runs_each_half_in_a_job_of_its_own() -> None:
    pipeline = Path(__file__).resolve().parents[4] / "Jenkinsfile"

    jobs = dict(re.findall(r" testBackend\('(.+)', '(.+)'\)", pipeline.read_text()))

    assert sorted(jobs.values()) == list(HALVES)
