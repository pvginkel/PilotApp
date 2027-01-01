"""What `run-suite` runs (`tools/suite_runner/`), the command of the build's Jobs: the
suites of each app, in the app's own folders, and those of the MCP server, of the libraries and
of the moves that need a service or a browser. `uv` and `pnpm` stand in for the suites here, and leave a report as the
suites do."""

import os
import re
from pathlib import Path

import pytest

from scripts.tests.support import ROOT
from tools.suite_runner import ALL_SUITES, local

CORE = "core-backend,core-frontend-unit,core-frontend"
MCP = "apps/mcp/server"
PLATFORM = "libs/python/pilot-platform"
UI = "libs/react/pilot-ui"
CORE_FRAME = "apps/core/libs/frame"
AGENTS_UI = "apps/agents/libs/ui"

_STAND_IN = """\
#!/bin/sh
call="${{PWD#{root}/}}: $(basename "$0") $*"
echo "$call${{VITE_TEST_MODE:+ in test mode}}${{PLAYWRIGHT_PREVIEW_MODE:+ on its preview}}" >> '{home}/calls'
report=$PLAYWRIGHT_JUNIT_OUTPUT_NAME
for argument; do
    case $argument in --junitxml=* | --outputFile.junit=*) report=${{argument#*=}} ;; esac
done
failures=0
while read -r red; do
    case $call in *"$red"*) failures=1 ;; esac
done < '{home}/red'
if [ -n "$report" ]; then
    echo "<testsuite tests='3' failures='$failures' errors='0' skipped='1'/>" > "$report"
fi
if [ $failures = 1 ]; then echo "FAILED tests/test_lamp.py::test_is_lit"; fi
exit $failures
"""


class Runner:
    def __init__(self, home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        self.home = home
        self.reports = home / "reports"
        (home / "calls").touch()
        (home / "red").touch()
        found = home / "bin"
        found.mkdir()
        for name in ("uv", "pnpm"):
            (found / name).write_text(_STAND_IN.format(root=ROOT, home=home))
            (found / name).chmod(0o755)
        monkeypatch.setenv("PATH", f"{found}:{os.environ['PATH']}")
        for variable in ("PLAYWRIGHT_WORKERS", "BUILD_CACHE"):
            monkeypatch.delenv(variable, raising=False)
        monkeypatch.setattr(local, "HAS_PYTHON313", False)
        monkeypatch.setattr(local, "RESULTS_FILE", home / "test_results.md")

    def reds(self, call: str) -> None:
        """Has each call fail that has the text in it, its folder's before it."""
        (self.home / "red").write_text(f"{call}\n")

    def ends(self, *arguments: str) -> object:
        """Its exit, run as a Job runs it."""
        return self.ends_at_a_desk(
            *arguments, "--output-mode", "full", "--junitxml-dir", str(self.reports)
        )

    def ends_at_a_desk(self, *arguments: str) -> object:
        with pytest.raises(SystemExit) as ended:
            local.main(list(arguments))
        return ended.value.code

    def calls(self, kind: str = "") -> list[str]:
        """Those that match, in their order, each behind the folder it ran in, with the
        paths of the reports left out."""
        text = (self.home / "calls").read_text().replace(f"{ROOT}/", "")
        text = re.sub(r" --(?:junitxml|outputFile\.junit)=\S+", "", text)
        return [call for call in text.splitlines() if re.search(kind, call)]


A_SUITE = "uv run pytest|pnpm test:unit|pnpm playwright test"


@pytest.fixture
def runner(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Runner:
    return Runner(tmp_path, monkeypatch)


def test_by_default_it_runs_every_suite_each_in_its_own_folder(
    runner: Runner, capfd: pytest.CaptureFixture[str]
) -> None:
    assert runner.ends() == 0

    assert [" ".join(call.split()[:4]) for call in runner.calls(A_SUITE)] == [
        "apps/projects/backend: uv run pytest",
        "apps/projects/frontend: pnpm test:unit --reporter=default",
        "apps/projects/frontend: pnpm playwright test",
        "apps/core/backend: uv run pytest",
        "apps/core/frontend: pnpm test:unit --reporter=default",
        "apps/core/frontend: pnpm playwright test",
        f"{MCP}: uv run pytest",
        f"{PLATFORM}: uv run pytest",
        f"{UI}: pnpm test:unit --reporter=default",
        f"{CORE_FRAME}: pnpm test:unit --reporter=default",
        f"{AGENTS_UI}: pnpm test:unit --reporter=default",
        "moves: uv run pytest",
    ]
    # What the pipeline library counts them by.
    counted = re.findall(r"^===SUITE_RESULT:(.+)===$", capfd.readouterr().out, re.M)
    assert sorted(counted) == sorted(f"{suite}:2:0:1" for suite in ALL_SUITES)


def test_a_suite_has_a_name_of_the_pipelines_and_not_its_components() -> None:
    assert ALL_SUITES == [
        "backend",
        "frontend-unit",
        "frontend",
        "core-backend",
        "core-frontend-unit",
        "core-frontend",
        "mcp-server",
        "pilot-platform",
        "pilot-ui",
        "pilot-core-frame",
        "pilot-agents-ui",
        "moves",
    ]


def test_a_librarys_is_run_with_its_own_environment_and_nothing_of_an_app(
    runner: Runner,
) -> None:
    asked = ["--suite", "pilot-platform", "--retries", "2"]
    assert runner.ends(*asked) == 0

    assert runner.calls() == [
        f"{PLATFORM}: uv sync --locked",
        f"{PLATFORM}: uv run pytest -v --tb=short",
    ]


@pytest.mark.parametrize(
    ("suite", "folder"),
    [
        ("pilot-ui", UI),
        ("pilot-core-frame", CORE_FRAME),
        ("pilot-agents-ui", AGENTS_UI),
    ],
)
def test_a_react_librarys_is_run_with_its_own_packages_and_a_browser(
    runner: Runner, suite: str, folder: str
) -> None:
    asked = ["--suite", suite, "--retries", "2", "--max-failures", "10"]
    assert runner.ends(*asked) == 0

    assert runner.calls() == [
        f"{folder}: pnpm install --frozen-lockfile --config.confirmModulesPurge=false",
        f"{folder}: pnpm playwright install chromium",
        f"{folder}: pnpm test:unit --reporter=default --reporter=junit --bail=10",
    ]


@pytest.mark.parametrize(
    ("suite", "red"),
    [
        ("pilot-platform", f"{PLATFORM}: uv sync"),
        ("pilot-platform", f"{PLATFORM}: uv run pytest"),
        ("pilot-ui", f"{UI}: pnpm install"),
        ("pilot-ui", f"{UI}: pnpm test:unit"),
    ],
)
def test_a_librarys_step_that_fails_is_a_red_run(
    runner: Runner, suite: str, red: str
) -> None:
    runner.reds(red)

    assert runner.ends("--suite", suite) == 1
    assert runner.ends() == 1


def test_a_react_librarys_packages_that_do_not_install_leave_its_tests_out(
    runner: Runner,
) -> None:
    runner.reds(f"{UI}: pnpm install")
    runner.ends("--suite", "pilot-ui")

    assert runner.calls("pnpm test:unit") == []


BOTH_BACKENDS = [("mcp-server", MCP), ("moves", "moves")]
"""The suites that run something of both apps' backends, each with its folder."""


@pytest.mark.parametrize(("suite", "folder"), BOTH_BACKENDS)
def test_the_mcp_servers_and_the_moves_are_run_with_both_backends_environments(
    runner: Runner, suite: str, folder: str
) -> None:
    assert runner.ends("--suite", suite, "--retries", "2") == 0

    assert runner.calls() == [
        f"{folder}: uv sync --locked",
        "apps/projects/backend: uv sync --locked",
        "apps/core/backend: uv sync --locked",
        f"{folder}: uv run pytest -v --tb=short",
    ]


@pytest.mark.parametrize(
    "red",
    [
        "{folder}: uv sync",
        "apps/projects/backend: uv sync",
        "apps/core/backend: uv sync",
        "{folder}: uv run pytest",
    ],
)
@pytest.mark.parametrize(("suite", "folder"), BOTH_BACKENDS)
def test_a_step_of_either_that_fails_is_a_red_run(
    runner: Runner, suite: str, folder: str, red: str
) -> None:
    runner.reds(red.format(folder=folder))

    assert runner.ends("--suite", suite) == 1


def test_cores_three_are_run_with_what_they_need_and_nothing_of_todays_app(
    runner: Runner,
) -> None:
    assert runner.ends("--suite", CORE, "--retries", "2") == 0

    assert runner.calls() == [
        "apps/core/backend: uv sync --locked",
        "apps/core/backend: uv run python"
        " apps/core/backend/scripts/wait-for-services.py",
        "apps/core/backend: uv run pytest -v --tb=short",
        "apps/core/frontend: pnpm install --frozen-lockfile"
        " --config.confirmModulesPurge=false",
        "apps/core/frontend: pnpm playwright install chromium",
        "apps/core/frontend: pnpm generate:api:build",
        "apps/core/frontend: pnpm test:unit --reporter=default --reporter=junit",
        "apps/core/frontend: pnpm build in test mode",
        "apps/core/frontend: pnpm playwright test --reporter=list,junit --retries=2"
        " on its preview",
    ]


CORES_ENVIRONMENT = "apps/core/backend: uv sync --locked"
CORES_PAGE = (
    "apps/core/frontend: pnpm install --frozen-lockfile"
    " --config.confirmModulesPurge=false"
)


@pytest.mark.parametrize(
    ("suite", "of_core"),
    [
        ("backend", [CORES_ENVIRONMENT]),
        # Playwright has the app's page in the shell's, which its run builds.
        ("frontend", [CORES_ENVIRONMENT, CORES_PAGE]),
        ("backend,frontend", [CORES_ENVIRONMENT, CORES_PAGE]),
        ("frontend-unit", []),
    ],
)
def test_todays_suites_that_run_a_core_have_what_it_needs_there(
    runner: Runner, suite: str, of_core: list[str]
) -> None:
    assert runner.ends("--suite", suite) == 0

    # They run Core's backend, and none of Core's suites.
    assert runner.calls("^apps/core/") == of_core
    assert re.search(A_SUITE, runner.calls()[-1])


@pytest.mark.parametrize(
    ("suite", "red"),
    [
        ("backend", CORES_ENVIRONMENT),
        ("frontend", CORES_ENVIRONMENT),
        ("frontend", "apps/core/frontend: pnpm install"),
    ],
)
def test_neither_of_them_is_green_without_it(
    runner: Runner, suite: str, red: str
) -> None:
    runner.reds(red)

    assert runner.ends("--suite", suite) == 1


@pytest.mark.parametrize(
    "red",
    [
        "backend: uv sync",
        "wait-for-services.py",
        "backend: uv run pytest",
        "frontend: pnpm install",
        "frontend: pnpm generate:api:build",
        "frontend: pnpm test:unit",
        "frontend: pnpm build",
        "frontend: pnpm playwright test",
    ],
)
@pytest.mark.parametrize("app", ["core", "projects"])
def test_a_step_that_fails_is_a_red_run_and_stops_no_other_app(
    runner: Runner, app: str, red: str
) -> None:
    runner.reds(red if red.endswith(".py") else f"apps/{app}/{red}")

    assert runner.ends() == 1

    other = {"core": "projects", "projects": "core"}[app]
    assert runner.calls(f"^apps/{other}/backend: uv run pytest")
    assert runner.calls(f"^apps/{other}/frontend: pnpm test:unit")
    # Today's Playwright suite has its page in Core's, which needs Core's install.
    needed = (app, red) == ("core", "frontend: pnpm install")
    playwright = runner.calls(f"^apps/{other}/frontend: pnpm playwright test")
    assert bool(playwright) != needed


@pytest.mark.parametrize("workers", ["as an argument", "in the environment"])
def test_what_is_asked_of_todays_suites_is_not_asked_of_cores(
    runner: Runner, monkeypatch: pytest.MonkeyPatch, workers: str
) -> None:
    arguments = ["--backend-args", "-k lamp", "--frontend-args", "tests/lamp.spec.ts"]
    if workers == "as an argument":
        arguments += ["--workers", "4"]
    else:
        monkeypatch.setenv("PLAYWRIGHT_WORKERS", "4")

    assert runner.ends(*arguments) == 0

    assert runner.calls("uv run pytest|pnpm playwright test") == [
        "apps/projects/backend: uv run pytest -v --tb=short -k lamp",
        "apps/projects/frontend: pnpm playwright test --reporter=list,junit"
        " --workers=4 tests/lamp.spec.ts on its preview",
        "apps/core/backend: uv run pytest -v --tb=short",
        "apps/core/frontend: pnpm playwright test --reporter=list,junit on its preview",
        f"{MCP}: uv run pytest -v --tb=short",
        f"{PLATFORM}: uv run pytest -v --tb=short",
        "moves: uv run pytest -v --tb=short",
    ]


def test_the_summary_names_a_failed_test_of_cores_and_counts_each_suite(
    runner: Runner, capsys: pytest.CaptureFixture[str]
) -> None:
    runner.reds("apps/core/backend: uv run pytest")

    assert runner.ends_at_a_desk("--suite", CORE) == 1

    summary = [line.strip() for line in capsys.readouterr().out.splitlines()]
    assert "FAILED tests/test_lamp.py::test_is_lit" in summary
    assert "core-backend pytest: 1 passed, 1 failed, 1 skipped" in summary
    assert "core-frontend unit: 2 passed, 0 failed, 1 skipped" in summary
    assert "core-frontend playwright: 2 passed, 0 failed, 1 skipped" in summary


def test_an_unknown_suite_is_refused(
    runner: Runner, capsys: pytest.CaptureFixture[str]
) -> None:
    # The name of the component, which is no suite's.
    assert runner.ends("--suite", "core:backend") == 2

    assert "Unknown suite: 'core:backend'" in capsys.readouterr().err
    assert runner.calls() == []
