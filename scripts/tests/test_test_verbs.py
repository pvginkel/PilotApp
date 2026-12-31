"""What the `test:` verbs of `.kubecoder/project.yaml` run by the driver's
variables: a gate's selection is on as many workers as the whole suite, and so
takes the test suite lock, and a list of tests alone is on one process and takes
none. The frontend's unit suite, Core's own, the MCP server's, those of the apps'
libraries and the root's, its libraries' and the moves' among them, never take it, and run
whole. And the
folders of the components: the names in such a list begin with them, and a selection
goes by the folder of its app. An app's libraries are components of a group beside the
app, the top-level ones and the moves are the root's, with no colon in their names, and
the docs' folders are of a group that is no app."""

import re
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import yaml

from scripts.tests.support import ROOT, load


def _components() -> dict[str, Any]:
    text = (ROOT / ".kubecoder" / "project.yaml").read_text()
    components: dict[str, Any] = yaml.safe_load(text)["projects"]
    return components


_STUBS = {
    # The tool container's name off, and the command run here.
    "cexec": 'shift\nexec "$@"',
    "uv": 'echo "uv $*, waits: $TEST_SUITE_LOCK_WAIT"',
    "pnpm": 'echo "pnpm $*, waits: $TEST_SUITE_LOCK_WAIT"',
}


@pytest.fixture
def run_verb(tmp_path: Path) -> Callable[..., str]:
    """Runs a component's verb with the variables given it, and gives the
    command that runs its tests, which waits for the lock as `waits` says."""
    for name, text in _STUBS.items():
        stub = tmp_path / name
        stub.write_text(f"#!/bin/sh\n{text}\n")
        stub.chmod(0o755)

    def run(component: str, *, waits: str = "1", **variables: str) -> str:
        verb = _components()[component]["test"]
        if isinstance(verb, list):
            # The statements before the last build what the tests run; they
            # run no test and read none of the variables.
            verb = verb[-1]
        ended = subprocess.run(
            ["sh", "-c", verb],
            env={"PATH": f"{tmp_path}:/usr/bin:/bin", **variables},
            capture_output=True,
            text=True,
            check=True,
        )
        command, waited = ended.stdout.splitlines()[-1].split(", waits: ")
        assert waited == waits
        return command

    return run


def test_the_backends_selection_is_on_the_suites_processes_and_its_list_on_one(
    run_verb: Callable[..., str],
) -> None:
    whole = re.fullmatch(r"uv run pytest -n (\d+)", run_verb("projects:backend"))
    assert whole is not None

    assert int(whole[1]) > 1
    assert run_verb("projects:backend", DEV_CHANGED_FILES="/changed") == (
        f"uv run python -m tests.support.select_tests {whole[1]}"
    )
    assert run_verb("projects:backend", DEV_RERUN_TESTS="/red") == (
        "uv run python -m tests.support.rerun_tests"
    )


def test_playwrights_selection_is_on_the_suites_workers_and_its_list_on_one(
    run_verb: Callable[..., str],
) -> None:
    whole = run_verb("projects:frontend")
    workers = re.fullmatch(r"pnpm playwright test --workers=(\d+)", whole)
    assert workers is not None

    assert int(workers[1]) > 1
    assert run_verb("projects:frontend", DEV_CHANGED_FILES="/changed") == (
        f"{whole} --pass-with-no-tests"
    )
    # The later count wins.
    assert run_verb("projects:frontend", DEV_RERUN_TESTS="/red") == (
        f"{whole} --workers=1 --pass-with-no-tests"
    )


@pytest.mark.parametrize(
    "variables", [{}, {"DEV_CHANGED_FILES": "/changed"}, {"DEV_RERUN_TESTS": "/red"}]
)
def test_the_unit_suite_is_one_command_whatever_the_driver_says_and_waits_for_no_lock(
    run_verb: Callable[..., str], variables: dict[str, str]
) -> None:
    # Its config takes the list of tests (frontend/src/testing/listed-tests.ts).
    command = run_verb("projects:frontend-unit", waits="", **variables)
    assert command == "pnpm test:unit"


@pytest.mark.parametrize(
    "variables", [{}, {"DEV_CHANGED_FILES": "/changed"}, {"DEV_RERUN_TESTS": "/red"}]
)
def test_the_roots_own_suites_are_one_command_each_whatever_the_driver_says_and_wait_for_none(
    run_verb: Callable[..., str], variables: dict[str, str]
) -> None:
    assert run_verb("root", waits="", **variables) == "uv run pytest"
    for component, folder in _of_the_root().items():
        react = (ROOT / folder / "package.json").exists()
        # On one worker by its config, where a React library's is.
        command = "pnpm test:unit" if react else "uv run pytest"
        assert run_verb(component, waits="", **variables) == command


@pytest.mark.parametrize(
    ("component", "command"),
    [
        ("core:backend", "uv run pytest"),
        ("core:frontend", "pnpm playwright test"),
        ("core:frontend-unit", "pnpm test:unit"),
        ("core-libs:client", "uv run pytest"),
        ("mcp:server", "uv run pytest"),
        ("projects-libs:client", "uv run pytest"),
        ("core-libs:frame", "pnpm test:unit"),
        ("agents-libs:ui", "pnpm test:unit"),
    ],
)
@pytest.mark.parametrize(
    "variables", [{}, {"DEV_CHANGED_FILES": "/changed"}, {"DEV_RERUN_TESTS": "/red"}]
)
def test_cores_suites_the_mcp_servers_and_the_libraries_are_one_command_each_whatever_the_driver_says_and_wait_for_no_lock(
    run_verb: Callable[..., str],
    component: str,
    command: str,
    variables: dict[str, str],
) -> None:
    # On one process: pytest's own, and Playwright's and Vitest's by the count of workers in
    # their configs.
    assert run_verb(component, waits="", **variables) == command


def test_a_failed_tests_name_begins_with_its_components_folder(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    follow = load("follow-delivery", monkeypatch)
    folders = {name: made.get("cwd") for name, made in _components().items()}

    # Each suite holds its own list to it: the backend's in its `test_select_tests.py`,
    # and the frontend's two in their `listed-tests.test.ts`.
    assert follow.BACKEND == folders["projects:backend"]
    assert follow.FRONTEND == folders["projects:frontend"]
    assert follow.FRONTEND == folders["projects:frontend-unit"]


def _docs() -> dict[str, str]:
    """The components of the group `docs`, which is no app, each with its folder."""
    return {
        name: made["cwd"]
        for name, made in _components().items()
        if name.startswith("docs:")
    }


def test_every_docs_folder_is_a_component_of_the_group_docs_by_its_apps_name() -> None:
    # A page in a folder of none would have the root's tests run, not the docs' check.
    folders = [found.relative_to(ROOT) for found in ROOT.glob("apps/*/docs")]

    assert folders
    assert _docs() == {"docs:root": "docs"} | {
        f"docs:{folder.parts[1]}": folder.as_posix() for folder in folders
    }


def test_the_lint_of_every_docs_folder_looks_for_a_committed_transcript() -> None:
    # The gate of a change of docs alone runs no suite, and its build skips its work.
    look = "scripts/tests/test_no_transcript_file.py"
    components = _components()

    assert (ROOT / look).exists()
    for name, folder in _docs().items():
        up = "/".join([".."] * len(Path(folder).parts))
        command = f"cexec modern-app uv run --project {up} pytest {up}/{look}"
        assert command in components[name]["lint"], name


def _of_the_root() -> dict[str, str]:
    """The components beside `root` that are the root's too, by a name with no colon in
    it, each with its folder."""
    return {
        name: made["cwd"]
        for name, made in _components().items()
        if ":" not in name and name != "root"
    }


def test_the_roots_other_components_are_the_moves_and_each_top_level_library() -> None:
    manifests = [
        found
        for name in ("pyproject.toml", "package.json")
        for found in ROOT.glob(f"libs/*/*/{name}")
    ]

    assert manifests
    # Each by its own name.
    assert _of_the_root() == {"moves": "moves"} | {
        found.parent.name: found.parent.relative_to(ROOT).as_posix()
        for found in manifests
    }


def test_a_component_has_its_app_or_that_apps_libs_before_the_colon() -> None:
    components = _components()
    for name in ["root", *_of_the_root(), *_docs()]:
        del components[name]

    # By the app's own name a full test run on a library would run all of the app.
    folders = {name: Path(made["cwd"]).parts for name, made in components.items()}
    assert {name: name.partition(":")[0] for name in components} == {
        name: f"{app}-libs" if within == "libs" else app
        for name, (_, app, within, *_) in folders.items()
    }


def test_a_component_of_an_app_is_in_the_folder_of_its_name() -> None:
    # The selections of its suites go by these folders.
    docs = _docs()
    folders = {
        name: made["cwd"]
        for name, made in _components().items()
        if ":" in name and name not in docs
    }

    # A second suite in the frontend's folder.
    for app in ("core", "projects"):
        assert folders.pop(f"{app}:frontend-unit") == folders[f"{app}:frontend"]
    assert folders == {
        name: f"apps/{name.replace('-libs:', '/libs/').replace(':', '/')}"
        for name in folders
    }
