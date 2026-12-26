"""What the `test:` verbs of `.kubecoder/project.yaml` run by the driver's
variables: a gate's selection is on as many workers as the whole suite, and so
takes the test suite lock, and a list of tests alone is on one process and takes
none. The frontend's unit suite never takes it, and runs whole."""

import re
import subprocess
from collections.abc import Callable
from pathlib import Path

import pytest
import yaml

_PROJECT = Path(__file__).resolve().parents[3] / ".kubecoder" / "project.yaml"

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
        verb = yaml.safe_load(_PROJECT.read_text())["projects"][component]["test"]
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
    whole = re.fullmatch(r"uv run pytest -n (\d+)", run_verb("backend"))
    assert whole is not None

    assert int(whole[1]) > 1
    assert run_verb("backend", DEV_CHANGED_FILES="/changed") == (
        f"uv run python -m tests.support.select_tests {whole[1]}"
    )
    assert run_verb("backend", DEV_RERUN_TESTS="/red") == (
        "uv run python -m tests.support.rerun_tests"
    )


def test_playwrights_selection_is_on_the_suites_workers_and_its_list_on_one(
    run_verb: Callable[..., str],
) -> None:
    whole = run_verb("frontend")
    workers = re.fullmatch(r"pnpm playwright test --workers=(\d+)", whole)
    assert workers is not None

    assert int(workers[1]) > 1
    assert run_verb("frontend", DEV_CHANGED_FILES="/changed") == (
        f"{whole} --pass-with-no-tests"
    )
    # The later count wins.
    assert run_verb("frontend", DEV_RERUN_TESTS="/red") == (
        f"{whole} --workers=1 --pass-with-no-tests"
    )


@pytest.mark.parametrize(
    "variables", [{}, {"DEV_CHANGED_FILES": "/changed"}, {"DEV_RERUN_TESTS": "/red"}]
)
def test_the_unit_suite_is_one_command_whatever_the_driver_says_and_waits_for_no_lock(
    run_verb: Callable[..., str], variables: dict[str, str]
) -> None:
    # Its config takes the list of tests (frontend/src/testing/listed-tests.ts).
    assert run_verb("frontend-unit", waits="", **variables) == "pnpm test:unit"
