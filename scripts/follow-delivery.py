#!/usr/bin/env python3
"""Follows what a push started to its end: the builds and the roll on pilot-dev.

Usage, from anywhere in the repository that was pushed, PilotApp or PilotDeploy:
    scripts/follow-delivery.py [<commit> | <range>]
    scripts/follow-delivery.py --build <n>

The run loop's driver runs it after a push (`follow` in .aiworkflowrc's
[delivery] table, docs/slice-delivery.md § Following a build), on the commit in
DEV_PUSH_COMMIT and the range in DEV_PUSH_RANGE. A session that pushes by hand
names the range it pushed, or leaves it out for the one commit at HEAD.
`--build` reads one PilotApp/Build-Main build as if it were the push's.

`track_build.py` does the following, and this puts its answers together:

- PilotApp: PilotApp/Build-Main of the commit, and the pin commit of a green one
  into Argo CD; then AaC/PilotApp.
- PilotDeploy: each commit of the range into Argo CD, the newest first, since
  the tracker goes by a commit's own diff and a commit of docs may stand on one
  of the chart's; then AaC/PilotDeployDev.

It can be run again on the same commit at any time. A red build is passed over
for a green one that came after it and carries the commit: the same commit built
again, whoever started it, or a later push's.

The tests that failed in a red PilotApp/Build-Main go into the file
DEV_FAILED_TESTS names, one a line, by the names `kc project test` takes in
DEV_RERUN_TESTS (docs/suites.md § A test's name). They are the whole of what is
red or there is no list: none is written where a stage that is no suite is red,
where a red suite reported no failed test, as one that was killed or never
started, or where AaC/PilotApp is red too. Then the logs say what failed, which
are in DEV_DELIVERY_DIR, a red suite's own among them.

Exit status:
    0  delivered: every build green and the stage rolled, or nothing to roll
    1  a build is red
    2  the roll failed or never came
    3  it could not tell: Jenkins or the cluster did not answer, a build never
       appeared, or something this did not foresee
"""

from __future__ import annotations

import base64
import json
import os
import re
import subprocess
import sys
import traceback
import urllib.request
from pathlib import Path
from typing import Any, NamedTuple

GREEN, RED, NO_ROLL, UNTOLD = 0, 1, 2, 3

MEANS = {0: GREEN, 1: RED, 5: NO_ROLL, 6: NO_ROLL, 7: NO_ROLL, 8: GREEN}
"""What track_build.py's exits are here; any other could not tell. Its 8 is a
stage that rolled the commit and is unhealthy by a CronJob's run from before,
which its summary says and the push did not cause."""

BUILD_MAIN = "PilotApp/Build-Main"

BUILD_WAIT = 4800
"""How many seconds a PilotApp build and its roll have: the 120 s it may take to
appear, the Jenkinsfile's 60-minute cap, the 120 s Argo CD may take to see the
pin commit and its ten-minute roll deadline, with six minutes over."""

ROLL_WAIT = 900
"""How many seconds the roll of a build that is over has, a commit of
PilotDeploy's, and a model's build."""

ROW = re.compile(r"^(\S+)\s+#(\d+)\s+([A-Z_]+)\s", re.MULTILINE)
"""A build's row in the tracker's summary: its job, number and result."""

SUITES = {
    "Test backend": "pilot-backend-validation",
    "Test frontend": "pilot-frontend-validation",
}
"""The stages of the Jenkinsfile whose suites report to Jenkins, each with the
Job that names its artifacts' folder. The sidecar's and the collector's do not."""

SKIPPED_STAGE = re.compile(
    r'^(?:\[\S+\] )?Stage "(.+)" skipped due to earlier failure', re.MULTILINE
)
"""A stage a red one before it left out, which Jenkins gives as failed too."""

FAILING = ("FAILED", "REGRESSION")
API_TIMEOUT = 60


class Failed(Exception):
    """What stands in the way of an answer."""


class Push(NamedTuple):
    """What was pushed: the repository, the commit at its head and every commit,
    the newest first."""

    repo: Path
    commit: str
    commits: list[str]


class Followed(NamedTuple):
    """How a wait of the tracker's ended, and the builds it names."""

    end: int
    builds: list[tuple[str, int, str]]

    def red(self, job: str) -> int | None:
        """The newest of the job's builds that is not green."""
        red = [n for name, n, how in self.builds if name == job and how != "SUCCESS"]
        return max(red, default=None)


def _say(text: str) -> None:
    print(f"follow-delivery: {text}", flush=True)


def _git(repo: Path, *arguments: str) -> str:
    command = ["git", "-C", str(repo), *arguments]
    result = subprocess.run(command, capture_output=True, text=True, check=False)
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


def _out() -> Path:
    """The folder of this run's files."""
    folder = os.environ.get("DEV_DELIVERY_DIR")
    out = Path(folder) if folder else Path(__file__).parents[1] / "tmp" / "delivery"
    out.mkdir(parents=True, exist_ok=True)
    return out


def _track(*arguments: str, seconds: int) -> Followed:
    """One wait of the tracker's, its progress and its summary passed through."""
    command = ["track_build.py", *arguments, "--log-dir", str(_out())]
    _say(" ".join(command[:-2]))
    try:
        result = subprocess.run(
            command, stdout=subprocess.PIPE, text=True, check=False, timeout=seconds
        )
    except subprocess.TimeoutExpired:
        _say(f"the tracker did not end within {seconds} s")
        return Followed(UNTOLD, [])
    print(result.stdout, flush=True)
    builds = [(job, int(n), how) for job, n, how in ROW.findall(result.stdout)]
    end = MEANS.get(result.returncode, UNTOLD)
    if end == RED and all(how == "SUCCESS" for _, _, how in builds):
        end = UNTOLD  # The tracker itself broke, which Python ends with 1 too.
    return Followed(end, builds)


def _jenkins(path: str) -> bytes:
    account = f"{os.environ['JENKINS_USER']}:{os.environ['JENKINS_TOKEN']}"
    basic = base64.b64encode(account.encode()).decode()
    request = urllib.request.Request(
        f"{os.environ['JENKINS_URL'].rstrip('/')}/{path}",
        headers={"Authorization": f"Basic {basic}"},
    )
    with urllib.request.urlopen(request, timeout=API_TIMEOUT) as response:
        answer: bytes = response.read()
    return answer


def _job(job: str) -> str:
    return "/".join(f"job/{part}" for part in job.split("/"))


def _checked_out(build: dict[str, Any], repo: Path) -> str | None:
    """The commit a build checked out of the repository, beside its library's."""
    for action in build["actions"]:
        urls = [url.removesuffix(".git") for url in action.get("remoteUrls", [])]
        if any(url.endswith(f"/{repo.name}") for url in urls):
            commit: str = action["lastBuiltRevision"]["SHA1"]
            return commit
    return None


def _holds(repo: Path, *question: str) -> bool:
    """git's yes or no to a question it answers by its exit."""
    command = ["git", "-C", str(repo), *question]
    return subprocess.run(command, capture_output=True, check=False).returncode == 0


def _have(repo: Path, commit: str) -> None:
    """Has the clone hold a commit, which may have come after its last fetch."""
    if not _holds(repo, "cat-file", "-e", f"{commit}^{{commit}}"):
        _git(repo, "fetch", "--quiet", "origin", commit)


def _carries(repo: Path, later: str, commit: str) -> bool:
    """Whether a commit is `commit` or stands on it."""
    _have(repo, later)
    return _holds(repo, "merge-base", "--is-ancestor", commit, later)


BUILDS = "builds[number,result,actions[lastBuiltRevision[SHA1],remoteUrls]]"


def _green_after(job: str, red: int, push: Push) -> int | None:
    """The newest green build after a red one that carries the commit."""
    known = json.loads(_jenkins(f"{_job(job)}/api/json?tree={BUILDS}"))["builds"]
    for build in sorted(known, key=lambda build: -build["number"]):
        if build["number"] > red and build["result"] == "SUCCESS":
            commit = _checked_out(build, push.repo)
            if commit and _carries(push.repo, commit, push.commit):
                number: int = build["number"]
                return number
    return None


def _build(job: str, push: Push, seconds: int) -> Followed:
    """The job's build of the commit, or the green one that came after it."""
    waited = ("--appear-timeout", "120", "--diagnose")
    followed = _track(job, "--hash", push.commit, *waited, seconds=seconds)
    red = followed.red(job)
    if followed.end != RED or red is None:
        return followed
    after = _green_after(job, red, push)
    if after is None:
        return followed
    _say(f"{job} #{after} is green, came after #{red} and carries {push.commit[:12]}")
    return _track(job, "--buildnr", str(after), seconds=ROLL_WAIT)


# -- the tests of a red build -------------------------------------------------


def _backend_name(files: set[str], case: dict[str, Any]) -> str:
    """pytest's node id: the report has the module and the classes with dots
    between, and the module is the longest part that is a file."""
    parts = case["className"].split(".")
    for end in range(len(parts), 0, -1):
        module = "/".join(parts[:end]) + ".py"
        if f"backend/{module}" in files:
            return "::".join([module, *parts[end:], case["name"]])
    raise Failed(f"no test file of the backend's has the case {case['name']!r}")


def _frontend_name(files: set[str], case: dict[str, Any]) -> str:
    """The spec's path, its describes and its title."""
    spec = f"tests/{case['className']}"
    if f"frontend/{spec}" not in files:
        raise Failed(f"no spec has the case {case['name']!r}")
    return f"{spec} › {case['name']}"


NAMES = {"Test backend": _backend_name, "Test frontend": _frontend_name}


def _red_stages(build: str) -> set[str]:
    stages = json.loads(_jenkins(f"{build}/wfapi/describe"))["stages"]
    console = _jenkins(f"{build}/consoleText").decode("utf-8", "replace")
    left_out = set(SKIPPED_STAGE.findall(console))
    red = {stage["name"] for stage in stages if stage["status"] != "SUCCESS"}
    return red - left_out


def _keep_logs(build: str, stages: set[str]) -> None:
    """The red suites' own output, which is in no console."""
    tree = "tree=artifacts[relativePath]"
    for artifact in json.loads(_jenkins(f"{build}/api/json?{tree}"))["artifacts"]:
        job, _, name = artifact["relativePath"].partition("/")
        if name == "validation.log" and job in {SUITES.get(stage) for stage in stages}:
            log = _out() / f"{job}.log"
            log.write_bytes(_jenkins(f"{build}/artifact/{job}/{name}"))
            _say(f"the suite's output is in {log}")


def _failed_tests(number: int, repo: Path, beside: str | None) -> list[str]:
    """The tests that are red in a build, where they are all that is: `beside` is
    a job that is red too."""
    build = f"{_job(BUILD_MAIN)}/{number}"
    red = _red_stages(build)
    _keep_logs(build, red)
    if beside:
        raise Failed(f"{beside} is red too")
    if others := red - set(SUITES):
        raise Failed(f"red beside a suite: {', '.join(sorted(others))}")
    if not red:
        raise Failed("no stage of it is red")
    tree = "tree=actions[lastBuiltRevision[SHA1],remoteUrls]"
    commit = _checked_out(json.loads(_jenkins(f"{build}/api/json?{tree}")), repo)
    if commit is None:
        raise Failed("Jenkins does not say which commit it checked out")
    _have(repo, commit)
    listed = _git(repo, "ls-tree", "-r", "--name-only", commit, "backend", "frontend")
    files = set(listed.split("\n"))
    tree = "tree=suites[enclosingBlockNames,cases[className,name,status]]"
    report = json.loads(_jenkins(f"{build}/testReport/api/json?{tree}"))
    names: dict[str, list[str]] = {stage: [] for stage in red}
    for suite in report["suites"]:
        for stage in red & set(suite["enclosingBlockNames"]):
            failed = [case for case in suite["cases"] if case["status"] in FAILING]
            names[stage] += [NAMES[stage](files, case) for case in failed]
    if silent := [stage for stage, tests in names.items() if not tests]:
        raise Failed(f"{', '.join(sorted(silent))} is red and reported no failed test")
    return sorted({test for tests in names.values() for test in tests})


def _list(number: int, repo: Path, beside: str | None = None) -> None:
    """Writes the list of a red build's failed tests, or says why there is none.
    One that an earlier run left is no answer to this one."""
    file = Path(os.environ.get("DEV_FAILED_TESTS") or _out() / "failed-tests")
    file.unlink(missing_ok=True)
    try:
        tests = _failed_tests(number, repo, beside)
    except Exception as error:  # The build is red whatever is known of it.
        _say(f"no list of #{number}'s failed tests: {error}")
        return
    file.write_text("".join(f"{test}\n" for test in tests))
    _say(f"#{number}'s {len(tests)} failed tests, in {file}:")
    print("\n".join(tests), flush=True)


# -- the repositories ---------------------------------------------------------


def _app(push: Push) -> int:
    main = _build(BUILD_MAIN, push, BUILD_WAIT)
    model = _build("AaC/PilotApp", push, ROLL_WAIT)
    if main.end == GREEN:
        number = max(n for job, n, _ in main.builds if job == BUILD_MAIN)
        page = _jenkins(f"{_job(BUILD_MAIN)}/{number}/api/json?tree=description")
        if (json.loads(page)["description"] or "").startswith("Skipped:"):
            _say(
                f"#{number} skipped its work: nothing rolled, no deployed check is owed"
            )
    red = main.red(BUILD_MAIN)
    if main.end == RED and red is not None:
        _list(red, push.repo, "AaC/PilotApp" if model.end == RED else None)
    return main.end or model.end


def _deploy(push: Push) -> int:
    end = GREEN
    for commit in push.commits:
        deploy = ("--deploy", "PilotDeploy", "main", commit)
        end = _track(*deploy, seconds=ROLL_WAIT).end
        if end != GREEN:
            break
    return end or _build("AaC/PilotDeployDev", push, ROLL_WAIT).end


FOLLOW = {"PilotApp": _app, "PilotDeploy": _deploy}


def _follow(arguments: list[str]) -> int:
    if arguments[:1] == ["--build"] and len(arguments) == 2:
        repo = Path(__file__).resolve().parents[1]
        followed = _track(
            BUILD_MAIN, "--buildnr", arguments[1], "--diagnose", seconds=BUILD_WAIT
        )
        if followed.end == RED and (red := followed.red(BUILD_MAIN)) is not None:
            _list(red, repo)
        return followed.end
    if len(arguments) > 1 or any(argument.startswith("-") for argument in arguments):
        print(__doc__)
        return UNTOLD
    push = _push(arguments[0] if arguments else None)
    if push.repo.name not in FOLLOW:
        raise Failed(f"nothing here follows a push of {push.repo.name}")
    return FOLLOW[push.repo.name](push)


def main() -> int:
    """Python ends a crash with 1, which here says that a build is red."""
    try:
        end = _follow(sys.argv[1:])
    except Failed as failed:
        _say(str(failed))
        end = UNTOLD
    except Exception:
        traceback.print_exc()
        end = UNTOLD
    said = {GREEN: "delivered", RED: "a build is red", NO_ROLL: "the roll failed"}
    _say(said.get(end, "it could not tell"))
    return end


if __name__ == "__main__":
    sys.exit(main())
