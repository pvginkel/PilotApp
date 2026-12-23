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

1. Whether the push rolls pilot-dev's pod. One of PilotApp's does, or its build
   ends the check (scripts/roll-check.py). One of PilotDeploy's does where the
   chart, rendered for the dev stage as Argo CD renders it, gives the Deployment
   `pilot` another pod than the commit the stage last synced gives it: nothing
   else in that repository replaces the pod. One that does not is a plain push,
   since the check would wait for a roll that never comes.
2. A roll under way ends first: the check needs one pod to watch, so the push
   waits, eleven minutes at most, until one ready pod stands. A stage that has no
   pod at all by then has nothing to watch, and the push that may mend it goes
   out plainly.
3. The roll check makes the push, and its files, which the next check wipes, are
   copied from tmp/roll to `roll` in the folder DEV_DELIVERY_DIR names.

The exit is the roll check's, or a plain push's own. Where the chart does not
render, or the stage does not say what it runs, nothing is pushed, and it is 4,
the roll check's own for no check and no push. It does not say whether a push
went out: the driver asks origin.
"""

import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
from pathlib import Path
from types import ModuleType
from typing import Any, NamedTuple

import yaml

ROOT = Path(__file__).resolve().parents[1]
ROLL_CHECK = ROOT / "scripts" / "roll-check.py"
ROLLED = ROOT / "tmp" / "roll"

PILOT_DEV = [
    "cexec", "iac", "kubectl", "-n", "argocd-prd", "get", "application", "pilot-dev",
    "--request-timeout=10s", "-o", "json",
]  # fmt: skip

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

DEPLOY_WINDOW = 900
"""How many seconds the check watches a PilotDeploy push, which has no build
before its roll: the 120 s Argo CD may take to see the commit, its ten minutes
for the roll and the 15 s the site settles in, with room."""

NO_PUSH = 4
"""The roll check's exit where it did not push."""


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
    return subprocess.run(command, stdout=subprocess.PIPE, check=True).stdout


def _push() -> Push:
    here = _out(["git", "rev-parse", "--show-toplevel"]).decode().strip()
    repo = Path(os.environ.get("DEV_PUSH_REPO") or here)
    branch = os.environ.get("DEV_PUSH_BRANCH") or "main"
    head = ["git", "-C", str(repo), "rev-parse", "--verify", f"refs/heads/{branch}"]
    return Push(
        repo, branch, os.environ.get("DEV_PUSH_COMMIT") or _out(head).decode().strip()
    )


def _pod_template(repo: Path, commit: str) -> Any:
    """The pod the chart gives the Deployment `pilot` on the dev stage."""
    # In /tmp, which the tool containers share with this one.
    with tempfile.TemporaryDirectory(prefix="pilot-render.", dir="/tmp") as folder:
        archive = _out(["git", "-C", str(repo), "archive", "--format=tar", commit])
        with tarfile.open(fileobj=io.BytesIO(archive)) as tree:
            tree.extractall(folder, filter="data")
        _out([*CHART_DEPS, folder])
        values = f"{folder}/config/dev/values.yaml"
        rendered = _out([*RENDER, "--values", values, f"{folder}/chart"])
    for thing in yaml.safe_load_all(rendered):
        if thing and (thing["kind"], thing["metadata"]["name"]) == (
            "Deployment",
            "pilot",
        ):
            return thing["spec"]["template"]
    raise LookupError(f"{commit} renders no Deployment pilot")


def _rolls(push: Push) -> bool:
    if push.repo.name != "PilotDeploy":
        return True
    synced = json.loads(_out(PILOT_DEV))["status"]["history"][-1]["revision"]
    rolls: bool = _pod_template(push.repo, synced) != _pod_template(
        push.repo, push.commit
    )
    _say(
        f"{push.commit[:12]} {'changes' if rolls else 'leaves'} the pod pilot-dev runs"
        f" since it synced {synced[:12]}"
    )
    return rolls


def _roll_check() -> ModuleType:
    """The roll check as a module, for its listing of the pods."""
    spec = importlib.util.spec_from_file_location("roll_check", ROLL_CHECK)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["roll_check"] = module
    spec.loader.exec_module(module)
    return module


def _has_a_pod(check: ModuleType) -> bool:
    """Whether there is a pod to watch, once one stands ready or the wait is
    over. A listing that fails until then counts as one: the check says so."""
    deadline = time.monotonic() + STANDS_WITHIN
    waiting = False
    while True:
        pods = check._pods()
        if pods is not None and len(pods) == 1 and pods[0].ready:
            return True
        if time.monotonic() >= deadline:
            return pods is None or len(pods) > 0
        if not waiting:
            _say("no one ready pod stands: waiting for the roll under way")
            waiting = True
        time.sleep(POD_INTERVAL)


def main() -> int:
    if sys.argv[1:]:
        print(__doc__)
        return 2
    push = _push()
    try:
        rolls = _rolls(push)
    except (
        subprocess.CalledProcessError, OSError, LookupError, ValueError, yaml.YAMLError,
    ) as error:  # fmt: skip
        _say(f"nothing is pushed: whether it rolls pilot-dev is not known: {error}")
        return NO_PUSH
    if not rolls:
        _say("nothing rolls: a plain push, with no roll check")
        return subprocess.run(push.command, check=False).returncode
    if not _has_a_pod(_roll_check()):
        _say("pilot-dev has no pod to watch: a plain push, with no roll check")
        return subprocess.run(push.command, check=False).returncode
    window = (
        ["--timeout", str(DEPLOY_WINDOW)] if push.repo.name == "PilotDeploy" else []
    )
    command = [str(ROLL_CHECK), *window, "--", *push.command]
    end = subprocess.run(command, check=False).returncode
    if folder := os.environ.get("DEV_DELIVERY_DIR"):
        kept = shutil.copytree(ROLLED, Path(folder) / "roll", dirs_exist_ok=True)
        _say(f"the roll check's files are in {kept}")
    return end


if __name__ == "__main__":
    sys.exit(main())
