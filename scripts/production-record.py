#!/usr/bin/env python3
"""Production's pod and images, recorded before a push and compared after it.

Usage:
    scripts/production-record.py                    # records
    scripts/production-record.py --compare <file>   # against such a record

No push of a slice's reaches production, which follows PilotDeploy's `prd`
branch: the operator's promotion alone moves it. This shows whether that is so.
The run loop's driver records before every push of PilotApp and PilotDeploy
(`before` in .aiworkflowrc's [delivery] table, docs/slice-delivery.md § Before the
push), into `production` in the folder DEV_DELIVERY_DIR names, `tmp/delivery`
without one, and Acceptance compares (docs/slice-test-deployed.md, step 1). Both
print what they read:

- a line for each pod of Pilot's own in pilot-prd, its name and its containers'
  images. The collector's and the status matrix's glue's have none. A pod that
  ended, `Failed` or `Succeeded`, has none either: it runs nothing, and an
  eviction leaves one that nothing deletes.
- a line on the commit `prd` is at on origin, fetched in the clone beside this
  checkout, and on the release that moved it there: the promotion job tags each
  such commit `release-<m>`. One with no such tag has its committer's name
  instead. Where `prd` is not read, a record has the pods alone, and does not
  fail: that would hold the push.

The operator promotes when they like, a rollback among it, so neither other
images that `prd` pins are a finding, nor a `prd` that moved, as long as a release
records its commit. With none, the promotion job did not move it, or has not come
to its tag.

A promotion may be rolling production meanwhile, and its old pod is gone before
the new one is there, so a reading waits, eleven minutes at most, for one pod
that is not terminating, and then takes what is there.

Exit status:
    0  recorded; or production runs the images it ran, or those of a promotion
       since, and the output says which
    1  production runs other images, and no promotion's, or it has no pod; or
       `prd` moved, whatever it pins, and no release records the commit
    2  it could not tell: no listing of the pods was answered, the record is not
       read, or production runs other images and PilotDeploy is not fetched
"""

import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import NamedTuple

import yaml

ROOT = Path(__file__).resolve().parents[1]

LIST_PODS = [
    "cexec", "iac", "kubectl", "-n", "pilot-prd", "get", "pods",
    "-l", "app.kubernetes.io/name=pilot", "--request-timeout=10s", "-o", "json",
]  # fmt: skip
LIST_INTERVAL = 5
LIST_LIMIT = 30
"""How many seconds a listing has, over the 10 s kubectl gives its request."""

ROLL_WAIT = 660
"""How many seconds a roll may still take: Argo CD's ten minutes, and one over."""

GIT_LIMIT = 60
"""How many seconds git has, twice in a record, which the driver ends after 15
minutes."""

PRD = "# PilotDeploy's prd: "
"""What the line on `prd` begins with, after which no pod's comes."""

NO_POD = "no pod\n"

ENDED = ("Failed", "Succeeded")
"""The phases of a pod that runs nothing and never will."""

PINS = {
    "pilot": "registry:5000/pilot",
    "pilotUI": "registry:5000/pilot-ui",
    "codeproxy": "registry:5000/pilot-codeproxy",
}
"""The keys of a stage's values, under `images`, that pin the pod's images, each
with the image that the chart puts before the pin. One that is empty, or that an
older release's commit lacks, which a rollback goes to, has no container."""


def _say(text: str) -> None:
    print(f"production-record: {text.rstrip()}", flush=True)


def _listing() -> tuple[str, bool]:
    """The pods' lines, and whether one pod stays, which then is the only one of
    them."""
    listed = subprocess.run(
        LIST_PODS, capture_output=True, text=True, check=True, timeout=LIST_LIMIT
    )
    pods = [
        pod
        for pod in json.loads(listed.stdout)["items"]
        if pod["status"]["phase"] not in ENDED
    ]
    staying = [pod for pod in pods if "deletionTimestamp" not in pod["metadata"]]
    stays = len(staying) == 1
    lines = [
        " ".join(
            [pod["metadata"]["name"], *(c["image"] for c in pod["spec"]["containers"])]
        )
        for pod in (staying if stays else pods)
    ]
    return "".join(f"{line}\n" for line in sorted(lines)), stays


def _read() -> str:
    """The pods' lines once one pod stays, or as they are when the wait ends."""
    deadline = time.monotonic() + ROLL_WAIT
    while True:
        over = time.monotonic() >= deadline
        try:
            lines, stays = _listing()
            if stays or over:
                return lines
        except (ValueError, subprocess.SubprocessError) as error:
            _say(f"no listing: {getattr(error, 'stderr', None) or error}")
            if over:
                raise
        time.sleep(LIST_INTERVAL)


def _images(lines: str) -> set[str]:
    return {image for line in lines.splitlines() for image in line.split()[1:]}


class Prd(NamedTuple):
    """The commit `prd` is at, its release tags, "" for none, and its committer."""

    commit: str
    release: str
    committer: str

    @property
    def line(self) -> str:
        by = self.release or f"no release, committed by {self.committer}"
        return f"{PRD}{self.commit}, {by}\n"


def _git(*arguments: str) -> str:
    """What git says of the clone of PilotDeploy."""
    command = ["git", "-C", str(ROOT.parent / "PilotDeploy"), *arguments]
    return subprocess.run(
        command, stdout=subprocess.PIPE, text=True, check=True, timeout=GIT_LIMIT
    ).stdout


def _prd() -> Prd | None:
    """Where `prd` is on origin, or None where that is not read."""
    form = ["--format=%H%n%cn%n%D", "--decorate-refs=refs/tags/release-*"]
    try:
        _git("fetch", "--quiet", "origin")
        commit, committer, tags = _git("log", "-1", *form, "origin/prd").splitlines()
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        _say(f"PilotDeploy's prd was not read: {error}")
        return None
    return Prd(commit, tags.replace("tag: ", ""), committer)


def _pinned(commit: str) -> set[str]:
    """The pod's images as the commit pins them for production."""
    pins = yaml.safe_load(_git("show", f"{commit}:config/prd/values.yaml"))["images"]
    return {f"{image}{pins[key]}" for key, image in PINS.items() if pins.get(key)}


def _record() -> int:
    now, prd = _read(), _prd()
    line = prd.line if prd else ""
    out = Path(os.environ.get("DEV_DELIVERY_DIR") or ROOT / "tmp" / "delivery")
    out.mkdir(parents=True, exist_ok=True)
    (out / "production").write_text(now + line)
    _say(f"production's pod, in {out / 'production'}:\n{now or NO_POD}{line}")
    return 0


def _moved(prd: Prd) -> int:
    """The comparison's exit where `prd` moved, by whether a release records it."""
    if prd.release:
        _say(f"the operator promoted meanwhile: {prd.release}")
        return 0
    _say(
        "no release records prd's commit: it was moved by hand, or by a promotion"
        " that has not come to its tag"
    )
    return 1


def _compare(file: Path) -> int:
    # The pods first: a promotion tags its commit while they roll.
    recorded, now, prd = file.read_text(), _read(), _prd()
    before, _, was = recorded.partition(PRD)
    same = _images(now) == _images(before)
    if now == before:
        _say(f"pilot-prd is as it was:\n{now or NO_POD}")
    else:
        _say(f"pilot-prd was:\n{before or NO_POD}and is:\n{now or NO_POD}")
        _say("the same images, in a pod started anew" if same else "other images")
    if prd is None:
        return 0 if same else 2
    _say(prd.line.removeprefix("# "))
    if same:
        if not was or was.startswith(prd.commit):
            return 0
        _say(f"prd moved from {was}")
        return _moved(prd)
    pinned = _pinned(prd.commit)
    if _images(now) != pinned:
        _say(f"no promotion's images: prd pins {', '.join(sorted(pinned))}")
        return 1
    _say(f"prd pins them: {', '.join(sorted(pinned))}")
    return _moved(prd)


def main() -> int:
    compared = sys.argv[1:2] == ["--compare"] and len(sys.argv) == 3
    if sys.argv[1:] and not compared:
        print(__doc__)
        return 2
    try:
        return _compare(Path(sys.argv[2])) if compared else _record()
    except Exception as error:
        # Python's own exit for it, 1, says that production changed.
        _say(f"it could not tell: {type(error).__name__}: {error}")
        return 2


if __name__ == "__main__":
    sys.exit(main())
