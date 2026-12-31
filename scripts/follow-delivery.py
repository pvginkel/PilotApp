#!/usr/bin/env python3
"""Follows what a push started to its end: the builds and the roll on pilot-dev.

Usage, from anywhere in the repository that was pushed, PilotApp or PilotDeploy:
    scripts/follow-delivery.py [<commit> | <range>]
    scripts/follow-delivery.py --build <n>

The run loop's driver runs it after a push (`follow` in .aiworkflowrc's
[delivery] table, docs/slice-delivery.md § Following a build), on the commit in
DEV_PUSH_COMMIT and the range in DEV_PUSH_RANGE. A session that pushes by hand
names the range it pushed, or leaves it out for the one commit at HEAD.
`--build` reads one PilotApp/Build-Main build as if it were all that Jenkins
holds of the push.

- PilotApp: PilotApp/Build-Main, and the pin commit of a green build into Argo
  CD; then AaC/PilotApp, the architecture model's job.
- PilotDeploy: each commit of the range into Argo CD, the newest first, since
  the tracker goes by a commit's own diff and a commit of docs may stand on one
  of the chart's; then AaC/PilotDeployDev, the model's job. An empty commit has
  Argo CD run again what it stands on, so it is that which is followed.

Of a job it asks Jenkins for every build there is, and goes by those that carry
the commit: checked out at it, or at one that stands on it, whoever started
them. The first of these that there is says how the push ended:

1. The first one that no newer one superseded, where it is green and skipped its
   work (scripts/build-parts.py): the push gave it nothing to build, whatever the
   builds after it do.
2. The newest green one that did its work. Build-Main's is followed into Argo CD.
3. One that runs, or waits in the queue. It is waited for until its time is over,
   again where the tracker broke off, and Jenkins is asked again. A push that no
   build carries yet is given two minutes for one.
4. A green one further on that skipped its work. It does not count after a red
   build of the very commit. That one ran because it had work to do, and a build
   skips after it only where the work is out of the tree again.
5. The newest red one of the very commit. Where that commit has none, as after a
   newer build superseded its own, it is the first red one that carries it.

So it can be run again on the same commit at any time, and a red build is passed
over once somebody built it again. `track_build.py` does each wait, the roll
into Argo CD and the diagnosis.

The tests that failed in a red PilotApp/Build-Main go into the file
DEV_FAILED_TESTS names, one a line, by the names `kc project test` takes in
DEV_RERUN_TESTS (docs/suites.md § A test's name). They are the whole of what is
red or there is no list: none is written where a stage that is no suite is red, or
Core's, the MCP server's, a library's of libs/ or the moves', whose suites
`kc project test` runs whole alone, where a red suite reported no failed test, as one
that was killed or never started, where Playwright or the unit suite met an error that belongs to no test, or where
AaC/PilotApp is known to be red too. Then the logs say what failed, which are in DEV_DELIVERY_DIR, a red
suite's own among them.

Exit status:
    0  delivered: every build green and the stage rolled, or nothing to roll
    1  a build is red. The last line says which, and whether it is the
       architecture model's alone, behind a stage that does run the push
    2  the roll failed or never came, or a green build rolled nothing
    3  it could not tell: Jenkins or the cluster did not answer, no build of the
       commit appeared, one still runs at the end of its time, which the last
       line names, it was not over within 2 h 45 min, or something this did not
       foresee. A build that ended before its checkout has no commit in
       Jenkins, so it can be any push's: each that may be this one's is named,
       and its console kept in DEV_DELIVERY_DIR. Where no build says how the
       push ended, the last line has the empty commit that gets it another
"""

from __future__ import annotations

import base64
import http.client
import json
import os
import re
import signal
import subprocess
import sys
import time
import traceback
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, NamedTuple

GREEN, RED, NO_ROLL, UNTOLD = 0, 1, 2, 3

SAID = {
    GREEN: "delivered",
    RED: "a build is red",
    NO_ROLL: "the roll failed or never came",
    UNTOLD: "it could not tell",
}

ROLLED = {0: GREEN, 5: NO_ROLL, 6: NO_ROLL, 7: NO_ROLL, 8: GREEN}
"""What track_build.py's exits say of a roll; any other could not tell. Its 8 is
a stage that rolled the commit and is unhealthy by a CronJob's run from before,
which its summary says and the push did not cause."""

RUNS_IT = re.compile(r"^Result: (?:rolled|.+ rolled the commit) ", re.MULTILINE)
"""How the tracker's report says that an Application runs what a build handed to
it. Its exit is 0 too where the build handed nothing over."""

BUILD_MAIN = "PilotApp/Build-Main"
APP_MODEL = "AaC/PilotApp"
DEPLOY_MODEL = "AaC/PilotDeployDev"

WHOLE = 9900
"""How many seconds the follow has in all, whatever hangs. The driver ends a
command after three hours, and it ends before that by itself, with a 3. The driver
runs a 3 once more, so what hangs both times costs twice this."""

BUILD_WAIT = 7800
"""How many seconds a wait for a build of PilotApp's has. The longest is for one
that a newer build supersedes in its last minute: 120 s until it appears, the
Jenkinsfile's 60-minute cap and the newer one's, with eight minutes over."""

APPEAR_WAIT = 120
"""How many seconds a build has to appear in."""

ROLL_WAIT = 900
"""How many seconds a roll has: the 120 s Argo CD may take to see the commit and
its ten-minute roll deadline, with three minutes over. A model's build, which
takes one minute, has as many."""

GIT_WAIT = 120
JENKINS_WAIT = 60
"""How many seconds one question to git has, and one read of Jenkins."""

SYNC_PAUSE = 60
"""How many seconds lie between two looks at a sync that failed and is to be run
again."""

PATIENCE = 120
PAUSE = 10
"""For how many seconds a read that Jenkins does not answer is made again, which is
how long the tracker makes its own again, and those between two tries."""

BUILD_AGAIN = "Build it again: the last push's build was lost"
"""The message of the empty commit that has a lost build made again."""

ON_DEV = ("chart", "config/dev", "terraform")
"""What of PilotDeploy the stage is made from."""

SUPERSEDED = re.compile(r"Superseded by #(\d+)")
"""The cause Jenkins gives a build that a newer one ended."""

SUITES = {
    "Test backend (1 of 2)": "pilot-backend-validation",
    "Test backend (2 of 2)": "pilot-backend-2-validation",
    "Test frontend": "pilot-frontend-validation",
    "Test frontend-unit": "pilot-frontend-unit-validation",
    "Test core": "pilot-core-validation",
    "Test mcp": "pilot-mcp-validation",
    "Test pilot-platform": "pilot-platform-validation",
    "Test pilot-ui": "pilot-ui-validation",
    "Test pilot-core-frame": "pilot-core-frame-validation",
    "Test pilot-agents-ui": "pilot-agents-ui-validation",
    "Test moves": "pilot-moves-validation",
}
"""The stages of the Jenkinsfile whose suites report to Jenkins, each with the
Job that names its artifacts' folder. Those that run in the build's own pod do not:
the tests of the repository's own scripts, the sidecar's, the collector's, the
editors' proxy's, and those of the client packages, pilot-dsl and pilot-scenario."""

LEFT_OUT = "NOT_EXECUTED"
"""What Jenkins gives of a stage that its `when` left out: one of a part that the build
did not run (scripts/build-parts.py)."""

SKIPPED_STAGE = re.compile(
    r'^(?:\[\S+\] )?Stage "(.+)" skipped due to earlier failure', re.MULTILINE
)
"""A stage that a red one before it left out, which Jenkins gives as failed too."""

OF_NO_TEST = re.compile(
    r"errors? (?:was|were) not a part of any test"
    r"|Failed Suites \d|Vitest caught \d+ unhandled error"
)
"""How a suite's own output counts the errors that are no test's: Playwright's, which
its report leaves out, and Vitest's, a file that does not load or a hook that fails,
whose report gives each as a case under the file's name or the describe's, and an error
that nothing caught."""

FAILING = ("FAILED", "REGRESSION")


class Failed(Exception):
    """What stands in the way of an answer."""


class Push(NamedTuple):
    """What was pushed: the repository, the commit at its head and every commit,
    the newest first; and the one build that is read in place of all, if any."""

    repo: Path
    commit: str
    commits: list[str]
    build: int | None = None


class Build(NamedTuple):
    """A build of a job's, as Jenkins has it."""

    number: int
    result: str | None
    """None for one that runs, or waits in the queue."""
    commit: str
    """What it checked out; empty where it has not, or ended before it did."""
    superseded_by: int | None
    skipped: bool
    """Whether it is green for having had nothing to do."""

    @property
    def worked(self) -> bool:
        return self.result == "SUCCESS" and not self.skipped

    @property
    def red(self) -> bool:
        ended_so = self.result not in (None, "SUCCESS")
        return ended_so and self.superseded_by is None


class Verdict(NamedTuple):
    """How a push ended, in this script's exits and in words, and the red build
    where it is one."""

    end: int
    said: str
    red: Build | None = None


def _say(text: str) -> None:
    print(f"follow-delivery: {text}", flush=True)


# -- the repository that was pushed -------------------------------------------


def _ask_git(repo: Path, *arguments: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(repo), *arguments],
        capture_output=True,
        text=True,
        check=False,
        timeout=GIT_WAIT,
    )


def _git(repo: Path, *arguments: str) -> str:
    result = _ask_git(repo, *arguments)
    if result.returncode != 0:
        raise Failed(f"git {arguments[0]} failed in {repo}: {result.stderr.strip()}")
    return result.stdout.strip()


def _push(named: str | None) -> Push:
    top = _git(Path.cwd(), "rev-parse", "--show-toplevel")
    repo = Path(os.environ.get("DEV_PUSH_REPO") or top)
    pushed = (
        named
        or os.environ.get("DEV_PUSH_RANGE")
        or os.environ.get("DEV_PUSH_COMMIT")
        or "HEAD"
    )
    if ".." in pushed:
        commits = _git(repo, "rev-list", pushed, "--").split()
        if not commits:
            raise Failed(f"{pushed} holds no commit")
    else:
        commits = [_git(repo, "rev-parse", "--verify", f"{pushed}^{{commit}}")]
    return Push(repo, commits[0], commits)


def _have(repo: Path, commit: str) -> None:
    """Has the clone hold a commit, which may have come after its last fetch."""
    if _ask_git(repo, "cat-file", "-e", f"{commit}^{{commit}}").returncode != 0:
        _git(repo, "fetch", "--quiet", "origin", commit)


def _carries(push: Push, commit: str) -> bool:
    """Whether a commit is the pushed one or stands on it."""
    _have(push.repo, commit)
    stands = ("merge-base", "--is-ancestor", push.commit, commit)
    return _ask_git(push.repo, *stands).returncode == 0


# -- Jenkins and the tracker --------------------------------------------------


def _out() -> Path:
    """The folder of this run's files."""
    folder = os.environ.get("DEV_DELIVERY_DIR")
    out = Path(folder) if folder else Path(__file__).parents[1] / "tmp" / "delivery"
    out.mkdir(parents=True, exist_ok=True)
    return out


def _jenkins(path: str) -> bytes:
    """What Jenkins answers, asked again for PATIENCE where it does not."""
    account = f"{os.environ['JENKINS_USER']}:{os.environ['JENKINS_TOKEN']}"
    basic = base64.b64encode(account.encode()).decode()
    request = urllib.request.Request(
        f"{os.environ['JENKINS_URL'].rstrip('/')}/{path}",
        headers={"Authorization": f"Basic {basic}"},
    )
    until = time.monotonic() + PATIENCE
    while True:
        try:
            with urllib.request.urlopen(request, timeout=JENKINS_WAIT) as response:
                answer: bytes = response.read()
                return answer
        except (OSError, http.client.HTTPException) as error:
            refused = isinstance(error, urllib.error.HTTPError) and error.code < 500
            if refused or time.monotonic() >= until:
                raise
            _say(f"Jenkins does not answer, and is asked again: {error}")
        time.sleep(PAUSE)


def _path(job: str, number: int | None = None) -> str:
    folders = "/".join(f"job/{part}" for part in job.split("/"))
    return folders if number is None else f"{folders}/{number}"


def _checked_out(build: dict[str, Any], repo: Path) -> str:
    """The commit a build checked out of the repository, beside its library's."""
    for action in build["actions"]:
        urls = [url.removesuffix(".git") for url in action.get("remoteUrls", [])]
        if any(url.endswith(f"/{repo.name}") for url in urls):
            commit: str = action["lastBuiltRevision"]["SHA1"]
            return commit
    return ""


def _read(build: dict[str, Any], repo: Path) -> Build:
    causes = [each for action in build["actions"] for each in action.get("causes", [])]
    said = " ".join(cause["shortDescription"] for cause in causes)
    superseded = SUPERSEDED.search(said)
    result = None if build["building"] else build["result"]
    description = build["description"] or ""
    return Build(
        number=build["number"],
        result=result,
        commit=_checked_out(build, repo),
        superseded_by=int(superseded[1]) if superseded else None,
        skipped=result == "SUCCESS" and description.startswith("Skipped:"),
    )


BUILDS = (
    "inQueue,nextBuildNumber,allBuilds[number,result,building,description,"
    "actions[lastBuiltRevision[SHA1],remoteUrls,causes[shortDescription]]]"
)


def _builds(job: str, repo: Path) -> list[Build]:
    """Every build that Jenkins holds of a job, the newest first, one that waits
    in the queue among them."""
    known = json.loads(_jenkins(f"{_path(job)}/api/json?tree={BUILDS}"))
    builds = [_read(build, repo) for build in known["allBuilds"]]
    if known["inQueue"]:
        builds.append(Build(known["nextBuildNumber"], None, "", None, False))
    return sorted(builds, key=lambda build: -build.number)


def _track(*arguments: str, seconds: float) -> tuple[int, str]:
    """One wait of the tracker's, its progress and its report passed through: what
    its exit says of a roll, and the report."""
    command = ["track_build.py", *arguments, "--log-dir", str(_out())]
    _say(" ".join(command[:-2]))
    try:
        result = subprocess.run(
            command, stdout=subprocess.PIPE, text=True, check=False, timeout=seconds
        )
    except subprocess.TimeoutExpired:
        _say(f"the tracker did not end within {seconds:g} s")
        return UNTOLD, ""
    print(result.stdout, flush=True)
    return ROLLED.get(result.returncode, UNTOLD), result.stdout


# -- how a push ended, by the builds of a job ---------------------------------


def _carrying(job: str, push: Push) -> list[Build]:
    """The builds that carry the push, the newest first. One that runs and has
    checked out nothing yet may, so it is among them."""
    builds = _builds(job, push.repo)
    if push.build is not None:
        return [build for build in builds if build.number == push.build]
    return [
        build
        for build in builds
        if (_carries(push, build.commit) if build.commit else build.result is None)
    ]


def _skipped_first(builds: list[Build]) -> bool:
    """Whether the first build that no newer one superseded skipped its work: the
    push gave it nothing to build."""
    lasted = [build for build in builds if build.superseded_by is None]
    return bool(lasted) and lasted[-1].skipped


def _ended(job: str, push: Push, seconds: int) -> list[Build]:
    """The builds that carry the push, once they say how it ended or the time is
    over: `seconds` for one that runs and APPEAR_WAIT for one to appear, whatever
    ends the tracker before that."""
    waited, since = None, 0.0
    while True:
        builds = _carrying(job, push)
        runs = [str(build.number) for build in builds if build.result is None]
        told = _skipped_first(builds) or any(build.worked for build in builds)
        if told or (builds and not runs):
            return builds
        search = ("--hash", push.commit, "--appear-timeout", str(APPEAR_WAIT))
        wait = ("--buildnr", runs[0]) if runs else search
        now = time.monotonic()
        if wait != waited:
            waited, since = wait, now
        elif now - since >= (seconds if runs else APPEAR_WAIT):
            return builds
        else:
            time.sleep(PAUSE)
        left = seconds - (now - since)
        _track(job, *wait, "--no-follow-argocd", seconds=left)


def _outcome(job: str, push: Push, seconds: int) -> Verdict:
    """How the push ended, by the builds of a job: the order is the docstring's. A
    red one says nothing as long as a later one runs."""
    builds = _ended(job, push, seconds)
    worked = [build for build in builds if build.worked]
    runs = [build for build in builds if build.result is None]
    skipped = [build for build in builds if build.skipped]
    red = [build for build in builds if build.red]
    own = [build for build in red if build.commit == push.commit]
    if not _skipped_first(builds):
        if worked:
            return _green(job, worked[0])
        if runs:
            return Verdict(UNTOLD, f"{job} #{runs[0].number} still runs")
    if skipped and not any(build.number < skipped[-1].number for build in own):
        said = "skipped its work: nothing rolled, no deployed check is owed"
        return Verdict(GREEN, f"{job} #{skipped[-1].number} {said}")
    if red:
        return _red(job, push, own[0] if own else red[-1], red[0])
    _name_the_lost(job, push)
    return Verdict(
        UNTOLD,
        f"no build of {job} says how {push.commit[:12]} ended. A lost build is made"
        " again by an empty commit, which has to be there before the run is resumed:"
        f' git -C {push.repo} commit --allow-empty -m "{BUILD_AGAIN}"'
        " (PilotApp's docs/slice-delivery.md, A build made again)",
    )


def _green(job: str, build: Build) -> Verdict:
    """A build that did its work: what became of its roll, where it makes one."""
    name = f"{job} #{build.number}"
    if job != BUILD_MAIN:
        return Verdict(GREEN, f"{name} is green")
    end, report = _track(job, "--buildnr", str(build.number), seconds=ROLL_WAIT)
    if end == NO_ROLL:
        return Verdict(NO_ROLL, f"{name} is green, and the tracker's result is above")
    if end == UNTOLD:
        return Verdict(UNTOLD, f"{name} is green, and what became of its roll is open")
    if not RUNS_IT.search(report):
        return Verdict(NO_ROLL, f"{name} is green and gave no Application a commit")
    return Verdict(GREEN, f"{name} is green, and pilot-dev runs it")


def _red(job: str, push: Push, build: Build, newest: Build) -> Verdict:
    """A red build that stands for the push, diagnosed, and the newest red one."""
    _track(job, "--buildnr", str(build.number), "--diagnose", seconds=ROLL_WAIT)
    said = f"{job} #{build.number}"
    if build.commit != push.commit:
        said += f", the first one that carries {push.commit[:12]} and went red"
    if newest.number != build.number:
        said += f"; #{newest.number}, of a later commit, is red too"
    return Verdict(RED, said, build)


def _name_the_lost(job: str, push: Push) -> None:
    """Names each build that ended before its checkout and came after every one
    known to be without the push, and keeps its console."""
    builds = _builds(job, push.repo)
    without = [b.number for b in builds if b.commit and not _carries(push, b.commit)]
    for build in builds:
        if build.red and not build.commit and build.number > max(without, default=0):
            log = _out() / f"{job.replace('/', '_')}_{build.number}.log"
            log.write_bytes(_jenkins(f"{_path(job, build.number)}/consoleText"))
            _say(
                f"{job} #{build.number} ended {build.result} before its checkout and"
                f" may be the push's: its console is {log}"
            )


# -- the tests of a red build -------------------------------------------------

BACKEND = "apps/projects/backend"
FRONTEND = "apps/projects/frontend"
"""The folder that each suite's names begin with."""


def _backend_name(files: set[str], case: dict[str, Any]) -> str:
    """pytest's node id: the report has the module and the classes with dots
    between, and the module is the longest part that is a file."""
    parts = case["className"].split(".")
    for end in range(len(parts), 0, -1):
        module = "/".join([BACKEND, *parts[:end]]) + ".py"
        if module in files:
            return "::".join([module, *parts[end:], case["name"]])
    raise Failed(f"no test file of the backend's has the case {case['name']!r}")


def _frontend_name(files: set[str], case: dict[str, Any]) -> str:
    """The spec's path, its describes and its title."""
    spec = f"{FRONTEND}/tests/{case['className']}"
    if spec not in files:
        raise Failed(f"no spec has the case {case['name']!r}")
    return f"{spec} › {case['name']}"


def _unit_name(files: set[str], case: dict[str, Any]) -> str:
    """The test file's path, its describes and its title, as Vitest reports them."""
    file = f"{FRONTEND}/{case['className']}"
    if file not in files:
        raise Failed(f"no test file of the unit suite's has the case {case['name']!r}")
    return f"{file} > {case['name']}"


NAMES = {
    "Test backend (1 of 2)": _backend_name,
    "Test backend (2 of 2)": _backend_name,
    "Test frontend": _frontend_name,
    "Test frontend-unit": _unit_name,
}
"""How a failed test is named, by the stage of its suite, where `kc project test`
runs such a test alone. Core's suites, the MCP server's, those of the libraries in libs/
and the moves' it runs whole."""


def _red_stages(build: str) -> set[str]:
    stages = json.loads(_jenkins(f"{build}/wfapi/describe"))["stages"]
    console = _jenkins(f"{build}/consoleText").decode("utf-8", "replace")
    red = {
        stage["name"]
        for stage in stages
        if stage["status"] not in ("SUCCESS", LEFT_OUT)
    }
    return red - set(SKIPPED_STAGE.findall(console))


def _keep_logs(build: str, stages: set[str]) -> str:
    """The red suites' own output, which is in no console: kept, and returned."""
    kept = ""
    tree = "tree=artifacts[relativePath]"
    for artifact in json.loads(_jenkins(f"{build}/api/json?{tree}"))["artifacts"]:
        job, _, name = artifact["relativePath"].partition("/")
        if name == "validation.log" and job in {SUITES.get(stage) for stage in stages}:
            log = _out() / f"{job}.log"
            log.write_bytes(_jenkins(f"{build}/artifact/{job}/{name}"))
            kept += log.read_text("utf-8", "replace")
            _say(f"the suite's output is in {log}")
    return kept


def _failed_tests(build: Build, repo: Path, beside: str | None) -> list[str]:
    """The tests that are red in a build, where they are all that is: `beside` is
    a job that is red too."""
    path = _path(BUILD_MAIN, build.number)
    red = _red_stages(path)
    logs = _keep_logs(path, red)
    if beside:
        raise Failed(f"{beside} is red too")
    if others := red - set(NAMES):
        raise Failed(f"{', '.join(sorted(others))} is red and lists no tests")
    if not red:
        raise Failed("no stage of it is red")
    if OF_NO_TEST.search(logs):
        raise Failed("a suite met an error that belongs to no test")
    _have(repo, build.commit)
    listed = _git(repo, "ls-tree", "-r", "--name-only", build.commit, BACKEND, FRONTEND)
    files = set(listed.split("\n"))
    tree = "tree=suites[enclosingBlockNames,cases[className,name,status]]"
    report = json.loads(_jenkins(f"{path}/testReport/api/json?{tree}"))
    names: dict[str, list[str]] = {stage: [] for stage in red}
    for suite in report["suites"]:
        for stage in red & set(suite["enclosingBlockNames"]):
            failed = [case for case in suite["cases"] if case["status"] in FAILING]
            names[stage] += [NAMES[stage](files, case) for case in failed]
    if silent := [stage for stage, tests in names.items() if not tests]:
        raise Failed(f"{', '.join(sorted(silent))} is red and reported no failed test")
    return sorted({test for tests in names.values() for test in tests})


def _list(build: Build, repo: Path, beside: str | None = None) -> None:
    """Writes the list of a red build's failed tests, or says why there is none.
    One that an earlier run left is no answer to this one."""
    file = Path(os.environ.get("DEV_FAILED_TESTS") or _out() / "failed-tests")
    file.unlink(missing_ok=True)
    try:
        tests = _failed_tests(build, repo, beside)
    except Exception as error:  # The build is red whatever is known of it.
        _say(f"no list of #{build.number}'s failed tests: {error}")
        return
    file.write_text("".join(f"{test}\n" for test in tests))
    _say(f"#{build.number}'s {len(tests)} failed tests, in {file}:")
    print("\n".join(tests), flush=True)


# -- the repositories ---------------------------------------------------------


def _and_the_model(stage: Verdict, model: Verdict) -> Verdict:
    """How a push ended that the stage runs: by the model's job, which keeps nothing
    from the stage."""
    if model.end == GREEN:
        return stage
    alone = "It is the architecture model's job alone, and the stage does run the push"
    return Verdict(model.end, f"{model.said}. {alone}: {stage.said}")


def _app(push: Push) -> Verdict:
    main = _outcome(BUILD_MAIN, push, BUILD_WAIT)
    try:
        model = _outcome(APP_MODEL, push, ROLL_WAIT)
    except Exception as error:  # What the stage says stands without the model.
        if main.end == GREEN:
            raise
        _say(f"{APP_MODEL} could not be read: {error}")
        model = Verdict(UNTOLD, "")
    if main.red:
        _list(main.red, push.repo, APP_MODEL if model.end == RED else None)
    return main if main.end != GREEN else _and_the_model(main, model)


def _stands_on(repo: Path, commit: str) -> str:
    """The commit itself, or the newest one of the stage's that an empty one is on."""
    if _ask_git(repo, "diff", "--quiet", f"{commit}^", commit).returncode != 0:
        return commit
    return _git(repo, "rev-list", "-1", commit, "--", *ON_DEV) or commit


def _synced(commit: str, run_again: bool) -> int:
    """What became of a commit on the stage. The sync of one that is run again has
    failed, and it goes on saying so until Argo CD has come to the new one."""
    until = time.monotonic() + ROLL_WAIT
    while True:
        deploy = ("--deploy", "PilotDeploy", "main", commit)
        end, _ = _track(*deploy, seconds=ROLL_WAIT)
        if end != NO_ROLL or not run_again or time.monotonic() >= until:
            return end
        time.sleep(SYNC_PAUSE)


def _deploy(push: Push) -> Verdict:
    followed = set()
    for commit in push.commits:
        changed = _stands_on(push.repo, commit)
        if changed in followed:
            continue
        followed.add(changed)
        end = _synced(changed, run_again=changed != commit)
        if end != GREEN:
            return Verdict(end, f"PilotDeploy's {changed[:12]}")
    stage = Verdict(GREEN, "pilot-dev has every commit that changes what it runs")
    return _and_the_model(stage, _outcome(DEPLOY_MODEL, push, ROLL_WAIT))


def _one_build(number: int) -> Verdict:
    """A build of PilotApp/Build-Main's by its number, or the one that superseded
    it, in place of all that Jenkins holds."""
    repo = Path(__file__).resolve().parents[1]
    builds = {build.number: build for build in _builds(BUILD_MAIN, repo)}
    while number in builds and (newer := builds[number].superseded_by):
        number = newer
    if number not in builds or not builds[number].commit:
        raise Failed(f"Jenkins has no build #{number} that checked out a commit")
    commit = builds[number].commit
    verdict = _outcome(BUILD_MAIN, Push(repo, commit, [commit], number), BUILD_WAIT)
    if verdict.red:
        _list(verdict.red, repo)
    return verdict


FOLLOW = {"PilotApp": _app, "PilotDeploy": _deploy}


def _follow(arguments: list[str]) -> Verdict:
    if arguments[:1] == ["--build"] and len(arguments) == 2:
        return _one_build(int(arguments[1]))
    if len(arguments) > 1 or any(argument.startswith("-") for argument in arguments):
        print(__doc__)
        return Verdict(UNTOLD, "the arguments name no push")
    push = _push(arguments[0] if arguments else None)
    if push.repo.name not in FOLLOW:
        raise Failed(f"nothing here follows a push of {push.repo.name}")
    return FOLLOW[push.repo.name](push)


def _out_of_time(*_: object) -> None:
    raise Failed(f"it was not over within {WHOLE} s")


def main() -> int:
    """Python ends a crash with 1, which here says that a build is red."""
    signal.signal(signal.SIGALRM, _out_of_time)
    signal.setitimer(signal.ITIMER_REAL, WHOLE)
    try:
        verdict = _follow(sys.argv[1:])
    except Failed as failed:
        verdict = Verdict(UNTOLD, str(failed))
    except Exception as error:
        traceback.print_exc()
        verdict = Verdict(UNTOLD, f"{type(error).__name__}, whose traceback is above")
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
    _say(f"{SAID[verdict.end]}: {verdict.said}")
    return verdict.end


if __name__ == "__main__":
    sys.exit(main())
