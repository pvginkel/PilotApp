#!/usr/bin/env python3
"""Production's pod and images, recorded before a push and compared after it.

Usage:
    scripts/production-record.py                    # records
    scripts/production-record.py --compare <file>   # against such a record

No push of a slice's reaches production, which follows PilotDeploy's `prd`
branch: the operator's promotion alone moves it. This shows it. The run loop's
driver records before every push of PilotApp and PilotDeploy (`before` in
.aiworkflowrc's [delivery] table, docs/slice-delivery.md § Before the push),
into `production` in the folder DEV_DELIVERY_DIR names, `tmp/delivery` without
one, and Acceptance compares (docs/slice-test-deployed.md, step 1). Both print
what they read: a line for each of pilot-prd's pods, its name and its
containers' images. A pod that ended, `Failed` or `Succeeded`, has none: it runs
nothing, and an eviction leaves one that nothing deletes.

The comparison goes by the images. The operator promotes when they like, so
other images are no finding where they are the ones that PilotDeploy's `prd` on
origin pins now, which it fetches in the clone beside this checkout.

A promotion may be rolling production meanwhile, and its old pod is gone before
the new one is there, so a reading waits, eleven minutes at most, for one pod
that is not terminating, and then takes what is there.

Exit status:
    0  recorded; or production runs the images it ran, or those of a promotion
       since, and the output says which
    1  production runs other images, and no promotion's, or it has no pod
    2  it could not tell: no listing of the pods was answered, the record is not
       read, or PilotDeploy is not fetched where it is needed
"""

import json
import os
import subprocess
import sys
import time
from pathlib import Path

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

GIT_LIMIT = 120
NO_POD = "no pod\n"

ENDED = ("Failed", "Succeeded")
"""The phases of a pod that runs nothing and never will."""

PINS = {"pilot": "registry:5000/pilot", "pilotUI": "registry:5000/pilot-ui"}
"""The keys of a stage's values, under `images`, that pin the pod's images, each
with the image that the chart puts before the pin."""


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


def _promoted() -> set[str]:
    """The pod's images as the commit production follows pins them."""
    git = ["git", "-C", str(ROOT.parent / "PilotDeploy")]
    subprocess.run([*git, "fetch", "--quiet", "origin"], check=True, timeout=GIT_LIMIT)
    show = [*git, "show", "origin/prd:config/prd/values.yaml"]
    values = subprocess.run(
        show, stdout=subprocess.PIPE, check=True, timeout=GIT_LIMIT
    ).stdout
    pins = yaml.safe_load(values)["images"]
    return {f"{image}{pins[key]}" for key, image in PINS.items()}


def _record() -> int:
    now = _read()
    out = Path(os.environ.get("DEV_DELIVERY_DIR") or ROOT / "tmp" / "delivery")
    out.mkdir(parents=True, exist_ok=True)
    (out / "production").write_text(now)
    _say(f"production's pod, in {out / 'production'}:\n{now or NO_POD}")
    return 0


def _compare(file: Path) -> int:
    recorded, now = file.read_text(), _read()
    if now == recorded:
        _say(f"pilot-prd is as it was:\n{now or NO_POD}")
        return 0
    _say(f"pilot-prd was:\n{recorded or NO_POD}and is:\n{now or NO_POD}")
    if _images(now) == _images(recorded):
        _say("the same images, in a pod started anew")
        return 0
    promoted = _promoted()
    pinned = f"PilotDeploy's prd pins {', '.join(sorted(promoted))}"
    if _images(now) == promoted:
        _say(f"the operator promoted meanwhile: {pinned}")
        return 0
    _say(f"no promotion's images: {pinned}")
    return 1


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
