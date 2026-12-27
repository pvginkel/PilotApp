"""The selection of tests a gate runs, ``python -m tests.support.select_tests 8``
on eight processes. The backend's ``test:`` statement (.kubecoder/project.yaml)
is this run where ``DEV_CHANGED_FILES`` names a file of changed paths, one a line
from the repository's root. The run loop's driver sets it at a phase's gate and
at every gate after the full test run, and beside it ``DEV_NAMED_TESTS``, a file
of the tests the phase named, one a line: as failed_tests.py lists them, or as
the suite prints them, without the backend's folder.

A selection is the named tests, whatever changed, and what the changed paths
select, by whose they are:

- With one in the app's folder, the changed test files, the tests of each changed
  module, the tests that rest on another changed file and a fixed set.
  ``TestTree`` has the map from a path to its tests. It goes by path and by name,
  since most of the tests import what most of the app does. So a red it does not
  find shows in the whole suite, which the run loop runs once a slice.
- With none there and one outside every app's folder, the tests on the
  repository's own files, which are in this suite.
- With all of them in other apps' folders, nothing.

The run is on as many of xdist's workers as its one argument says, the whole
suite's count, and so takes the test suite lock (D384): there is no selection on
one process. It is else a run like any other: by tests/conftest.py it is in the
detect-flakes mode and lists its reds.

Each worker collects the selection's files for itself, and keeps the selected
tests of them (``SelectedTests``). The controller collects none: it hands each
worker the selection, and counts from the names a worker sends back
(``Selection``). A path or a name the tree does not have is no error, since the
same two files go to a run on the commit before the phase. The output names it,
and each other changed path of the backend that selected nothing, and says last
how many tests each part gave. With nothing selected, the run passes.
"""

import ast
import os
import re
import sys
from collections import Counter
from collections.abc import Iterable, Iterator, Sequence
from functools import cache
from pathlib import Path, PurePosixPath
from typing import Any

import pytest

from tests.support.failed_tests import (
    APP,
    BACKEND,
    add_failed_tests,
    take_failed_tests_file,
)
from tests.support.rerun_tests import is_under_an_app, lines_of

CHANGED_FILES_VARIABLE = "DEV_CHANGED_FILES"
NAMED_TESTS_VARIABLE = "DEV_NAMED_TESTS"

# The test files every selection runs: quick ones that catch what the map does not
# find, and those that hold the tree's own files rather than the running app. A
# test that is slow by itself stays out.
FIXED_SET = (
    "tests/test_*.py",
    "tests/models/**/test_*.py",
    "tests/schemas/**/test_*.py",
    "tests/migrations/**/test_*.py",
    "tests/utils/**/test_*.py",
    "packages/pilot-dsl/tests/**/test_*.py",
    # The build's judgment and the roll check, the repository's scripts.
    "tests/scripts/**/test_*.py",
    # Both read the app's source.
    "tests/services/test_session_record_service.py",
    "tests/services/environment_service/test_environment_service.py",
)

# The slow ones of the first pattern, which a change of what they test selects.
NOT_IN_FIXED_SET = ("tests/test_startup.py", "tests/test_suite_lock.py")

# The tests on the repository's own files: its scripts and settings, its pipeline
# and its whole tree. No other suite has them, so they run here for a change
# outside every app's folder too.
ON_THE_REPOSITORY = (
    "tests/scripts/**/test_*.py",
    "tests/test_halves.py",
    "tests/test_no_transcript_file.py",
)

# The most test files that import a module for them to be its tests.
IMPORTERS_LIMIT = 10

# The parts, as the output names them, in this order.
CHANGED_TESTS = "changed test files"
MODULES = "changed modules"
OTHER_FILES = "other changed files"
NAMED_TESTS = "named tests"
FIXED = "fixed set"
REPOSITORY = "the repository's own files"
PARTS = (CHANGED_TESTS, MODULES, OTHER_FILES, NAMED_TESTS, FIXED, REPOSITORY)

# The key under which a worker is handed the selection: its whole files and the
# named tests.
_SELECTED = "selected_tests"

_TEST_FILE = re.compile(
    BACKEND + r"(?:tests|packages/[^/]+/tests)/(?:.+/)?test_[^/]+\.py"
)


@cache
def _source(file: Path) -> str:
    return file.read_text()


@cache
def _parse(file: Path) -> ast.Module:
    return ast.parse(_source(file), filename=str(file))


@cache
def _imported(file: Path) -> frozenset[str]:
    """The dotted names ``file`` imports: of ``from a import b``, ``a`` and
    ``a.b``, either of which may be the module."""
    names: set[str] = set()
    for node in ast.walk(_parse(file)):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module)
            names.update(f"{node.module}.{alias.name}" for alias in node.names)
    return frozenset(names)


@cache
def _named_paths(file: Path) -> frozenset[tuple[str, ...]]:
    """Each text in ``file``'s source, a comment aside, as the parts of a
    path."""
    return frozenset(
        tuple(part for part in PurePosixPath(node.value).parts if part != "..")
        for node in ast.walk(_parse(file))
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
    )


def _begins(name: str, beginning: str) -> bool:
    """Whether ``name`` begins with the words of ``beginning``:
    ``job_service`` with ``job``, and ``statements`` not with ``state``."""
    return f"{name}_".startswith(f"{beginning}_")


class TestTree:
    """The backend's test files, by path from ``backend``, and those that rest
    on a path of the repository."""

    # Not a class of tests, whatever its name says to pytest.
    __test__ = False

    def __init__(self, backend: Path) -> None:
        self._backend = backend
        self.test_files = self._files(
            "tests/**/test_*.py", "packages/*/tests/**/test_*.py"
        )

    def fixed_set(self) -> set[str]:
        return self._files(*FIXED_SET) - set(NOT_IN_FIXED_SET)

    def on_the_repository(self) -> set[str]:
        return self._files(*ON_THE_REPOSITORY)

    def resting_on(self, path: str) -> tuple[str, set[str]]:
        """The test files that rest on ``path``, any but a test file's own, and
        the part of a selection they are. The path itself need not be there: a
        test of a module that is gone may be left, and go red."""
        # The path in the app, empty for one outside it.
        in_app = path.removeprefix(APP) if path.startswith(APP) else ""
        match PurePosixPath(in_app).parts:
            case ("collector", *_):
                return MODULES, self._below("tests/collector")
            case ("backend", "packages", package, *_):
                return MODULES, self._below(f"packages/{package}/tests")
            case ("backend", "alembic", *_):
                return MODULES, self._below("tests/migrations")
            case ("backend", "tests", "conftest.py"):
                # Its folder is the whole suite.
                return OTHER_FILES, set()
            case ("backend", *folder, "conftest.py"):
                return OTHER_FILES, self._below("/".join(folder))
            case ("backend", *folder, file) if (
                file.endswith(".py") and file.removesuffix(".py").isidentifier()
            ):
                module = (*folder, file.removesuffix(".py"))
                return MODULES, self._named_after(module) or self._importers(module)
            case _:
                return OTHER_FILES, self._readers(PurePosixPath(path).parts)

    def _files(self, *patterns: str) -> set[str]:
        return {
            file.relative_to(self._backend).as_posix()
            for pattern in patterns
            for file in self._backend.glob(pattern)
        }

    def _below(self, folder: str) -> set[str]:
        return {file for file in self.test_files if file.startswith(f"{folder}/")}

    def _named_after(self, module: tuple[str, ...]) -> set[str]:
        """The tests of ``module`` by path and name. The folders of tests/ follow
        the packages of app/ and those beside it, and what is left of the
        module's path below the last of them is its name:
        ``timing_parts`` in ``tests/tools/`` for ``tools/timing/parts.py``.
        A file whose name begins with the module's tests it, and a folder or a
        file tests each module whose name begins with its own. A file's name
        counts in a folder of another name too, but not in one of tests/ itself:
        that is a package's, and its files are named after the package's."""
        root = folder = PurePosixPath("tests")
        names = module[1:] if module[0] in ("app", "tests") else module
        while len(names) > 1 and (self._backend / folder / names[0]).is_dir():
            folder, names = folder / names[0], names[1:]
        # `__main__.py` is `main`.
        name = "_".join(names).strip("_")
        tests = set()
        for file in self._below(str(folder)):
            path = PurePosixPath(file)
            first, *below = path.relative_to(folder).parts
            own = path.stem.removeprefix("test_")
            by_folder = bool(below) and _begins(name, first)
            by_file = _begins(name, own) or _begins(own, name)
            if by_folder or (by_file and not (below and folder == root)):
                tests.add(file)
        return tests

    def _importers(self, module: tuple[str, ...]) -> set[str]:
        """The test files that import ``module``, or, where none does, those
        that import a helper of the tests that does. None where they are more
        than the limit: the module is then one that much of the suite rests on,
        and tells nothing."""
        parts = module[:-1] if module[-1] == "__init__" else module
        helpers = self._files("tests/**/*.py") - self.test_files
        modules, seen = {".".join(parts)}, set[str]()
        while modules:
            tests = set(self._importing(self.test_files, modules))
            if tests:
                return tests if len(tests) <= IMPORTERS_LIMIT else set()
            seen |= modules
            modules = {
                helper.removesuffix(".py").replace("/", ".")
                for helper in self._importing(helpers, modules)
            } - seen
        return set()

    def _importing(self, files: Iterable[str], modules: set[str]) -> Iterator[str]:
        """Those of ``files`` that import one of ``modules``, or from it."""
        for file in files:
            source = self._backend / file
            if any(
                # Few files have the word, and only those are parsed.
                module.rpartition(".")[2] in _source(source)
                and any(
                    f"{name}.".startswith(f"{module}.") for name in _imported(source)
                )
                for module in modules
            ):
                yield file

    def _readers(self, path: tuple[str, ...]) -> set[str]:
        """The test files that name the file at ``path`` in their source, and
        those that rest on a module or a helper that does, so on none that no
        test can import. A source names the file by its name alone, or with
        folders above it."""
        tests = set()
        for file in self._files("[!.]*/**/*.py"):
            source = self._backend / file
            # Few files have the word, and only those are parsed.
            if not source.stem.isidentifier() or path[-1] not in _source(source):
                continue
            named = _named_paths(source)
            if any(path[start:] in named for start in range(len(path))):
                if file in self.test_files:
                    tests.add(file)
                else:
                    tests |= self.resting_on(f"{BACKEND}{file}")[1]
        return tests


def _is_another_suites(name: str) -> bool:
    """Whether a named test, ``name``, is one of another suite: by its folder, or,
    where it has none of an app's, one of the frontend's two by its path,
    ``tests/shell/ask.spec.ts › <describe> › <title>`` or
    ``src/lib/links.test.ts > <describe> > <title>``."""
    if is_under_an_app(name):
        return not name.startswith(BACKEND)
    path = name.partition("::")[0]
    return ".spec.ts" in path or ".test.ts" in path


def _names(name: str, test: str) -> bool:
    """Whether a named test, ``name``, stands for ``test``: one that stops at a
    file, a class or a test without its parameters does for every test under
    it."""
    own = name.removeprefix(BACKEND)
    return test == own or test.startswith((f"{own}::", f"{own}["))


class SelectedTests:
    """The selection on one of xdist's workers: keeps its tests of those the
    worker collected. tests/conftest.py registers it."""

    def __init__(self, files: Iterable[str], named: Iterable[str]) -> None:
        self._files = frozenset(files)
        self._named = tuple(named)

    def pytest_collection_modifyitems(self, items: list[pytest.Item]) -> None:
        items[:] = [item for item in items if self._has(item.nodeid)]

    def _has(self, test: str) -> bool:
        return test.partition("::")[0] in self._files or any(
            _names(name, test) for name in self._named
        )


def selected_tests_of(config: pytest.Config) -> SelectedTests | None:
    """What the controller handed this worker, or None on a run that is no
    selection and on the controller."""
    selected = getattr(config, "workerinput", {}).get(_SELECTED)
    return None if selected is None else SelectedTests(*selected)


class Selection:
    """The tests a gate runs for ``changed`` paths and ``named`` tests: a plugin
    of the run's controller, which hands them to each worker and says what the
    run did."""

    def __init__(
        self, tree: TestTree, changed: Iterable[str], named: Iterable[str]
    ) -> None:
        self._tree = tree
        # The test files each part takes whole, which the named tests do not.
        self._by_part: dict[str, set[str]] = {part: set() for part in PARTS}
        self._gone: list[str] = []
        self._without_tests: list[str] = []
        paths = list(changed)
        if any(path.startswith(APP) for path in paths):
            self._by_part[FIXED] |= tree.fixed_set()
            for path in paths:
                self._take_the_tests_of(path)
        elif not all(is_under_an_app(path) for path in paths):
            self._by_part[REPOSITORY] |= tree.on_the_repository()
        self._named = list(dict.fromkeys(named))
        # The selected tests, by name, once the workers collected them.
        self._tests: Sequence[str] = ()

    def _take_the_tests_of(self, path: str) -> None:
        if _TEST_FILE.fullmatch(path):
            file = path.removeprefix(BACKEND)
            if file in self._tree.test_files:
                self._by_part[CHANGED_TESTS].add(file)
            else:
                self._gone.append(path)
            return
        part, files = self._tree.resting_on(path)
        self._by_part[part] |= files
        if not files and path.startswith(BACKEND):
            self._without_tests.append(path)

    def files(self) -> list[str]:
        """The files that hold the selection."""
        named = {name.partition("::")[0].removeprefix(BACKEND) for name in self._named}
        return sorted(
            set[str]().union(*self._by_part.values(), named & self._tree.test_files)
        )

    def pytest_configure_node(self, node: Any) -> None:
        """xdist's, on the controller, before it starts a worker."""
        files = set[str]().union(*self._by_part.values())
        node.workerinput[_SELECTED] = (sorted(files), self._named)

    def pytest_xdist_node_collection_finished(self, ids: Sequence[str]) -> None:
        # Each worker's, and all the same: every worker collects the whole
        # selection, and runs a part of it.
        self._tests = ids

    def _parts_of(self, test: str) -> list[str]:
        file = test.partition("::")[0]
        parts = [part for part, files in self._by_part.items() if file in files]
        if any(_names(name, test) for name in self._named):
            parts.append(NAMED_TESTS)
        return parts

    @pytest.hookimpl(trylast=True)
    def pytest_terminal_summary(self, terminalreporter: Any) -> None:
        terminalreporter.write_sep("=", "selection")
        for line in self.summary():
            terminalreporter.write_line(line)

    def summary(self) -> list[str]:
        """What the selection did not find, and in the last line the counts,
        which `kc project test` prints of a green run too."""
        # A test that two parts give counts in both.
        given = Counter(part for test in self._tests for part in self._parts_of(test))
        return [
            *(
                f"NOT FOUND {path} - a changed test file, not in this tree"
                for path in self._gone
            ),
            *(
                f"NOT FOUND {name} - a named test, not in this tree"
                for name in self._named
                if not any(_names(name, test) for test in self._tests)
            ),
            *(
                f"NO TESTS {path} - a changed file that selects none by itself"
                for path in self._without_tests
            ),
            f"🎯 {len(self._tests)} of the backend's tests selected: "
            + ", ".join(f"{part} {given[part]}" for part in PARTS)
            + ".",
        ]


def main(workers: str) -> int:
    # Both leave the environment before a test can start a pytest of its own.
    changed = lines_of(Path(os.environ.pop(CHANGED_FILES_VARIABLE)))
    named = lines_of(Path(os.environ.pop(NAMED_TESTS_VARIABLE)))

    selection = Selection(
        TestTree(Path()),
        changed,
        (name for name in named if not _is_another_suites(name)),
    )
    files = selection.files()
    if not files:
        # A pytest given no file would run the whole suite.
        print("\n".join(selection.summary()))
        if failed_tests_file := take_failed_tests_file():
            add_failed_tests(failed_tests_file, [])
        return 0

    # The conftest has no test. Given first, it makes the run the suite's own, with
    # its settings, names and plugins, where every selected file is a package's,
    # which has a pytest table of its own.
    ended = pytest.main(
        ["-n", workers, "tests/conftest.py", *files], plugins=[selection]
    )
    return 0 if ended == pytest.ExitCode.NO_TESTS_COLLECTED else int(ended)


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
