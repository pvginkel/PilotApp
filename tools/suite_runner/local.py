"""Local suite runner — runs the test suites of the apps' backends and frontends, and
of the MCP server, and of the libraries and the moves of data that need a service or a browser
for theirs.

The same command runs locally and in CI (the Jenkinsfile's validation Jobs,
each with its --suite).

The suites are today's app's, backend, frontend-unit and frontend, Core's,
core-backend, core-frontend-unit and core-frontend, and six others:
that of the MCP server, mcp-server, those of the libraries, pilot-platform and pilot-ui of the
top-level libs/, pilot-core-frame of Core's and pilot-agents-ui of Agents', and that of the
moves of data from one app to another, moves.

Flow, one app after the other, each step for the suites that need it. A suite
of today's app's stands here for Core's of the same kind too:
  1. backend, frontend: install the backend (uv), and for today's app's
     two Core's backend too, which the processes of both run
  2. backend, frontend: wait for services, when the backend has a
     scripts/wait-for-services.py
  3. backend: run pytest
  4. frontend-unit, frontend: install the frontend's npm deps (standalone pnpm
     project) and the Playwright browser; for today's app's Playwright suite
     Core's frontend's deps too, whose page, the shell, that run builds by itself
  5. frontend-unit: generate the API client and run the frontend's unit tests
     (Vitest)
  6. frontend: build the frontend once with VITE_TEST_MODE=true, and run
     Playwright once on that build under `vite preview`
     (PLAYWRIGHT_PREVIEW_MODE=true)

Step 2 is the app's hook for sidecars that are slow to come up in CI (a search
engine, a message broker): the script runs under the backend's uv venv and
must exit non-zero if a service never becomes ready.

Step 5's tests need no backend, no service and no build. They run whole,
whatever --frontend-args selects. They need the browser, which a part of them
runs in, and the API client, which git leaves out and the components import. A
red one does not stop Playwright, and a red app does not stop the next.

Step 6's build is `pnpm build`, its check (lint, the type check, knip)
included, under VITE_TEST_MODE=true, which puts the Playwright bridges into
the bundle. The whole suite, or the selection --frontend-args gives it, runs
on that build, the specs tagged @preview with it: they need a production
build, such as the SSE SharedWorker's, and skip on the dev server. It leaves
dist/ a test-mode build; its Dockerfile.dockerignore keeps dist/ out of the image, whose
build stays plain. A direct `pnpm playwright test` stays on the Vite dev
server.

The others come after the apps'. A Python project is installed (uv), and for
the MCP server and the moves both apps' backends too: the one's suite runs them, the other's
their migrations. Then comes its pytest, which waits for its service by itself. Of a React
library the npm deps and the
browser are installed, as a frontend's are, and then come its unit tests (Vitest).

--backend-args, --frontend-args and --workers are for the suites backend and
frontend alone. Core's three run whole, its frontend's on the one worker of
their configs, and so do the others: they are over in a minute or two.

The build cache (--build-cache, or BUILD_CACHE=true, which CI sets) restores
the pnpm store of a frontend or of a React library before the install and uploads it
after a miss, keyed on its pnpm-lock.yaml. scripts/build-cache-get.sh and -put.sh are
copies of the Jenkins chart's (HomelabAppsDeploy, jenkins/chart/scripts/).

Playwright's worker count is --workers, or PLAYWRIGHT_WORKERS, which CI sets
where the library's fixed run-suite flags leave it no --workers; with neither,
the Playwright config's.

Output modes:
  simple  — progress indicators, captured output, a summary and test_results.md
            with each suite's passed/failed/skipped counts (default)
  full    — streamed output, and SUITE_RESULT markers from the JUnit XML
            reports in --junitxml-dir (for CI)

Each test run writes a JUnit XML report, in either mode: into --junitxml-dir
when given, <suite>.xml, into a temporary directory otherwise.
The counts come from those reports.
"""

import argparse
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import NamedTuple

from . import ALL_SUITES, APPS, OTHERS, RESULTS_FILE, SCRIPTS_DIR
from .display import (
    is_full_mode,
    progress_end,
    progress_skip,
    progress_start,
    run_with_pager,
    set_full_mode,
)
from .junit import Counts, format_counts, report_counts
from .process import run, run_streamed, run_tracked

APP_NAME = "PilotApp"

# The backend requires Python 3.13 (e.g. queue.ShutDown). Pin its uv venv to
# python3.13 when that interpreter is on PATH; in CI the base image's default
# python is already 3.13 (the binary may be absent by that name), so we skip it.
HAS_PYTHON313 = shutil.which("python3.13") is not None

# The cache key is <prefix>-<sha256 of the lockfile>.tgz, so one prefix serves
# every project: the same lockfile makes the same store.
BUILD_CACHE_PREFIX = "pnpm"


class StepResult(NamedTuple):
    step: str
    ok: bool
    detail: str
    peak_mb: float | None
    # A test run (pytest, Vitest, Playwright): what finds the failed tests its output
    # names. Its counts come from its JUnit report, and are None when it wrote none (a
    # crash, a timeout).
    failed_tests: Callable[[str], list[str]] | None = None
    counts: Counts | None = None


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        description=f"Run the {APP_NAME} test suites: each app's backend's, its frontend's unit "
                    "tests, and its Playwright tests, once on a test-mode build under "
                    "`vite preview`, and those of the libraries and the moves.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""\
examples:
  %(prog)s --suite backend
  %(prog)s --suite backend --backend-args "tests/test_foo.py -k bar"
  %(prog)s --suite frontend-unit
  %(prog)s --suite frontend --frontend-args "tests/e2e/foo.spec.ts"
  %(prog)s --suite core-backend,core-frontend-unit,core-frontend
  %(prog)s --max-failures 10
  %(prog)s --suite backend --junitxml-dir results   # keep the JUnit XML reports
  %(prog)s --suite backend --output-mode full --junitxml-dir /work/results --retries 2   # as CI runs it""",
    )
    parser.add_argument(
        "--suite", default=",".join(ALL_SUITES),
        help=f"Comma-separated suites: {', '.join(ALL_SUITES)} (default: all)",
    )
    parser.add_argument("--backend-args", default="",
                        help='Extra pytest arguments for the suite backend '
                             '(e.g., "tests/test_foo.py -k bar")')
    parser.add_argument("--frontend-args", default="",
                        help='Extra playwright arguments for the suite frontend, a selection of '
                             'spec files among them (e.g., "tests/foo.spec.ts"), for the run on '
                             'the test-mode build')
    parser.add_argument("--max-failures", type=int, default=None,
                        help="Max failures before stopping (pytest --maxfail / vitest --bail / "
                             "playwright --max-failures)")
    parser.add_argument("--retries", type=int, default=None,
                        help="Playwright retry count for failed tests (default: Playwright config)")
    parser.add_argument("--workers", type=int,
                        default=os.environ.get("PLAYWRIGHT_WORKERS"),
                        help="Playwright parallel worker count of the suite frontend (default: "
                             "PLAYWRIGHT_WORKERS when set, as CI sets it, else Playwright config)")
    parser.add_argument("--output-mode", choices=["simple", "full"], default="simple",
                        help="Output mode: simple (progress, a summary with each suite's "
                             "counts, test_results.md) or full (streamed output, and "
                             "SUITE_RESULT markers when --junitxml-dir is given, for CI)")
    parser.add_argument("--junitxml-dir", default=None,
                        help="Directory to keep the JUnit XML reports in, <suite>.xml, in either "
                             "output mode (default: a temporary directory)")
    parser.add_argument("--build-cache", action="store_true",
                        default=os.environ.get("BUILD_CACHE") == "true",
                        help="Restore the pnpm store from the Jenkins build cache and "
                             "upload it after a miss (default: on when BUILD_CACHE=true, as in CI)")
    args = parser.parse_args(argv)

    args.suites = [s.strip() for s in args.suite.split(",") if s.strip()]
    for s in args.suites:
        if s not in ALL_SUITES:
            parser.error(f"Unknown suite: {s!r}. Choose from: {', '.join(ALL_SUITES)}")
    if not args.suites:
        parser.error("--suite requires at least one suite")

    args.full = args.output_mode == "full"

    # Absolute: each suite runs in the folder of its own project.
    if args.junitxml_dir:
        args.junitxml_dir = str(Path(args.junitxml_dir).resolve())
        Path(args.junitxml_dir).mkdir(parents=True, exist_ok=True)

    return args


# ---------------------------------------------------------------------------
# Command helpers
# ---------------------------------------------------------------------------

def _run_cmd(cmd, *, cwd, timeout=120, env=None):
    """Run a test command, choosing streamed or tracked based on output mode.

    Returns ``(ok, detail, peak_mb)`` — in full mode *detail* is always
    empty and *peak_mb* is always None.
    """
    if is_full_mode():
        ok = run_streamed(cmd, cwd=cwd, timeout=timeout, env=env)
        return ok, "", None
    ok, detail, peak_mb = run_tracked(cmd, cwd=cwd, timeout=timeout, env=env)
    return ok, detail, peak_mb


def _install_cmd(cmd, *, cwd, timeout=120, env=None):
    """Run an install/build command (no memory tracking).

    Returns ``(ok, detail)`` — in full mode *detail* is always empty.
    """
    if is_full_mode():
        ok = run_streamed(cmd, cwd=cwd, timeout=timeout, env=env)
        return ok, ""
    return run(cmd, cwd=cwd, timeout=timeout, env=env)


# ---------------------------------------------------------------------------
# Build cache
# ---------------------------------------------------------------------------

def _pnpm_store_path(folder):
    """The store the pnpm of the project in the folder installs into, or None if pnpm
    can't say."""
    try:
        result = subprocess.run(
            ["pnpm", "store", "path"], cwd=folder, capture_output=True, text=True, timeout=60,
        )
    except subprocess.TimeoutExpired:
        return None
    path = result.stdout.strip()
    return path if result.returncode == 0 and path else None


def _build_cache(action, folder, store_path):
    """Get or put the pnpm store. A failure only costs time, so it is no step result."""
    script = SCRIPTS_DIR / f"build-cache-{action}.sh"
    ok, _detail = _install_cmd(
        ["sh", str(script), BUILD_CACHE_PREFIX, "pnpm-lock.yaml", store_path],
        cwd=folder, timeout=300,
    )
    return ok


# ---------------------------------------------------------------------------
# Python: a backend, the MCP server, a library or the moves
# ---------------------------------------------------------------------------

def _install_python(suite, folder, results):
    """Install the uv venv of the suite's project and record it. Returns success."""
    col = progress_start(f"Installing {suite} dependencies")
    if folder.is_dir():
        cmds = [["uv", "sync", "--locked"] + (["--python", "python3.13"] if HAS_PYTHON313 else [])]
        ok, detail = True, ""
        for cmd in cmds:
            ok, detail = _install_cmd(cmd, cwd=folder, timeout=600)
            if not ok:
                break
        progress_end(ok, col)
        results.append(StepResult(f"{suite} install", ok, detail, None))
        return ok
    progress_end(False, col)
    results.append(
        StepResult(f"{suite} install", False, f"Directory not found: {folder}", None))
    return False


def _run_pytest(args, report_dir, suite, folder, extra, results):
    """Run the suite's pytest in its project's folder and record it.

    Returns success.
    """
    col = progress_start(f"Running {suite} tests")
    report = report_dir / f"{suite}.xml"
    report.unlink(missing_ok=True)
    pytest_cmd = ["uv", "run", "pytest", "-v", "--tb=short", f"--junitxml={report}"]
    if args.max_failures is not None:
        pytest_cmd.append(f"--maxfail={args.max_failures}")
    pytest_cmd.extend(extra)
    ok, detail, peak_mb = _run_cmd(pytest_cmd, cwd=folder, timeout=2700)
    progress_end(ok, col)
    results.append(StepResult(f"{suite} pytest", ok, detail, peak_mb,
                              failed_tests=_extract_pytest_failures,
                              counts=report_counts(report)))
    return ok


# ---------------------------------------------------------------------------
# TypeScript: a frontend, or a React library
# ---------------------------------------------------------------------------

def _skip(steps, why, results):
    """Record the steps that do not run, since one before them failed."""
    for step in steps:
        progress_skip(progress_start(f"Running {step}"))
        results.append(StepResult(step, False, f"Skipped ({why})", None))


def _install_npm(args, name, folder, results):
    """Install the npm deps of the project in the folder, through the build cache when it
    is on, and record it.

    Returns success.
    """
    cache_store = None
    cache_hit = False
    if args.build_cache:
        col = progress_start("Restoring pnpm store from build cache")
        cache_store = _pnpm_store_path(folder)
        cache_hit = bool(cache_store) and _build_cache("get", folder, cache_store)
        if cache_hit:
            progress_end(True, col)
        else:
            progress_skip(col)

    # Each is a standalone pnpm project (its own lockfile), not a
    # workspace member — install it in its own directory.
    col = progress_start(f"Installing {name} dependencies")
    pnpm_install = ["pnpm", "install", "--frozen-lockfile", "--config.confirmModulesPurge=false"]
    ok, detail = _install_cmd(pnpm_install, cwd=folder, timeout=600)
    frozen_ok = ok
    if not ok:
        ok, detail = _install_cmd(
            ["pnpm", "install", "--config.confirmModulesPurge=false"],
            cwd=folder, timeout=600,
        )
    progress_end(ok, col)
    results.append(StepResult(f"{name} install", ok, detail, None))

    # Only a frozen install's store is the one the lockfile's hash names.
    if cache_store and frozen_ok and not cache_hit:
        col = progress_start("Uploading pnpm store to build cache")
        progress_end(_build_cache("put", folder, cache_store), col)

    return ok


def _install_browser(name, folder, results):
    """Install the Chromium build the installed Playwright pins, for the unit tests and for
    Playwright, and record it.

    A no-op when it is already in the browser cache. The CI validation image carries no
    browser, so every CI run downloads it. The suites run without it too, and go red by
    themselves.
    """
    col = progress_start(f"Installing {name} browser")
    ok, detail = _install_cmd(
        ["pnpm", "playwright", "install", "chromium"], cwd=folder, timeout=900
    )
    progress_end(ok, col)
    results.append(StepResult(f"{name} browser", ok, detail, None))


def _generate_and_run_vitest(args, report_dir, app, results):
    """Generate the API client and run the unit tests, recording each step.

    Returns success.
    """
    col = progress_start(f"Generating {app.frontend} API client")
    ok, detail = _install_cmd(
        ["pnpm", "generate:api:build"], cwd=app.folder / "frontend", timeout=300
    )
    progress_end(ok, col)
    results.append(StepResult(f"{app.frontend} API client", ok, detail, None))
    if not ok:
        _skip([f"{app.frontend} unit"], "API client failed", results)
        return False
    return _run_vitest(
        args, report_dir, app.frontend_unit, app.frontend, app.folder / "frontend", results
    )


def _build_and_run_playwright(args, report_dir, app, extra, results):
    """Build the frontend in test mode and run Playwright on the build, recording each step.

    Returns success.
    """
    # Build (generates the API client + routes, runs check, vite build)
    # in test mode, for the preview.
    col = progress_start(f"Building {app.frontend} (test mode)")
    ok, detail = _install_cmd(
        ["pnpm", "build"], cwd=app.folder / "frontend", timeout=900,
        env={**os.environ, "VITE_TEST_MODE": "true"},
    )
    progress_end(ok, col)
    results.append(StepResult(f"{app.frontend} build", ok, detail, None))
    if not ok:
        _skip([f"{app.frontend} playwright"], "build failed", results)
        return False
    return _run_playwright(args, report_dir, app, extra, results)


def _run_vitest(args, report_dir, suite, name, folder, results):
    """Run the unit tests of the project in the folder, in Node and in the Playwright
    browser, and record it.

    Returns success.
    """
    report = report_dir / f"{suite}.xml"
    report.unlink(missing_ok=True)
    cmd = ["pnpm", "test:unit", "--reporter=default", "--reporter=junit",
           f"--outputFile.junit={report}"]
    if args.max_failures is not None:
        cmd.append(f"--bail={args.max_failures}")

    col = progress_start(f"Running {name} unit tests")
    ok, detail, peak_mb = _run_cmd(cmd, cwd=folder, timeout=2700)
    progress_end(ok, col)
    results.append(StepResult(f"{name} unit", ok, detail, peak_mb,
                              failed_tests=_extract_vitest_failures,
                              counts=report_counts(report)))
    return ok


# ---------------------------------------------------------------------------
# Playwright
# ---------------------------------------------------------------------------

def _run_playwright(args, report_dir, app, extra, results):
    """Run Playwright on the test-mode build under `vite preview` and record it.

    Returns success.
    """
    cmd = ["pnpm", "playwright", "test", "--reporter=list,junit"]
    if args.max_failures is not None:
        cmd.append(f"--max-failures={args.max_failures}")
    if args.retries is not None:
        cmd.append(f"--retries={args.retries}")
    report = report_dir / f"{app.frontend}.xml"
    report.unlink(missing_ok=True)
    env = {
        **os.environ,
        "PLAYWRIGHT_PREVIEW_MODE": "true",
        "PLAYWRIGHT_BACKEND_LOG_STREAM": "true",
        "PLAYWRIGHT_JUNIT_OUTPUT_NAME": str(report),
    }
    cmd.extend(extra)

    col = progress_start(f"Running {app.frontend} playwright tests")
    ok, detail, peak_mb = _run_cmd(cmd, cwd=app.folder / "frontend", timeout=3600, env=env)
    progress_end(ok, col)
    results.append(StepResult(f"{app.frontend} playwright", ok, detail, peak_mb,
                              failed_tests=_extract_playwright_failures,
                              counts=report_counts(report)))
    return ok


# ---------------------------------------------------------------------------
# Suite orchestration
# ---------------------------------------------------------------------------

def _test_frontend(args, report_dir, app, extra, results):
    """Install the frontend once and run those of its suites that are selected, the second
    whatever became of the first.

    Returns success.
    """
    frontend = app.folder / "frontend"
    if not frontend.is_dir():
        col = progress_start(f"Installing {app.frontend} dependencies")
        progress_end(False, col)
        results.append(StepResult(f"{app.frontend} install", False,
                                  f"Directory not found: {frontend}", None))
        return False

    unit, playwright = (suite in args.suites for suite in (app.frontend_unit, app.frontend))
    if not _install_npm(args, app.frontend, frontend, results):
        _skip(([f"{app.frontend} unit"] if unit else [])
              + ([f"{app.frontend} build", f"{app.frontend} playwright"] if playwright else []),
              "install failed", results)
        return False
    _install_browser(app.frontend, frontend, results)

    ok = True
    if unit:
        ok = _generate_and_run_vitest(args, report_dir, app, results)
    if playwright:
        # Each worker has the app's page in theirs (apps/projects/frontend/tests/support/shell.ts).
        beside = [
            _install_npm(args, other.frontend, other.folder / "frontend", results)
            for other in app.beside
        ]
        if not all(beside):
            _skip([f"{app.frontend} build", f"{app.frontend} playwright"],
                  "install failed", results)
            return False
        ok = _build_and_run_playwright(args, report_dir, app, extra, results) and ok
    return ok


def _test_app(args, report_dir, app, extra_args, results):
    """Run the app's selected suites and what they need, recording each step.

    Returns success.
    """
    all_ok = True
    backend = app.folder / "backend"

    # --- Backend install (for the frontend's Playwright suite too, whose harness
    #     boots the backend per worker) ---
    backend_installed = False
    if {app.backend, app.frontend}.intersection(args.suites):
        backend_installed = all_ok = _install_python(app.backend, backend, results)
        for other in app.beside:
            all_ok = _install_python(other.backend, other.folder / "backend", results) and all_ok

    # --- Service readiness (app hook) ---
    wait_script = backend / "scripts" / "wait-for-services.py"
    if backend_installed and wait_script.is_file():
        col = progress_start(f"Waiting for {app.backend} services")
        ok, detail = _install_cmd(
            ["uv", "run", "python", str(wait_script)], cwd=backend, timeout=300
        )
        progress_end(ok, col)
        results.append(StepResult(f"{app.backend} services", ok, detail, None))
        all_ok = all_ok and ok

    # --- Backend tests ---
    if app.backend in args.suites:
        if not backend_installed:
            _skip([f"{app.backend} pytest"], "install failed", results)
        else:
            extra = extra_args.get(app.backend, [])
            all_ok = _run_pytest(args, report_dir, app.backend, backend, extra, results) and all_ok

    # --- Frontend ---
    if {app.frontend_unit, app.frontend}.intersection(args.suites):
        extra = extra_args.get(app.frontend, [])
        all_ok = _test_frontend(args, report_dir, app, extra, results) and all_ok

    return all_ok


def _test_other(args, report_dir, project, results):
    """Run the suite of the MCP server, a library or the moves where it is selected,
    recording each step.

    Returns success.
    """
    if project.suite not in args.suites:
        return True
    if project.is_react:
        if not _install_npm(args, project.suite, project.folder, results):
            _skip([f"{project.suite} unit"], "install failed", results)
            return False
        _install_browser(project.suite, project.folder, results)
        return _run_vitest(
            args, report_dir, project.suite, project.suite, project.folder, results
        )
    installed = [_install_python(project.suite, project.folder, results)]
    installed += [
        _install_python(app.backend, app.folder / "backend", results) for app in project.beside
    ]
    if not all(installed):
        _skip([f"{project.suite} pytest"], "install failed", results)
        return False
    return _run_pytest(args, report_dir, project.suite, project.folder, [], results)


def run_tests(args, report_dir):
    """Run test steps for selected suites. Returns (exit_code, results).

    results is a list of StepResult; the test runs write their JUnit XML
    reports into report_dir. exit_code is 1 when an install that a selected
    suite needs fails or its directory is missing, the service wait fails, or
    the API client, the frontend build or a test run fails: CI reads only the
    exit code, so a suite whose tests never ran must not pass.
    """
    results = []
    workers = [] if args.workers is None else [f"--workers={args.workers}"]
    extra_args = {
        "backend": shlex.split(args.backend_args),
        "frontend": workers + shlex.split(args.frontend_args),
    }
    passed = [_test_app(args, report_dir, app, extra_args, results) for app in APPS]
    passed += [_test_other(args, report_dir, project, results) for project in OTHERS]
    return 0 if all(passed) else 1, results


# ---------------------------------------------------------------------------
# JUnit XML → SUITE_RESULT markers
# ---------------------------------------------------------------------------

def _emit_suite_results(junitxml_dir):
    """Parse JUnit XML files and emit SUITE_RESULT markers for CI."""
    xml_dir = Path(junitxml_dir)
    if not xml_dir.is_dir():
        return

    for xml_file in sorted(xml_dir.glob("*.xml")):
        counts = report_counts(xml_file) or Counts(0, 0, 0)
        print(f"===SUITE_RESULT:{xml_file.stem}:{counts.passed}:{counts.failed}:"
              f"{counts.skipped}===", flush=True)


# ---------------------------------------------------------------------------
# Output formatting (simple mode)
# ---------------------------------------------------------------------------

def _extract_pytest_failures(detail):
    return [line.strip() for line in detail.splitlines() if line.strip().startswith("FAILED ")]


def _extract_vitest_failures(detail):
    return [line.strip() for line in detail.splitlines() if line.strip().startswith("FAIL ")]


def _extract_playwright_failures(detail):
    failed = []
    for line in detail.splitlines():
        stripped = line.strip()
        if "test-results/" in stripped:
            continue
        if "›" in stripped and ("✘" in stripped or "[chromium]" in stripped):
            failed.append(stripped)
        elif stripped.endswith(" failed") and stripped.split()[0].isdigit():
            failed.append(stripped)
    return failed


def _format_mem(peak_mb):
    if peak_mb is not None and peak_mb > 0:
        return f" [{peak_mb:,.0f} MB peak]"
    return ""


def _format_suite_counts(steps):
    """A line per test run with its passed/failed/skipped counts, under a header."""
    return [f"  {s.step}: {format_counts(s.counts)}" for s in steps if s.failed_tests]


def _format_failure(s):
    """A failed step's lines in the summary: the failed tests its output names, when it
    names any."""
    lines = []
    mem = _format_mem(s.peak_mb)
    if "Skipped" in s.detail:
        lines.append(f"  {s.step}: {s.detail}")
    elif s.failed_tests:
        extracted = s.failed_tests(s.detail)
        for line in extracted:
            lines.append(f"  {line}")
        if not extracted:
            lines.append(f"  {s.step}: failed{mem} (see test_results.md)")
        elif mem:
            lines.append(f"  {mem.strip()}")
    else:
        lines.append(f"  {s.step}: FAILED (see test_results.md)")
    return lines


def format_summary(all_results):
    lines = []
    any_failure = False

    for app_name, steps in all_results:
        failures = [s for s in steps if not s.ok]
        if failures:
            any_failure = True
            lines.append(f"\n{app_name}: FAILURES")
            for s in failures:
                lines.extend(_format_failure(s))
        else:
            mem_parts = [f"{s.step}{_format_mem(s.peak_mb)}" for s in steps]
            lines.append(f"\n{app_name}: all passed ({', '.join(mem_parts)})")

        suite_counts = _format_suite_counts(steps)
        if suite_counts:
            lines.append(f"\n{app_name}: test counts")
            lines.extend(suite_counts)

    if not any_failure:
        lines.append("\nAll steps passed.")

    return "\n".join(lines) + "\n"


def format_app_detailed(app_name, steps):
    lines = [f"## {app_name}\n"]
    for s in steps:
        status = "PASS" if s.ok else "FAIL"
        counts = f" ({format_counts(s.counts)})" if s.failed_tests else ""
        lines.append(f"### {s.step}: {status}{counts}{_format_mem(s.peak_mb)}\n")
        if not s.ok and s.detail and "Skipped" not in s.detail:
            lines.append("```")
            lines.extend(s.detail.splitlines())
            lines.append("```\n")
        elif not s.ok:
            lines.append(f"{s.detail}\n")
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# Entry points
# ---------------------------------------------------------------------------

def main(argv=None):
    args = parse_args(argv)
    set_full_mode(args.full)

    # The test runs always write JUnit XML reports, for the counts; without
    # --junitxml-dir they go to a directory that lives as long as the run.
    with tempfile.TemporaryDirectory(prefix="run-suite-") as tmp:
        exit_code, steps = run_tests(args, Path(args.junitxml_dir or tmp))

    if is_full_mode():
        # Full mode: emit SUITE_RESULT markers from the kept JUnit XML
        if args.junitxml_dir:
            col = progress_start("Exporting test results")
            _emit_suite_results(args.junitxml_dir)
            progress_end(True, col)
    else:
        # Simple mode: write test_results.md and print the summary, with counts
        RESULTS_FILE.write_text("# Test Results\n\n")
        with RESULTS_FILE.open("a") as f:
            f.write(format_app_detailed(APP_NAME, steps))
        print(f"\nDetailed results written to {RESULTS_FILE}", file=sys.stderr)
        print(format_summary([(APP_NAME, steps)]))

    sys.exit(exit_code)


def cli():
    run_with_pager(main)
