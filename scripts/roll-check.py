#!/usr/bin/env python3
"""The roll check: watch pilot-dev from before a push until its old pod is gone.

Usage:
    scripts/roll-check.py [--timeout SECONDS] -- <push command...>

For example, in the background:
    timeout 6900 scripts/roll-check.py -- git push origin main

pilot-dev rolls by starting the new pod beside the old one and retiring the old
one once the new one is ready (docs/slice-test-deployed.md § The roll check). The
check rides the roll a push causes, and holds the push until it is measuring:

1. It lists pilot-dev's pods, up to three tries of 10 s each, and stops unless
   the listing names exactly one pod, the old one, in tmp/roll/old.
2. It reads the site (`/`, the UI's nginx, 200) and `/api/auth/self` (the
   backend through that nginx, 401: no session) every half second, each
   answer's UTC time, status and URL appended to tmp/roll/probes.
3. Once both URLs have answered, it runs the push command, its output passed
   through. A push that fails ends the check.
4. It lists the pods every 5 s, appended to tmp/roll/pods with the time, until
   the old pod is gone, its termination included, or until --timeout (6600 s)
   after the push.
5. Beside that, where the push moved this checkout's origin/main, a
   `track_build.py` of its own follows the PilotApp/Build-Main build of the
   commit, its progress in tmp/roll/build, and the check ends as soon as that
   build has ended other than green, since nothing will roll. A build another
   one superseded is followed into that one, which carries the commit. With no
   build to follow, a PilotDeploy push's among them, only step 4 ends the check.
6. It prints how often each URL gave each status, the failed reads' first and
   last times, and the pod the roll produced, also in tmp/roll/new.

Exit status:
    0  the old pod is gone and every read answered as expected
    1  a read failed: a status other than the URL's own (000 is no answer)
    2  the old pod outlived the check, every read as expected
    3  both: a read failed and the old pod outlived the check
    4  no check: the pod listing failed, or named no pod or two (a roll under
       way); the push was not run
    5  the push command failed; nothing was measured
    6  the build the push started ended other than green, so nothing rolled;
       every read as expected
    7  both: a read failed and the build ended other than green
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from collections import Counter
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "tmp" / "roll"

PROBES = {
    "https://pilot-dev.home/": 200,
    "https://pilot-dev.home/api/auth/self": 401,
}
"""Each URL the check reads, and the status it answers when nothing is wrong."""

LIST_PODS = [
    "cexec", "iac", "kubectl", "-n", "pilot-dev", "get", "pods",
    "-l", "app.kubernetes.io/name=pilot", "--no-headers", "--request-timeout=10s",
]  # fmt: skip
FIRST_LISTING_TRIES = 3
PROBE_INTERVAL = 0.5
PROBE_TIMEOUT = 5
LIST_INTERVAL = 5
WINDOW = 6600
"""How long after the push the old pod may stand: the build's whole wait, the
120 s it may take to appear, the build at the Jenkinsfile's 90-minute cap, the
120 s Argo CD may take to see the pin commit and its ten-minute roll deadline,
with the old pod's 70 s termination after it (docs/slice-test-deployed.md)."""

TRACK_BUILD = [
    "track_build.py", "PilotApp/Build-Main", "--appear-timeout", "120",
    "--no-wait-downstream", "--no-follow-argocd", "--log-dir", str(OUT),
]  # fmt: skip
"""Follows the pushed commit's build to its own end: 0 is green, 1 any other
result with a summary on stdout, and anything else a build not followed."""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args: object, **kwargs: object) -> None:
        return None


_opener = urllib.request.build_opener(_NoRedirect)


def _now() -> str:
    return datetime.now(UTC).strftime("%H:%M:%S.%f")[:-3]


def _status(url: str) -> str:
    """The URL's status as curl's `%{http_code}` gives it, `000` for none."""
    try:
        with _opener.open(url, timeout=PROBE_TIMEOUT) as response:
            return str(response.status)
    except urllib.error.HTTPError as error:
        return str(error.code)
    except Exception:
        return "000"


class Probes:
    """Two readers, one per URL, appending every answer to tmp/roll/probes."""

    def __init__(self) -> None:
        self.answers: list[tuple[str, str, str]] = []
        self.lock = threading.Lock()
        self.stop = threading.Event()
        self.file = (OUT / "probes").open("a", buffering=1)
        self.threads = [
            threading.Thread(target=self._read, args=(url,), daemon=True)
            for url in PROBES
        ]

    def start(self) -> None:
        for thread in self.threads:
            thread.start()

    def _read(self, url: str) -> None:
        while not self.stop.is_set():
            status = _status(url)
            at = _now()
            with self.lock:
                self.answers.append((at, status, url))
                self.file.write(f"{at} {status} {url}\n")
            self.stop.wait(PROBE_INTERVAL)

    def measuring(self) -> bool:
        with self.lock:
            return {url for _, _, url in self.answers} == set(PROBES)

    def end(self) -> None:
        self.stop.set()
        for thread in self.threads:
            thread.join(PROBE_TIMEOUT + 1)
        self.file.close()

    def failed(self) -> list[tuple[str, str, str]]:
        with self.lock:
            return [a for a in self.answers if a[1] != str(PROBES[a[2]])]

    def tally(self) -> list[str]:
        with self.lock:
            counts = Counter((url, status) for _, status, url in self.answers)
        return [
            f"{count:7d} {url} {status}"
            for (url, status), count in sorted(counts.items())
        ]


def _pods() -> list[str] | None:
    """The pods' lines, or None when the listing failed."""
    result = subprocess.run(LIST_PODS, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        return None
    return [line for line in result.stdout.splitlines() if line.strip()]


def _first_listing() -> list[str] | None:
    for attempt in range(1, FIRST_LISTING_TRIES + 1):
        pods = _pods()
        if pods is not None:
            return pods
        print(f"roll-check: pod listing {attempt} of {FIRST_LISTING_TRIES} failed")
    return None


def _origin_main() -> str:
    """The commit of this checkout's origin/main, which a push to it moves."""
    command = ["git", "-C", str(ROOT), "rev-parse", "--verify", "origin/main"]
    result = subprocess.run(command, capture_output=True, text=True, check=False)
    return result.stdout.strip()


def _track(sha: str) -> subprocess.Popen[str] | None:
    """The tracker of the commit's build, or None when it does not start."""
    with (OUT / "build").open("w") as progress:
        try:
            return subprocess.Popen(
                [*TRACK_BUILD, "--hash", sha],
                stdout=subprocess.PIPE,
                stderr=progress,
                text=True,
            )
        except OSError as error:
            print(f"roll-check: the build is not followed: {error}")
            return None


def _old_pod(pods: list[str] | None) -> str | None:
    """The one pod the first listing names, or None, with the reason printed."""
    if pods is None or len(pods) != 1:
        if pods is None:
            print("roll-check: no check: the pod listing failed three times")
        else:
            print(f"roll-check: no check: {len(pods)} pods, not one")
            print("\n".join(pods))
        print("roll-check: the push was not run")
        return None
    old = pods[0].split()[0]
    (OUT / "old").write_text(f"{old}\n")
    print(f"roll-check: the old pod is {old}")
    return old


def _red(tracker: subprocess.Popen[str]) -> str:
    """The summary of an ended build that is not green; empty for a green one and
    for one that was not followed, which is printed."""
    summary = tracker.communicate()[0].strip()
    if tracker.returncode == 1 and summary:
        return summary
    if tracker.returncode != 0:
        print("roll-check: the build is not followed (tmp/roll/build)")
    return ""


@dataclass
class Roll:
    """What the watch saw: the last listing of the pods, whether the old pod is
    gone from it, and the summary of a build that ended other than green."""

    pods: list[str]
    gone: bool = False
    red: str = ""


def _watch(
    pods: list[str], old: str, tracker: subprocess.Popen[str] | None, timeout: int
) -> Roll:
    """Lists the pods until the old one is gone, the build has ended other than
    green or the window has passed."""
    deadline = time.monotonic() + timeout
    roll = Roll(pods)
    with (OUT / "pods").open("a", buffering=1) as log:
        while time.monotonic() < deadline:
            listed = _pods()
            if listed is not None:
                roll.pods = listed
                at = datetime.now(UTC).strftime("%H:%M:%S")
                log.writelines(f"{at} {line}\n" for line in listed)
                if not any(line.split()[0] == old for line in listed):
                    roll.gone = True
                    break
            if tracker is not None and tracker.poll() is not None:
                roll.red = _red(tracker)
                if roll.red:
                    break
                tracker = None
            time.sleep(LIST_INTERVAL)
    return roll


def _report(old: str, roll: Roll, probes: Probes, timeout: int) -> int:
    """Prints what the reads and the roll came to; the check's exit status."""
    new = [line.split()[0] for line in roll.pods if line.split()[0] != old]
    (OUT / "new").write_text("".join(f"{name}\n" for name in new))
    print("roll-check: the reads, by URL and status:")
    print("\n".join(probes.tally()))
    failed = probes.failed()
    if failed:
        print(
            f"roll-check: {len(failed)} reads failed,"
            f" the first at {failed[0][0]}, the last at {failed[-1][0]}"
            " (tmp/roll/probes and tmp/roll/pods have each)"
        )
    if roll.gone:
        print(f"roll-check: the old pod {old} is gone; the new pod: {' '.join(new)}")
    elif roll.red:
        print(roll.red)
        print("roll-check: the build ended other than green: no roll to wait for")
    else:
        print(f"roll-check: the old pod {old} outlived the check ({timeout} s)")
    return (1 if failed else 0) | (0 if roll.gone else 6 if roll.red else 2)


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--timeout", type=int, default=WINDOW)
    parser.add_argument("push", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    push = args.push[1:] if args.push[:1] == ["--"] else args.push
    if not push:
        parser.error("the push command is missing: ... -- <push command...>")

    OUT.mkdir(parents=True, exist_ok=True)
    for stale in OUT.iterdir():
        stale.unlink()

    pods = _first_listing()
    old = _old_pod(pods)
    if pods is None or old is None:
        return 4

    probes = Probes()
    probes.start()
    tracker = None
    try:
        while not probes.measuring():
            time.sleep(0.1)
        print(f"roll-check: measuring since {_now()}; pushing: {' '.join(push)}")
        before = _origin_main()
        if subprocess.run(push, check=False).returncode != 0:
            print("roll-check: the push failed; nothing was measured")
            return 5
        pushed = _origin_main()
        if pushed != before:
            tracker = _track(pushed)
        roll = _watch(pods, old, tracker, args.timeout)
    finally:
        if tracker is not None:
            tracker.kill()
        probes.end()
    return _report(old, roll, probes, args.timeout)


if __name__ == "__main__":
    sys.exit(main())
