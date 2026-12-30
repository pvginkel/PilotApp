"""Suite runner — test orchestration for the PilotApp monorepo."""

from pathlib import Path
from typing import NamedTuple

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
RESULTS_FILE = REPO_ROOT / "test_results.md"


class App(NamedTuple):
    """An app of apps/, and the names of its suites."""

    folder: Path
    backend: str
    frontend_unit: str | None
    """None where its frontend has no unit suite."""
    frontend: str
    beside: tuple["App", ...] = ()
    """The apps whose backends its backend's suite and its Playwright suite run."""


_CORE = App(REPO_ROOT / "apps" / "core", "core-backend", None, "core-frontend")
APPS = [
    App(REPO_ROOT / "apps" / "projects", "backend", "frontend-unit", "frontend", beside=(_CORE,)),
    _CORE,
]


class OfNoApp(NamedTuple):
    """A project of the root's that has a suite here, as a library of the top-level
    libs/, and the name of that suite: a Python one whose suite needs a service, or a
    React one, whose suite needs a browser."""

    folder: Path
    suite: str
    beside: tuple[App, ...] = ()
    """The apps whose backends the suite runs."""

    @property
    def is_react(self) -> bool:
        return (self.folder / "package.json").is_file()


OF_NO_APP = [
    OfNoApp(REPO_ROOT / "libs" / "python" / "pilot-platform", "pilot-platform"),
    OfNoApp(REPO_ROOT / "libs" / "react" / "pilot-ui", "pilot-ui"),
    OfNoApp(REPO_ROOT / "moves", "moves", beside=tuple(APPS)),
]
ALL_SUITES = [
    suite
    for app in APPS
    for suite in (app.backend, app.frontend_unit, app.frontend)
    if suite
] + [project.suite for project in OF_NO_APP]
