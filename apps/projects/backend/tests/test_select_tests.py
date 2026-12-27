"""The selection a gate runs in place of the suite
(tests/support/select_tests.py): which test files rest on a path, on an invented
tree; what a run of a selection executes, lists and says, on nested runs of one,
for a change of the app's, of the repository's own and of another app's; and, on
the suite's own tree, that the fixed set and the tests on the repository's own
files are there and that the paths a move would cut off in silence still select
their tests."""

import ast
import sys
from collections.abc import Callable, Iterable
from pathlib import Path

import pytest

from tests.support.failed_tests import FAILED_TESTS_VARIABLE
from tests.support.nested_runs import listed_in, outcomes_of, plant, write
from tests.support.select_tests import (
    CHANGED_FILES_VARIABLE,
    FIXED_SET,
    IMPORTERS_LIMIT,
    NAMED_TESTS_VARIABLE,
    NOT_IN_FIXED_SET,
    ON_THE_REPOSITORY,
    Selection,
    TestTree,
)

pytest_plugins = ["pytester"]

_BACKEND_DIR = Path(__file__).resolve().parent.parent

_READS_BY_ITS_FOLDER = """
from pathlib import Path

FILE = Path(__file__).parents[2] / "dashboard-states" / "states.json"
"""

# The map reads no more of the app than the modules that name a data file, so the
# others are not here: a module that is gone selects what it did.
_TREE = {
    "tests/test_startup.py": "",
    "tests/test_cli.py": "",
    "tests/services/test_relay_held.py": "",
    "tests/services/test_price_service.py": "",
    "tests/services/job/conftest.py": "",
    "tests/services/job/test_job_service.py": "",
    "tests/services/job/retried/test_attempts.py": "",
    "tests/services/samples/test_sample_record_save.py": "",
    "tests/dashboard/test_state.py": "",
    "tests/dashboard/test_words.py": "",
    "tests/dashboard/test_states.py": _READS_BY_ITS_FOLDER,
    "tests/pilot_mcp/test_main.py": "",
    "tests/pilot_mcp/server/surface.py": "from tests.pilot_mcp.server import fields",
    "tests/pilot_mcp/server/test_server.py": (
        "from tests.pilot_mcp.server.surface import SURFACE"
    ),
    "tests/tools/test_timing_parts.py": "",
    "tests/migrations/test_0075_a_number.py": "",
    "tests/collector/walk/test_walk.py": "",
    "tests/api/test_items.py": "from app.schemas.items import ItemSchema",
    "tests/api/test_links.py": "from app.schemas import items, links",
    "tests/api/test_views.py": "from tests.support.views import VIEWS",
    "tests/support/views.py": """
from pathlib import Path

VIEWS = (Path(__file__).parents[1] / "fixtures/views.json").read_text()
""",
    "app/services/price_service.py": 'FILE = Path(__file__).parents[1] / "prices.csv"',
    "scripts/wait-for-services.py": 'PROGRAM = "wait-for-services.py"',
    "tests/test_readiness.py": 'SCRIPT = "scripts/wait-for-services.py"',
    "packages/invented/tests/test_package.py": "",
}

_JOB = [
    "tests/services/job/retried/test_attempts.py",
    "tests/services/job/test_job_service.py",
]


class TestTestTree:
    @pytest.mark.parametrize(
        ("path", "tests"),
        [
            pytest.param(
                "apps/projects/backend/app/services/job_service.py",
                _JOB,
                id="a folder's name that the module's begins with",
            ),
            pytest.param(
                "apps/projects/backend/app/dashboard/words_view.py",
                ["tests/dashboard/test_words.py"],
                id="a file's name that the module's begins with",
            ),
            pytest.param(
                "apps/projects/backend/app/services/relay.py",
                ["tests/services/test_relay_held.py"],
                id="a file's name that begins with the module's",
            ),
            pytest.param(
                "apps/projects/backend/app/services/sample_record.py",
                ["tests/services/samples/test_sample_record_save.py"],
                id="a file's name that begins with the module's, in a folder of "
                "another name",
            ),
            pytest.param(
                "apps/projects/backend/app/services/sample_record_save_all.py",
                ["tests/services/samples/test_sample_record_save.py"],
                id="a file's name that the module's begins with, in a folder of "
                "another name",
            ),
            pytest.param(
                "apps/projects/backend/app/dashboard/statements.py",
                [],
                id="a name that begins with a part of a word",
            ),
            pytest.param(
                "apps/projects/backend/app/startup.py",
                ["tests/test_startup.py"],
                id="a module at the app's root",
            ),
            pytest.param(
                "apps/projects/backend/app/words.py",
                [],
                id="a module at the app's root that a package has one of the name of",
            ),
            pytest.param(
                "apps/projects/backend/pilot_mcp/__main__.py",
                ["tests/pilot_mcp/test_main.py"],
                id="a package beside the app",
            ),
            pytest.param(
                "apps/projects/backend/tools/timing/parts.py",
                ["tests/tools/test_timing_parts.py"],
                id="a folder that tests/ does not have",
            ),
            pytest.param(
                "apps/projects/backend/alembic/versions/0076_another_number.py",
                ["tests/migrations/test_0075_a_number.py"],
                id="a migration",
            ),
            pytest.param(
                "apps/projects/backend/packages/invented/src/invented/reader.py",
                ["packages/invented/tests/test_package.py"],
                id="a package's source",
            ),
            pytest.param(
                "apps/projects/collector/src/pilot_collector/walk.py",
                ["tests/collector/walk/test_walk.py"],
                id="the collector's source",
            ),
            pytest.param(
                "apps/projects/backend/app/schemas/items.py",
                ["tests/api/test_items.py", "tests/api/test_links.py"],
                id="a module without a test of its name",
            ),
            pytest.param(
                "apps/projects/backend/app/schemas/links.py",
                ["tests/api/test_links.py"],
                id="a module imported from its package",
            ),
            pytest.param(
                "apps/projects/backend/tests/support/views.py",
                ["tests/api/test_views.py"],
                id="a test helper",
            ),
            pytest.param(
                "apps/projects/backend/tests/pilot_mcp/server/fields.py",
                ["tests/pilot_mcp/server/test_server.py"],
                id="a test helper that only a helper imports",
            ),
            pytest.param(
                "apps/projects/backend/dashboard-states/states.json",
                ["tests/dashboard/test_states.py"],
                id="a file that a test reads",
            ),
            pytest.param(
                "apps/projects/backend/app/prices.csv",
                ["tests/services/test_price_service.py"],
                id="a file that a module reads",
            ),
            pytest.param(
                "apps/projects/backend/tests/fixtures/views.json",
                ["tests/api/test_views.py"],
                id="a file that a test helper reads",
            ),
            pytest.param(
                "apps/projects/backend/scripts/wait-for-services.py",
                ["tests/test_readiness.py"],
                id="a script that a test runs",
            ),
            pytest.param(
                "apps/projects/backend/other-states/fixtures/other.json",
                [],
                id="a file that nothing reads",
            ),
            pytest.param(
                "apps/projects/backend/tests/services/job/conftest.py",
                _JOB,
                id="a folder's conftest",
            ),
            pytest.param(
                "apps/projects/backend/tests/conftest.py",
                [],
                id="the conftest of the whole suite",
            ),
            pytest.param(
                "apps/projects/frontend/src/startup.tsx",
                [],
                id="a file beside the backend",
            ),
        ],
    )
    def test_finds_the_tests_that_rest_on(
        self, tmp_path: Path, path: str, tests: list[str]
    ) -> None:
        write(tmp_path, _TREE)

        _, files = TestTree(tmp_path).resting_on(path)

        assert sorted(files) == tests

    def test_a_module_that_more_than_a_few_import_selects_nothing_by_itself(
        self, tmp_path: Path
    ) -> None:
        importers = [f"tests/api/test_{n:02}.py" for n in range(IMPORTERS_LIMIT)]
        write(tmp_path, dict.fromkeys(importers, "import app.schemas.items"))
        path = "apps/projects/backend/app/schemas/items.py"

        assert sorted(TestTree(tmp_path).resting_on(path)[1]) == importers

        write(tmp_path, {"tests/api/test_one_more.py": "import app.schemas.items"})

        assert TestTree(tmp_path).resting_on(path)[1] == set()


_FIXED = f"""
import os


def test_passes():
    pass


def test_the_variables_are_gone():
    assert "{CHANGED_FILES_VARIABLE}" not in os.environ
    assert "{NAMED_TESTS_VARIABLE}" not in os.environ
"""

_CHANGED = """
from pathlib import Path


def test_fails():
    assert False


def test_passes_after_its_first_attempt():
    file = Path(__file__).with_suffix(".attempted")
    attempted = file.exists()
    file.touch()
    assert attempted
"""

_PASSES = """
def test_passes():
    pass
"""

_NAMED = """
import pytest


class TestNamed:
    def test_one(self):
        pass

    @pytest.mark.parametrize("text", ["a", "b"])
    def test_two(self, text):
        pass


class TestNamedToo:
    @pytest.mark.parametrize("text", ["a", "b"])
    def test_one(self, text):
        pass

    @pytest.mark.parametrize("text", ["a", "b"])
    def test_one_more(self, text):
        pass
"""

_FAILS = """
def test_fails():
    assert False
"""

_NAMED_FILE = "tests/engine/test_named.py"
_PLAYWRIGHTS = "tests/shell/ask.spec.ts › Asking › shows a.py::test_b"
_UNIT_TESTS = "src/lib/links.test.ts > Links in text > shows a.py::test_b"
_OTHER_SUITES = [
    _PLAYWRIGHTS,
    _UNIT_TESTS,
    f"apps/projects/frontend/{_PLAYWRIGHTS}",
    f"apps/projects/frontend/{_UNIT_TESTS}",
    # Another app's, of tests that this one has too.
    f"apps/core/backend/{_NAMED_FILE}",
    f"apps/core/backend/{_NAMED_FILE}::TestNamedToo::test_one_more[a]",
]

# Another app's changes, of which this one has the like.
_ANOTHER_APPS = [
    "apps/core/backend/app/services/job_service.py",
    "apps/core/backend/tests/test_halves.py",
    "apps/core/docs/ui.md",
]

# What a change of the app's would run.
_OF_NO_CHANGE = {
    "tests/models/test_models.py": _FAILS,
    "tests/test_fixed.py": _FAILS,
    "tests/test_halves.py": _FAILS,
    "tests/services/job/test_job_service.py": _FAILS,
}


@pytest.fixture
def failed_tests(pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The file the nested runs list their reds in, not there yet."""
    file = pytester.path / "failed-tests.txt"
    monkeypatch.setenv(FAILED_TESTS_VARIABLE, str(file))
    return file


@pytest.fixture
def select(
    pytester: pytest.Pytester, failed_tests: Path, monkeypatch: pytest.MonkeyPatch
) -> Callable[[Iterable[str], Iterable[str]], pytest.RunResult]:
    """Runs a selection, as the backend's `test:` statement does, on two of
    xdist's workers for its eight."""

    def run(changed: Iterable[str], named: Iterable[str]) -> pytest.RunResult:
        for variable, lines in (
            (CHANGED_FILES_VARIABLE, changed),
            (NAMED_TESTS_VARIABLE, named),
        ):
            file = pytester.path / f"{variable}.txt"
            file.write_text("".join(f"{line}\n" for line in lines))
            monkeypatch.setenv(variable, str(file))
        return pytester.run(sys.executable, "-m", "tests.support.select_tests", "2")

    return run


class TestSelection:
    def test_runs_what_each_part_selects_and_nothing_else(
        self,
        pytester: pytest.Pytester,
        monkeypatch: pytest.MonkeyPatch,
        select: Callable[[Iterable[str], Iterable[str]], pytest.RunResult],
        failed_tests: Path,
    ) -> None:
        plant(
            pytester.path,
            monkeypatch,
            {
                "tests/test_fixed.py": _FIXED,
                "tests/models/test_models.py": _PASSES,
                "tests/test_startup.py": _FAILS,
                "tests/api/test_changed.py": _CHANGED,
                "tests/services/job/test_job_service.py": _PASSES,
                "tests/dashboard/test_states.py": _READS_BY_ITS_FOLDER + _PASSES,
                _NAMED_FILE: _NAMED,
                "tests/engine/test_named_whole.py": _PASSES,
                "tests/engine/test_not_selected.py": _FAILS,
                "packages/invented/tests/test_package.py": _FAILS,
            },
        )

        result = select(
            [
                "apps/projects/backend/app/api/lone.py",
                "apps/projects/backend/app/services/job_service.py",
                "apps/projects/backend/dashboard-states/states.json",
                "apps/projects/backend/packages/invented/src/invented/reader.py",
                "apps/projects/backend/tests/api/test_changed.py",
                "apps/projects/backend/tests/api/test_gone.py",
                "apps/projects/backend/tests/models/test_models.py",
                "apps/projects/frontend/src/lone.tsx",
            ],
            [
                # In either form: as the suite prints a test, and as a list has it.
                "apps/projects/backend/tests/engine/test_named_whole.py",
                f"{_NAMED_FILE}::TestNamed",
                f"apps/projects/backend/{_NAMED_FILE}::TestNamedToo::test_one",
                f"{_NAMED_FILE}::TestNamedToo::test_one_more[b]",
                f"{_NAMED_FILE}::TestNamed::test_gone",
                "apps/projects/backend/tests/engine/test_gone.py::test_one",
                *_OTHER_SUITES,
            ],
        )

        assert result.ret == pytest.ExitCode.TESTS_FAILED
        fails = "tests/api/test_changed.py::test_fails"
        flaky = "tests/api/test_changed.py::test_passes_after_its_first_attempt"
        packages = "packages/invented/tests/test_package.py::test_fails"
        passes = [
            "tests/test_fixed.py::test_passes",
            "tests/test_fixed.py::test_the_variables_are_gone",
            "tests/models/test_models.py::test_passes",
            "tests/services/job/test_job_service.py::test_passes",
            "tests/dashboard/test_states.py::test_passes",
            "tests/engine/test_named_whole.py::test_passes",
            f"{_NAMED_FILE}::TestNamed::test_one",
            f"{_NAMED_FILE}::TestNamed::test_two[a]",
            f"{_NAMED_FILE}::TestNamed::test_two[b]",
            f"{_NAMED_FILE}::TestNamedToo::test_one[a]",
            f"{_NAMED_FILE}::TestNamedToo::test_one[b]",
            f"{_NAMED_FILE}::TestNamedToo::test_one_more[b]",
        ]
        # In the detect-flakes mode, which reruns a failing test twice.
        assert outcomes_of(result) == {
            **{(name, "PASSED"): 1 for name in [*passes, flaky]},
            (flaky, "RERUN"): 1,
            **{(name, "RERUN"): 2 for name in [fails, packages]},
            **{(name, "FAILED"): 1 for name in [fails, packages]},
        }
        assert sorted(listed_in(failed_tests)) == [
            f"apps/projects/backend/{name}" for name in [packages, fails, flaky]
        ]
        said = [
            line
            for line in result.outlines
            if line.startswith(("NOT FOUND", "NO TESTS", "🎯"))
        ]
        assert said == [
            "NOT FOUND apps/projects/backend/tests/api/test_gone.py - a changed test file, not in "
            "this tree",
            f"NOT FOUND {_NAMED_FILE}::TestNamed::test_gone - a named test, not in "
            "this tree",
            "NOT FOUND apps/projects/backend/tests/engine/test_gone.py::test_one - a "
            "named test, not in this tree",
            "NO TESTS apps/projects/backend/app/api/lone.py - a changed file that selects none by "
            "itself",
            # The models' test is a changed one and one of the fixed set.
            "🎯 15 of the backend's tests selected: changed test files 3, changed "
            "modules 2, other changed files 1, named tests 7, fixed set 3, the "
            "repository's own files 0.",
        ]

    def test_a_green_run_has_its_counts_in_the_last_lines(
        self,
        pytester: pytest.Pytester,
        monkeypatch: pytest.MonkeyPatch,
        select: Callable[[Iterable[str], Iterable[str]], pytest.RunResult],
        failed_tests: Path,
    ) -> None:
        plant(pytester.path, monkeypatch, {"tests/test_fixed.py": _FIXED})

        result = select(["apps/projects/backend/app/api/lone.py"], [])

        assert result.ret == pytest.ExitCode.OK
        assert listed_in(failed_tests) == []
        # `kc project test` prints five of a green statement.
        assert (
            "🎯 2 of the backend's tests selected: changed test files 0, changed "
            "modules 0, other changed files 0, named tests 0, fixed set 2, the "
            "repository's own files 0."
        ) in result.outlines[-5:]

    def test_a_change_outside_every_app_runs_the_tests_on_the_repositorys_own_files(
        self,
        pytester: pytest.Pytester,
        monkeypatch: pytest.MonkeyPatch,
        select: Callable[[Iterable[str], Iterable[str]], pytest.RunResult],
        failed_tests: Path,
    ) -> None:
        plant(
            pytester.path,
            monkeypatch,
            {
                **_OF_NO_CHANGE,
                "tests/scripts/test_a_script.py": _PASSES,
                "tests/scripts/deeper/test_another.py": _FAILS,
                "tests/test_halves.py": _PASSES,
                "tests/test_no_transcript_file.py": _PASSES,
                # It names a changed file.
                "tests/test_readiness.py": f'SCRIPT = "scripts/wait.py"\n{_FAILS}',
                _NAMED_FILE: _NAMED,
            },
        )

        result = select(
            [
                ".aiworkflowrc",
                "apps/README.md",
                "apps/core/backend/tests/models/test_models.py",
                "scripts/wait.py",
            ],
            [f"{_NAMED_FILE}::TestNamed::test_one", *_OTHER_SUITES],
        )

        assert result.ret == pytest.ExitCode.TESTS_FAILED
        fails = "tests/scripts/deeper/test_another.py::test_fails"
        assert outcomes_of(result) == {
            ("tests/scripts/test_a_script.py::test_passes", "PASSED"): 1,
            ("tests/test_halves.py::test_passes", "PASSED"): 1,
            ("tests/test_no_transcript_file.py::test_passes", "PASSED"): 1,
            (f"{_NAMED_FILE}::TestNamed::test_one", "PASSED"): 1,
            (fails, "RERUN"): 2,
            (fails, "FAILED"): 1,
        }
        assert listed_in(failed_tests) == [f"apps/projects/backend/{fails}"]
        assert (
            "🎯 5 of the backend's tests selected: changed test files 0, changed "
            "modules 0, other changed files 0, named tests 1, fixed set 0, the "
            "repository's own files 4."
        ) in result.outlines

    def test_a_change_of_the_apps_takes_the_tests_of_one_outside_every_app_too(
        self, tmp_path: Path
    ) -> None:
        write(
            tmp_path,
            {
                "tests/api/test_items.py": "",
                "tests/api/test_waiting.py": 'SCRIPT = "scripts/wait.py"',
            },
        )
        changed = ["apps/projects/frontend/src/lone.tsx", "scripts/wait.py"]

        selection = Selection(TestTree(tmp_path), changed, [])

        assert selection.files() == ["tests/api/test_waiting.py"]

    @pytest.mark.parametrize(
        "file", [_NAMED_FILE, "packages/invented/tests/test_named.py"]
    )
    def test_a_change_of_another_apps_runs_the_named_tests_alone(
        self,
        pytester: pytest.Pytester,
        monkeypatch: pytest.MonkeyPatch,
        select: Callable[[Iterable[str], Iterable[str]], pytest.RunResult],
        failed_tests: Path,
        file: str,
    ) -> None:
        plant(pytester.path, monkeypatch, {**_OF_NO_CHANGE, file: _PASSES + _FAILS})

        result = select(_ANOTHER_APPS, [f"{file}::test_fails"])

        assert result.ret == pytest.ExitCode.TESTS_FAILED
        # In the suite's own run, a package's tests too: by the backend's names, in
        # the detect-flakes mode and with its reds listed.
        assert outcomes_of(result) == {
            (f"{file}::test_fails", "RERUN"): 2,
            (f"{file}::test_fails", "FAILED"): 1,
        }
        assert listed_in(failed_tests) == [f"apps/projects/backend/{file}::test_fails"]
        assert (
            "🎯 1 of the backend's tests selected: changed test files 0, changed "
            "modules 0, other changed files 0, named tests 1, fixed set 0, the "
            "repository's own files 0."
        ) in result.outlines

    def test_a_change_of_another_apps_selects_nothing_and_passes(
        self,
        pytester: pytest.Pytester,
        monkeypatch: pytest.MonkeyPatch,
        select: Callable[[Iterable[str], Iterable[str]], pytest.RunResult],
        failed_tests: Path,
    ) -> None:
        plant(pytester.path, monkeypatch, _OF_NO_CHANGE)

        result = select(_ANOTHER_APPS, _OTHER_SUITES)

        assert result.ret == pytest.ExitCode.OK
        assert outcomes_of(result) == {}
        assert listed_in(failed_tests) == []
        assert result.outlines == [
            "🎯 0 of the backend's tests selected: changed test files 0, changed "
            "modules 0, other changed files 0, named tests 0, fixed set 0, the "
            "repository's own files 0."
        ]

    @pytest.mark.parametrize(
        "named",
        ["tests/api/test_gone.py::test_passes", "tests/api/test_items.py::test_gone"],
        ids=["no such file", "no such test"],
    )
    def test_passes_where_it_selects_nothing(
        self,
        pytester: pytest.Pytester,
        monkeypatch: pytest.MonkeyPatch,
        select: Callable[[Iterable[str], Iterable[str]], pytest.RunResult],
        failed_tests: Path,
        named: str,
    ) -> None:
        plant(pytester.path, monkeypatch, {"tests/api/test_items.py": _FAILS})

        result = select(["apps/projects/frontend/src/lone.tsx"], [named])

        assert result.ret == pytest.ExitCode.OK
        assert outcomes_of(result) == {}
        assert listed_in(failed_tests) == []
        assert f"NOT FOUND {named} - a named test, not in this tree" in result.outlines
        assert any(line.startswith("🎯 0 of ") for line in result.outlines)


class TestTheSuitesOwnTree:
    @pytest.mark.parametrize("entry", FIXED_SET)
    def test_every_entry_of_the_fixed_set_has_tests(self, entry: str) -> None:
        fixed_set = TestTree(_BACKEND_DIR).fixed_set()
        files = {
            file
            for file in _BACKEND_DIR.glob(entry)
            if file.relative_to(_BACKEND_DIR).as_posix() in fixed_set
        }

        assert any(
            isinstance(node, ast.FunctionDef) and node.name.startswith("test_")
            for file in files
            for node in ast.walk(ast.parse(file.read_text()))
        )

    @pytest.mark.parametrize(
        ("path", "test"),
        [
            (
                "apps/projects/backend/dashboard-states/states.json",
                "tests/dashboard/test_states.py",
            ),
            ("apps/projects/backend/app/startup.py", "tests/test_startup.py"),
            (
                "apps/projects/backend/tests/support/suite_lock.py",
                "tests/test_suite_lock.py",
            ),
        ],
    )
    def test_a_test_outside_the_fixed_set_is_selected_by_what_it_rests_on(
        self, path: str, test: str
    ) -> None:
        tree = TestTree(_BACKEND_DIR)

        assert test in tree.test_files - tree.fixed_set()
        assert test in tree.resting_on(path)[1]

    def test_what_the_fixed_set_leaves_out_is_there(self) -> None:
        assert TestTree(_BACKEND_DIR).test_files.issuperset(NOT_IN_FIXED_SET)

    @pytest.mark.parametrize("entry", ON_THE_REPOSITORY)
    def test_every_entry_of_the_tests_on_the_repositorys_own_files_has_some(
        self, entry: str
    ) -> None:
        assert any(_BACKEND_DIR.glob(entry))

    @pytest.mark.parametrize(
        ("path", "test"),
        [
            (".aiworkflowrc", "tests/scripts/test_migrations_check.py"),
            # That this suite's folder of its app is its components' too.
            (".kubecoder/project.yaml", "tests/scripts/test_test_verbs.py"),
            ("Jenkinsfile", "tests/test_halves.py"),
            ("scripts/push-delivery.py", "tests/scripts/test_push_delivery.py"),
        ],
    )
    def test_a_change_of_a_repositorys_own_file_alone_runs_its_test(
        self, path: str, test: str
    ) -> None:
        assert test in Selection(TestTree(_BACKEND_DIR), [path], []).files()
