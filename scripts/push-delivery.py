#!/usr/bin/env python3
"""Makes a push of PilotApp or PilotDeploy, under the roll check where it rolls
pilot-dev.

Usage, from anywhere in the repository to be pushed:
    scripts/push-delivery.py

The run loop's driver pushes through it (`push` in .aiworkflowrc's [delivery]
table, docs/slice-delivery.md § The roll check). It pushes DEV_PUSH_COMMIT and
no other, whatever the branch has gained since that commit was gated and
scanned, to DEV_PUSH_BRANCH of DEV_PUSH_REPO. A session that pushes by hand
sets none of them, and pushes the head of the repository's `main`.

1. Whether the site can roll at all. It needs the two Deployments `pilot` and
   `pilot-core`, and the check waits for a new pod of each. A push of PilotDeploy's
   by which one of them gets no pod, as where the stage's values hold it down
   (`heldDown`), brings none. A stage where one of them has none, as one that is
   held down, has none to watch, whichever repository is pushed. Either push is
   plain, at once.
2. A roll under way ends first. The push waits, eleven minutes at most, until a
   ready pod stands for the check to watch in each of the two. After that it
   watches the only pod there is of either, however that one is. Where one of the
   two has none, or one that does not end beside its successor, nothing serves and
   nothing is watched. So no state of the stage holds back the push that may mend
   it.
3. Whether the push rolls a pod. One of PilotApp's does, or its build ends the
   check (scripts/roll-check.py). One of PilotDeploy's does where the chart,
   rendered for the dev stage as Argo CD renders it, gives either Deployment
   another pod than the commit the stage last synced gives it: nothing else in
   that repository replaces the pod. For one that does not, the check would wait
   for a roll that never comes.
4. The roll check makes the push, and its files are in `roll` in the folder
   DEV_DELIVERY_DIR names. With nothing to watch, or nothing that rolls, it is a
   plain `git push`, and the output says so.

Exit status, which does not say whether a push went out: the driver asks origin.
    0 to 14  the roll check's own, or git's from a plain push
    4        nothing was pushed: no listing of the pods was answered, the chart
             does not render, or the stage does not say what it runs
    5        a push that failed, or was cut off after two minutes, in which case
             it may have gone out

It ends by itself within two hours and 55 minutes, whatever hangs: the driver ends
a command after three hours, and stops the run.
"""

import importlib.util
import io
import json
import os
import subprocess
import sys
import tarfile
import tempfile
import time
from collections.abc import Sequence
from pathlib import Path
from types import ModuleType
from typing import Any, NamedTuple

import yaml

ROLL_CHECK = Path(__file__).resolve().with_name("roll-check.py")

PILOT_DEV = [
    "cexec", "iac", "kubectl", "-n", "argocd-prd", "get", "application", "pilot-dev",
    "--request-timeout=10s", "-o", "json",
]  # fmt: skip

DEPLOYMENTS = [
    "cexec", "iac", "kubectl", "-n", "pilot-dev", "get", "deployments",
    "--no-headers", "--request-timeout=10s",
    "-o", "custom-columns=NAME:.metadata.name,PODS:.spec.replicas",
]  # fmt: skip
"""One line for each of the stage's, with how many pods it is to have."""

CHART_DEPS = ["cexec", "aac-tools", "chart-deps", "--repo"]
RENDER = [
    "cexec", "iac", "helm", "template", "pilot-dev", "--namespace", "pilot-dev",
    "--set", "hook.repo=https://github.com/pvginkel/PilotDeploy.git",
    "--set", f"hook.revision={'0' * 40}",
    "--set", "hook.stage=dev", "--set", "hook.namespace=pilot-dev",
]  # fmt: skip
"""The dev stage's render, with the parameters its Application passes. The
revision, which no pod reads, is one for both sides of a comparison."""

POD_INTERVAL = 5
STANDS_WITHIN = 660
"""How many seconds a roll under way may still take: Argo CD's ten minutes, and
one over."""

LIMIT = 120
"""How many seconds each command has that this runs, a plain push among them. The
roll check has limits of its own."""

NO_PUSH = 4
CUT_OFF = 5
"""The roll check's exits where it did not push, and where its push failed."""


class Push(NamedTuple):
    repo: Path
    branch: str
    commit: str

    @property
    def command(self) -> list[str]:
        to = f"{self.commit}:refs/heads/{self.branch}"
        return ["git", "-C", str(self.repo), "push", "origin", to]


def _say(text: str) -> None:
    print(f"push-delivery: {text}", flush=True)


def _out(command: list[str]) -> bytes:
    ran = subprocess.run(command, stdout=subprocess.PIPE, check=True, timeout=LIMIT)
    return ran.stdout


def _git(*arguments: str) -> str:
    return _out(["git", *arguments]).decode().strip()


def _push() -> Push:
    """The driver's push, or what a session's by hand has in its place."""
    repo = os.environ.get("DEV_PUSH_REPO") or _git("rev-parse", "--show-toplevel")
    branch = os.environ.get("DEV_PUSH_BRANCH") or "main"
    commit = os.environ.get("DEV_PUSH_COMMIT") or _git(
        "-C", repo, "rev-parse", "--verify", f"refs/heads/{branch}"
    )
    return Push(Path(repo), branch, commit)


def _deployments(repo: Path, commit: str) -> dict[str, Any]:
    """What the chart gives each Deployment on the dev stage, by its name."""
    # In /tmp, which the tool containers share with this one.
    with tempfile.TemporaryDirectory(prefix="pilot-render.", dir="/tmp") as folder:
        archive = _out(["git", "-C", str(repo), "archive", "--format=tar", commit])
        with tarfile.open(fileobj=io.BytesIO(archive)) as tree:
            tree.extractall(folder, filter="data")
        _out([*CHART_DEPS, folder])
        values = f"{folder}/config/dev/values.yaml"
        rendered = _out([*RENDER, "--values", values, f"{folder}/chart"])
    deployments = {
        thing["metadata"]["name"]: thing["spec"]
        for thing in yaml.safe_load_all(rendered)
        if thing and thing["kind"] == "Deployment"
    }
    if "pilot" not in deployments:
        raise LookupError(f"{commit} renders no Deployment pilot")
    return deployments


def _taken_down(new: dict[str, Any], watched: Sequence[str]) -> list[str]:
    """Those to watch that a commit gives no pod. The chart renders no Core where the
    stage's values pin no image of it."""
    return [
        name for name in watched if name not in new or new[name].get("replicas", 1) == 0
    ]


def _rolls(push: Push, new: dict[str, Any], watched: Sequence[str]) -> bool:
    """Whether a push of PilotDeploy, by what its commit gives the Deployments, changes
    the pod of one that is to be watched."""
    synced = json.loads(_out(PILOT_DEV))["status"]["history"][-1]["revision"]
    old = _deployments(push.repo, synced)
    rolled = [
        name
        for name in watched
        if name not in old or old[name]["template"] != new[name]["template"]
    ]
    _say(
        f"{push.commit[:12]} gives {' and '.join(rolled) or 'neither Deployment'}"
        f" another pod than pilot-dev runs since it synced {synced[:12]}"
    )
    return bool(rolled)


def _roll_check() -> ModuleType:
    """The roll check as a module, for its listing of the pods and a roll's time."""
    spec = importlib.util.spec_from_file_location("roll_check", ROLL_CHECK)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["roll_check"] = module
    spec.loader.exec_module(module)
    return module


def _down(check: ModuleType) -> list[str]:
    """Those to watch that the stage gives no pod, or has not. A listing that fails
    raises a SubprocessError."""
    listed = subprocess.run(
        DEPLOYMENTS, capture_output=True, text=True, check=True, timeout=check.LIST_LIMIT
    )
    pods = dict(line.split() for line in listed.stdout.splitlines())
    return [name for name in check.WATCHED if pods.get(name, "0") == "0"]


def _has_pods(check: ModuleType) -> bool:
    """Whether each Deployment has a pod to watch, by the last listing that was
    answered: ready ones as soon as they stand, the only one there is of either
    once the wait is over. Where one is to have none, nobody waits for it."""
    deadline = time.monotonic() + STANDS_WITHIN
    answered: list[Any] | None = None
    waiting = False
    while True:
        over = time.monotonic() >= deadline
        try:
            if down := _down(check):
                none = " and ".join(down)
                _say(f"pilot-dev gives {none} no pod, as a stage that is held down")
                return False
            answered = check._pods()
        except subprocess.SubprocessError:
            if over and answered is None:
                raise
        old = check._old_pods(answered or [])
        stand: bool = len(old) == len(check.WATCHED)
        if over or (stand and all(pod.ready for pod in old)):
            return stand
        if not waiting:
            _say("a pod is not ready: waiting for the roll under way")
            waiting = True
        time.sleep(POD_INTERVAL)


def _is_watched(push: Push, check: ModuleType) -> bool:
    """Whether the push goes through the roll check."""
    new = {}
    if push.repo.name == "PilotDeploy":
        new = _deployments(push.repo, push.commit)
        if down := _taken_down(new, check.WATCHED):
            _say(
                f"{push.commit[:12]} gives {' and '.join(down)} no pod on pilot-dev:"
                " a plain push, with no roll to check"
            )
            return False
    if not _has_pods(check):
        _say("pilot-dev lacks a pod to watch: a plain push, with no roll check")
        return False
    if new and not _rolls(push, new, check.WATCHED):
        _say("nothing rolls: a plain push, with no roll check")
        return False
    return True


def _push_plainly(push: Push) -> int:
    try:
        return subprocess.run(push.command, check=False, timeout=LIMIT).returncode
    except subprocess.TimeoutExpired:
        _say(f"the push was cut off after {LIMIT} s")
        return CUT_OFF


def main() -> int:
    if sys.argv[1:]:
        print(__doc__)
        return 2
    try:
        push, check = _push(), _roll_check()
        watched = _is_watched(push, check)
    except Exception as error:
        # Whatever it is, the push was not begun.
        said = getattr(error, "stderr", None)
        _say(f"nothing is pushed: {type(error).__name__}: {said or error}")
        return NO_PUSH
    if not watched:
        return _push_plainly(push)
    window = (
        ["--timeout", str(check.ROLL_WINDOW)] if push.repo.name == "PilotDeploy" else []
    )
    command = [str(ROLL_CHECK), *window, "--", *push.command]
    return subprocess.run(command, check=False).returncode


if __name__ == "__main__":
    sys.exit(main())
