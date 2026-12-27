"""The migrations' check of `.aiworkflowrc`, which the run loop's driver runs at the
gate of a phase that adds a file under its `paths`. It is red where any one app's
migrations are wrong, whatever the other apps' are: on planted backends, by the
command as it stands there, with the real alembic and no database."""

import os
import subprocess
import sys
import tomllib
from collections.abc import Callable, Mapping
from pathlib import Path

import pytest

from tests.scripts.support import ROOT, git

_APPS = ("core", "projects")

_INI = """
[alembic]
script_location = alembic
path_separator = os
"""


def _migration(revision: str, down: str | None) -> str:
    return f"revision = {revision!r}\ndown_revision = {down!r}\n"


# Two migrations in a row, by the same numbers in every app that has them.
_RIGHT = {
    "001_people.py": _migration("001", None),
    "002_items.py": _migration("002", "001"),
}

_FAULTS = {
    "two heads": {"003_notes.py": _migration("003", "001")},
    "a number twice": {"002_notes.py": _migration("002", "001")},
    "a migration that does not load": {"003_notes.py": "import no_such_module\n"},
}


def _settings() -> dict[str, str | list[str]]:
    settings: dict[str, str | list[str]] = tomllib.loads(
        (ROOT / ".aiworkflowrc").read_text()
    )["migrations"]
    return settings


@pytest.fixture
def tree(tmp_path: Path) -> Path:
    """A repository's root, with nothing in it."""
    root = tmp_path / "tree"
    root.mkdir()
    return root


@pytest.fixture
def plant(tree: Path) -> Callable[[str, Mapping[str, str]], None]:
    """Gives an app a backend with these migrations, by their files' names."""

    def plant(app: str, migrations: Mapping[str, str]) -> None:
        backend = tree / "apps" / app / "backend"
        versions = backend / "alembic" / "versions"
        versions.mkdir(parents=True)
        (backend / "alembic.ini").write_text(_INI)
        (backend / "alembic" / "env.py").touch()
        (versions / ".gitkeep").touch()
        for name, text in migrations.items():
            (versions / name).write_text(text)

    return plant


@pytest.fixture
def check(tmp_path: Path, tree: Path) -> Callable[[], subprocess.CompletedProcess[str]]:
    """Runs the check as the driver does, from the tree's root. The tool
    container's name is off, and the command runs here."""
    cexec = tmp_path / "bin" / "cexec"
    cexec.parent.mkdir()
    cexec.write_text('#!/bin/sh\nshift\nexec "$@"\n')
    cexec.chmod(0o755)

    def run() -> subprocess.CompletedProcess[str]:
        command = _settings()["check"]
        assert isinstance(command, str)
        return subprocess.run(
            ["sh", "-c", command],
            cwd=tree,
            env=os.environ
            | {
                "PATH": f"{cexec.parent}:{os.environ['PATH']}",
                # A planted backend is no project of uv's, which then runs this
                # suite's Python, and so its alembic.
                "VIRTUAL_ENV": sys.prefix,
            },
            capture_output=True,
            check=False,
            text=True,
            timeout=60,
        )

    return run


@pytest.mark.parametrize("faulty", _APPS)
@pytest.mark.parametrize("fault", _FAULTS)
def test_a_fault_in_one_app_is_red_with_the_other_apps_right(
    plant: Callable[[str, Mapping[str, str]], None],
    check: Callable[[], subprocess.CompletedProcess[str]],
    fault: str,
    faulty: str,
) -> None:
    for app in _APPS:
        plant(app, _RIGHT | (_FAULTS[fault] if app == faulty else {}))

    ended = check()

    assert ended.returncode != 0, ended.stderr


def test_the_same_numbers_in_two_apps_and_a_backend_with_no_migration_are_green(
    tree: Path,
    plant: Callable[[str, Mapping[str, str]], None],
    check: Callable[[], subprocess.CompletedProcess[str]],
) -> None:
    for app in _APPS:
        plant(app, _RIGHT)
    plant("bare", {})
    (tree / "apps" / "without" / "backend").mkdir(parents=True)

    ended = check()

    assert ended.returncode == 0, ended.stderr


def test_the_driver_takes_a_file_for_a_migration_in_every_app(
    tree: Path, plant: Callable[[str, Mapping[str, str]], None]
) -> None:
    for app in _APPS:
        plant(app, _RIGHT)
    git(tree, "init", "--quiet")
    git(tree, "add", "--all")

    # As the driver has git match them.
    paths = [f":(top,glob){path}" for path in _settings()["paths"]]

    assert git(tree, "ls-files", "--", *paths).splitlines() == [
        f"apps/{app}/backend/alembic/versions/{name}"
        for app in _APPS
        for name in _RIGHT
    ]
