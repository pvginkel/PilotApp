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
containers' images.

A promotion may be rolling production meanwhile, and its old pod is gone before
the new one is there, so a reading waits, eleven minutes at most, for a listing
of one pod that is not terminating, and then takes what is there.

Exit status:
    0  recorded, or production is as it was
    1  production is not as it was
    2  the pods could not be listed, or the record not read
"""

import json
import os
import subprocess
import sys
import time
from pathlib import Path

LIST_PODS = [
    "cexec", "iac", "kubectl", "-n", "pilot-prd", "get", "pods",
    "-l", "app.kubernetes.io/name=pilot", "--request-timeout=10s", "-o", "json",
]  # fmt: skip
LIST_INTERVAL = 5
ROLL_WAIT = 660
"""How many seconds a roll may still take: Argo CD's ten minutes, and one over."""


def _listing() -> tuple[str, bool] | None:
    """The pods' lines and whether one pod stands, or None where the listing
    failed."""
    try:
        listed = subprocess.run(LIST_PODS, capture_output=True, text=True, check=True)
        pods = json.loads(listed.stdout)["items"]
    except (OSError, ValueError) as error:
        print(f"production-record: no listing: {error}", flush=True)
        return None
    except subprocess.CalledProcessError as error:
        print(f"production-record: no listing: {error.stderr.strip()}", flush=True)
        return None
    lines = [
        " ".join(
            [pod["metadata"]["name"], *(c["image"] for c in pod["spec"]["containers"])]
        )
        for pod in pods
    ]
    leaving = any("deletionTimestamp" in pod["metadata"] for pod in pods)
    return "".join(f"{line}\n" for line in sorted(lines)), len(
        pods
    ) == 1 and not leaving


def _read() -> str | None:
    """The pods' lines once one pod stands, or as they are when the wait ends."""
    deadline = time.monotonic() + ROLL_WAIT
    while True:
        listing = _listing()
        if listing is not None and listing[1]:
            return listing[0]
        if time.monotonic() >= deadline:
            return None if listing is None else listing[0]
        time.sleep(LIST_INTERVAL)


def main() -> int:
    compared = sys.argv[1:2] == ["--compare"] and len(sys.argv) == 3
    if sys.argv[1:] and not compared:
        print(__doc__)
        return 2
    if compared:
        try:
            recorded = Path(sys.argv[2]).read_text()
        except OSError as error:
            print(f"production-record: no record: {error}")
            return 2
    now = _read()
    if now is None:
        return 2
    if not compared:
        root = Path(__file__).resolve().parents[1]
        out = Path(os.environ.get("DEV_DELIVERY_DIR") or root / "tmp" / "delivery")
        out.mkdir(parents=True, exist_ok=True)
        (out / "production").write_text(now)
        print(
            f"production-record: production's pod, in {out / 'production'}:\n{now}",
            end="",
        )
        return 0
    if now == recorded:
        print(f"production-record: pilot-prd is as it was:\n{now}", end="")
        return 0
    print(f"production-record: pilot-prd was:\n{recorded}and is:\n{now}", end="")
    return 1


if __name__ == "__main__":
    sys.exit(main())
