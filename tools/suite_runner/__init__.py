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


class Library(NamedTuple):
    """A Python library of the top-level libs/ whose suite needs a service, and the name
    of that suite."""

    folder: Path
    suite: str


LIBRARIES = [Library(REPO_ROOT / "libs" / "python" / "pilot-platform", "pilot-platform")]
ALL_SUITES = [
    suite
    for app in APPS
    for suite in (app.backend, app.frontend_unit, app.frontend)
    if suite
] + [library.suite for library in LIBRARIES]
