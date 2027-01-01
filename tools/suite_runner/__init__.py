"""Suite runner — test orchestration for the PilotApp monorepo."""

from pathlib import Path
from typing import NamedTuple

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
RESULTS_FILE = REPO_ROOT / "test_results.md"


class App(NamedTuple):
    """An app of apps/ with a backend and a frontend, and the names of its suites."""

    folder: Path
    backend: str
    frontend_unit: str
    frontend: str
    beside: tuple["App", ...] = ()
    """The apps whose backends its backend's suite and its Playwright suite run, and whose
    frontends the second builds and runs too."""


_CORE = App(
    REPO_ROOT / "apps" / "core", "core-backend", "core-frontend-unit", "core-frontend"
)
APPS = [
    App(REPO_ROOT / "apps" / "projects", "backend", "frontend-unit", "frontend", beside=(_CORE,)),
    _CORE,
]


class Other(NamedTuple):
    """A project that is no app's backend and no app's frontend and has a suite here, as the
    MCP server or a library of the top-level libs/ or of an app's, and the name of that suite:
    a Python one whose suite needs a service, or a React one, whose suite needs a browser."""

    folder: Path
    suite: str
    beside: tuple[App, ...] = ()
    """The apps whose backends the suite runs."""

    @property
    def is_react(self) -> bool:
        return (self.folder / "package.json").is_file()


OTHERS = [
    Other(REPO_ROOT / "apps" / "mcp" / "server", "mcp-server", beside=tuple(APPS)),
    Other(REPO_ROOT / "libs" / "python" / "pilot-platform", "pilot-platform"),
    Other(REPO_ROOT / "libs" / "react" / "pilot-ui", "pilot-ui"),
    Other(REPO_ROOT / "apps" / "core" / "libs" / "frame", "pilot-core-frame"),
    Other(REPO_ROOT / "apps" / "agents" / "libs" / "ui", "pilot-agents-ui"),
    Other(REPO_ROOT / "moves", "moves", beside=tuple(APPS)),
]
ALL_SUITES = [
    suite for app in APPS for suite in (app.backend, app.frontend_unit, app.frontend)
] + [project.suite for project in OTHERS]
