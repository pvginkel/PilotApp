#!/usr/bin/env python3
"""The roll check: watch pilot-dev from before a push until its new pod serves.

Usage:
    scripts/roll-check.py [--timeout SECONDS] -- <push command...>

For example, in the background:
    timeout 5100 scripts/roll-check.py -- git push origin main

pilot-dev rolls under the strategy Recreate: the old pod is gone before the new
one starts, so every roll has a gap in which the site answers nothing. The check
says how long it was, and fails on a read that failed outside it. It rides the
roll a push causes, and holds the push until it is measuring:

1. It lists pilot-dev's pods, up to three tries of 10 s each, and stops unless
   the listing names exactly one pod, the old one, in tmp/roll/old.
2. It reads the site (`/`, the UI's nginx, 200) and `/api/auth/self` (the
   backend through that nginx, 401: no session) every half second, each
   answer's UTC time, status and URL appended to tmp/roll/probes.
3. Once both URLs have answered, it runs the push command, its output passed
   through. A push that fails ends the check.
4. It lists the pods every 5 s, appended to tmp/roll/pods with the time: name,
   phase, each container's readiness, the pod's own, and its deletion's time and
   grace. It goes on until the site has been back for 15 s, or for ten minutes
   from the gap's start where it does not come back, and never longer than
   --timeout (4800 s) after the push.
5. Beside that, where the push moved this checkout's origin/main, a
   `track_build.py` of its own follows the PilotApp/Build-Main build of the
   commit, its progress in tmp/roll/build, and the check ends as soon as that
   build has ended and rolls nothing: other than green, or green with no pin
   line in the console Jenkins gives of it, as a build that skips its work ends
   (scripts/skip-build.py). A build another one superseded is followed into that
   one, which carries the commit. With no build to follow, a PilotDeploy push's
   among them, only step 4 ends the check, and so it does once the old pod's
   termination has started: a roll under way is watched to its end.
6. It prints how often each URL gave each status, the first and last times of
   the reads that failed outside the gap, how long the site was down and from
   when to when, and the pod the roll produced, also in tmp/roll/new.

The gap, in which a failed read is the strategy's and no failure:
    It opens when the old pod stops serving, 15 s after its termination started,
    which the pod's own data gives (its deletion's time less its grace). The API
    server's clock is not this machine's: the gap opens 2 s before that time,
    though never before the last listing that showed the old pod with no
    termination, and at that listing where none caught the termination. A read
    counts by when it began.
    It closes for each URL by itself, at its first good read after the old pod
    was gone, which only the new pod can have given. The front door may need a
    moment after the new pod is ready, and one URL may be back before the other:
    those failed reads are the gap's. One that fails after its URL came back is
    a failure.
    The site is back once both URLs are and a listing showed the new pod ready.
    It was down from when the first failed read in the gap began until both URLs
    were back.
    With no termination there is no gap, and every failed read is a failure.

Exit status, where a failed read is one outside the gap with another status than
its URL's own (000 is no answer):
    0  the new pod is ready, the site was down for two minutes at most, and no
       read failed
    1  as 0, but a read failed
    2  the old pod outlived the check: no roll came, or its termination did not
       end
    3  as 2, and a read failed
    4  no check: the pod listing failed, or named no pod or two (a roll under
       way); the push was not run
    5  the push command failed; nothing was measured
    6  the build the push started ended other than green, so nothing rolled
    7  as 6, and a read failed
    8  the build the push started ended green and wrote no pin, so nothing
       rolled
    9  as 8, and a read failed
    10 the site came back, but was down for over two minutes
    11 as 10, and a read failed
    12 the old pod is gone and the roll did not end: no new pod got ready, or one
       did and a URL still does not answer as expected
    13 as 12, and a read failed
"""

from __future__ import annotations

import argparse
import base64
import http.client
import os
import re
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from collections import Counter
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import TextIO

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
    "-o", "custom-columns=NAME:.metadata.name,PHASE:.status.phase,"
    "CONTAINERS:.status.containerStatuses[*].ready,"
    'READY:.status.conditions[?(@.type=="Ready")].status,'
    "DELETION:.metadata.deletionTimestamp,GRACE:.metadata.deletionGracePeriodSeconds",
]  # fmt: skip
"""One line a pod, `<none>` for a column it has no value for."""

FIRST_LISTING_TRIES = 3
PROBE_INTERVAL = 0.5
PROBE_TIMEOUT = 5
LIST_INTERVAL = 5
WINDOW = 4800
"""How long after the push the check goes on at most: the build's whole wait, the
120 s it may take to appear, the build at the Jenkinsfile's 60-minute cap, the
120 s Argo CD may take to see the pin commit and its ten-minute roll deadline,
which holds the old pod's termination and the new pod's start, with SETTLE after
it (docs/slice-test-deployed.md)."""

SERVES = timedelta(seconds=15)
"""How long the old pod serves once its termination has started: the wait each
container's preStop begins with (PilotDeploy's chart)."""

CLOCKS = timedelta(seconds=2)
"""How far the API server's clock may be from this machine's."""

GAP_LIMIT = 120
"""How many seconds the site may be down in a roll."""

BACK_WITHIN = 600
"""How many seconds after the gap opened the check still waits for a site that is
not back: what track_build.py gives Argo CD for the whole roll, so its diagnosis
of a roll that failed is there by then."""

SETTLE = 15
"""How many seconds the site is still read once it is back."""

TRACK_BUILD = [
    "track_build.py", "PilotApp/Build-Main", "--appear-timeout", "120",
    "--no-wait-downstream", "--no-follow-argocd", "--log-dir", str(OUT),
]  # fmt: skip
"""Follows the pushed commit's build to its own end, with a summary on stdout: 0
is green, 1 any other result, and anything else a build not followed."""

GREEN_BUILD = re.compile(r"^PilotApp/Build-Main\s+#(\d+)\s+SUCCESS\s", re.MULTILINE)
"""A green build's row in that summary."""

PINS = re.compile(
    r"^(?:\[\S+\] )?pvginkel/PilotDeploy [0-9a-f]{40} pins ", re.MULTILINE
)
"""The line on which a build's console names the commit it wrote its pins in
(JenkinsPipelineUtils' cicd.writeVersionPins)."""

CONSOLE_TIMEOUT = 30


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args: object, **kwargs: object) -> None:
        return None


_opener = urllib.request.build_opener(_NoRedirect)


def _now() -> datetime:
    return datetime.now(UTC)


def _clock(moment: datetime) -> str:
    return moment.strftime("%H:%M:%S.%f")[:-3]


def _status(url: str) -> str:
    """The URL's status as curl's `%{http_code}` gives it, `000` for none."""
    try:
        with _opener.open(url, timeout=PROBE_TIMEOUT) as response:
            return str(response.status)
    except urllib.error.HTTPError as error:
        return str(error.code)
    except Exception:
        return "000"


@dataclass(frozen=True)
class Read:
    """One read: when it began, when its answer came, and what it was."""

    began: datetime
    at: datetime
    status: str
    url: str

    @property
    def good(self) -> bool:
        return self.status == str(PROBES[self.url])


@dataclass
class Reads:
    """The reads against a roll's gap: the failed ones outside it, the failed
    ones in it, and when each URL came back."""

    outside: list[Read] = field(default_factory=list)
    inside: list[Read] = field(default_factory=list)
    returns: dict[str, datetime] = field(default_factory=dict)

    @property
    def back(self) -> datetime | None:
        """When both URLs were back, or None while one is not."""
        return max(self.returns.values()) if len(self.returns) == len(PROBES) else None

    @property
    def fell(self) -> datetime | None:
        """When the first failed read in the gap began, or None with none there.
        A read of a site that is down can take seconds to fail."""
        return min((read.began for read in self.inside), default=None)

    @property
    def down(self) -> float:
        """How many seconds the site was down, once it is back."""
        if self.back is None or self.fell is None:
            return 0
        return (self.back - self.fell).total_seconds()


class Probes:
    """Two readers, one per URL, appending every answer to tmp/roll/probes."""

    def __init__(self) -> None:
        self.answers: list[Read] = []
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
            began = _now()
            status = _status(url)
            with self.lock:
                read = Read(began, _now(), status, url)
                self.answers.append(read)
                self.file.write(f"{_clock(read.at)} {status} {url}\n")
            self.stop.wait(PROBE_INTERVAL)

    def measuring(self) -> bool:
        with self.lock:
            return {read.url for read in self.answers} == set(PROBES)

    def end(self) -> None:
        self.stop.set()
        for thread in self.threads:
            thread.join(PROBE_TIMEOUT + 1)
        self.file.close()

    def against(self, opened: datetime | None, gone: datetime | None) -> Reads:
        """The reads so far, against a gap that opened then and an old pod gone
        since then, each None for what has not happened."""
        reads = Reads()
        with self.lock:
            answers = list(self.answers)
        for read in answers:
            if read.good:
                if gone is not None and read.began >= gone:
                    reads.returns.setdefault(read.url, read.at)
            elif opened is None or read.began < opened or read.url in reads.returns:
                reads.outside.append(read)
            else:
                reads.inside.append(read)
        return reads

    def tally(self) -> list[str]:
        with self.lock:
            counts = Counter((read.url, read.status) for read in self.answers)
        return [
            f"{count:7d} {url} {status}"
            for (url, status), count in sorted(counts.items())
        ]


@dataclass(frozen=True)
class Pod:
    """One pod of a listing: its line, its name, whether it is ready, and when its
    termination started."""

    line: str
    name: str
    ready: bool
    terminating: datetime | None


def _pod(line: str) -> Pod:
    name, _, _, ready, deletion, grace = line.split()
    terminating = None
    if deletion != "<none>":
        terminating = datetime.fromisoformat(deletion) - timedelta(seconds=int(grace))
    return Pod(line, name, ready == "True" and terminating is None, terminating)


def _pods() -> list[Pod] | None:
    """The pods, or None when the listing failed."""
    result = subprocess.run(LIST_PODS, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        return None
    return [_pod(line) for line in result.stdout.splitlines() if line.strip()]


def _first_listing() -> list[Pod] | None:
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


def _old_pod(pods: list[Pod] | None) -> str | None:
    """The one pod the first listing names, or None, with the reason printed."""
    if pods is None or len(pods) != 1:
        if pods is None:
            print("roll-check: no check: the pod listing failed three times")
        else:
            print(f"roll-check: no check: {len(pods)} pods, not one")
            print("\n".join(pod.line for pod in pods))
        print("roll-check: the push was not run")
        return None
    old = pods[0].name
    (OUT / "old").write_text(f"{old}\n")
    print(f"roll-check: the old pod is {old}")
    return old


def _wrote_pins(number: str) -> bool:
    """Whether the build's console has the line of a pin commit."""
    url = f"{os.environ['JENKINS_URL']}/job/PilotApp/job/Build-Main/{number}"
    account = f"{os.environ['JENKINS_USER']}:{os.environ['JENKINS_TOKEN']}"
    basic = base64.b64encode(account.encode()).decode()
    request = urllib.request.Request(
        f"{url}/consoleText", headers={"Authorization": f"Basic {basic}"}
    )
    with _opener.open(request, timeout=CONSOLE_TIMEOUT) as response:
        return PINS.search(response.read().decode("utf-8", "replace")) is not None


@dataclass
class NoRoll:
    """A build that ended and rolls nothing: how it ended, its summary and the
    check's exit status for it."""

    ended: str
    summary: str
    status: int


def _no_roll(tracker: subprocess.Popen[str]) -> NoRoll | None:
    """What an ended build that rolls nothing came to; None for one that wrote
    pins, and for one that was not followed, which is printed."""
    summary = tracker.communicate()[0].strip()
    if tracker.returncode == 1 and summary:
        return NoRoll("other than green", summary, 6)
    green = GREEN_BUILD.findall(summary)
    if tracker.returncode != 0 or not green:
        print("roll-check: the build is not followed (tmp/roll/build)")
        return None
    try:
        pinned = any(_wrote_pins(number) for number in green)
    except (OSError, http.client.HTTPException) as error:
        print(f"roll-check: the green build's console is not read: {error}")
        return None
    return None if pinned else NoRoll("green and wrote no pin", summary, 8)


@dataclass
class Roll:
    """What the listings showed of the old pod's end and the new one's start, and
    a build that ended and rolls nothing."""

    old: str
    standing: datetime
    """The last time the old pod is known to have had no termination."""
    opened: datetime | None = None
    """When the gap opened."""
    gone: datetime | None = None
    """When a listing first missed the old pod."""
    ready: bool = False
    """Whether a listing showed a new pod ready."""
    new: list[str] = field(default_factory=list)
    """The other pods of the last listing."""
    no_roll: NoRoll | None = None

    def listed(self, pods: list[Pod], began: datetime, ended: datetime) -> None:
        """Takes in one listing, asked for and answered at these times."""
        old = next((pod for pod in pods if pod.name == self.old), None)
        if old is not None and old.terminating is None:
            self.standing = began
        elif self.opened is None:
            self.opened = self.standing
            if old is not None and old.terminating is not None:
                self.opened = max(self.standing, old.terminating + SERVES - CLOCKS)
        if old is None and self.gone is None:
            self.gone = ended
        self.new = [pod.name for pod in pods if pod.name != self.old]
        self.ready = self.ready or any(p.ready for p in pods if p.name != self.old)

    def over(self, reads: Reads) -> bool:
        """Whether an opened gap needs no more watching: the site is back and has
        settled, or it is not back and had its time."""
        if self.opened is None:
            return False
        if self.ready and reads.back is not None:
            return _now() >= reads.back + timedelta(seconds=SETTLE)
        return _now() >= self.opened + timedelta(seconds=BACK_WITHIN)


def _list(roll: Roll, log: TextIO) -> None:
    began = _now()
    pods = _pods()
    ended = _now()
    if pods is not None:
        log.writelines(f"{ended:%H:%M:%S} {pod.line}\n" for pod in pods)
        roll.listed(pods, began, ended)


def _watch(
    roll: Roll, probes: Probes, tracker: subprocess.Popen[str] | None, timeout: int
) -> None:
    """Lists the pods until the roll is over, the build has ended and rolls
    nothing or the window has passed."""
    deadline = time.monotonic() + timeout
    with (OUT / "pods").open("a", buffering=1) as log:
        while time.monotonic() < deadline:
            _list(roll, log)
            if roll.over(probes.against(roll.opened, roll.gone)):
                return
            if (
                roll.opened is None
                and tracker is not None
                and tracker.poll() is not None
            ):
                roll.no_roll = _no_roll(tracker)
                if roll.no_roll is not None:
                    return
                tracker = None
            time.sleep(LIST_INTERVAL)


def _report_gap(reads: Reads) -> None:
    if reads.fell is None:
        print("roll-check: no read failed in the roll's gap")
    elif reads.back is None:
        print(f"roll-check: the site is down since {_clock(reads.fell)}")
    else:
        over = f", over the limit of {GAP_LIMIT} s" if reads.down > GAP_LIMIT else ""
        print(
            f"roll-check: the site was down for {reads.down:.1f} s,"
            f" from {_clock(reads.fell)} to {_clock(reads.back)}{over}"
        )


def _report_roll(roll: Roll, reads: Reads, timeout: int) -> int:
    """Prints what the roll came to; the check's exit status, the reads that
    failed outside the gap aside."""
    if roll.no_roll is not None:
        print(roll.no_roll.summary)
        print(f"roll-check: the build ended {roll.no_roll.ended}: no roll to wait for")
        return roll.no_roll.status
    if roll.opened is None:
        print(f"roll-check: the old pod {roll.old} outlived the check ({timeout} s)")
        return 2
    _report_gap(reads)
    if roll.gone is None:
        print(f"roll-check: the old pod {roll.old} is terminating, and not gone")
        return 2
    new = " ".join(roll.new) or "none"
    print(f"roll-check: the old pod {roll.old} is gone; the new pod: {new}")
    if not roll.ready or reads.back is None:
        lack = "the site did not come back" if roll.ready else "no new pod got ready"
        print(f"roll-check: the roll did not end: {lack}")
        return 12
    return 10 if reads.down > GAP_LIMIT else 0


def _report(roll: Roll, probes: Probes, timeout: int) -> int:
    """Prints what the reads and the roll came to; the check's exit status."""
    (OUT / "new").write_text("".join(f"{name}\n" for name in roll.new))
    print("roll-check: the reads, by URL and status:")
    print("\n".join(probes.tally()))
    reads = probes.against(roll.opened, roll.gone)
    if reads.outside:
        print(
            f"roll-check: {len(reads.outside)} reads failed outside a roll's gap,"
            f" the first at {_clock(reads.outside[0].at)},"
            f" the last at {_clock(reads.outside[-1].at)}"
            " (tmp/roll/probes and tmp/roll/pods have each)"
        )
    return _report_roll(roll, reads, timeout) | (1 if reads.outside else 0)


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

    began = _now()
    old = _old_pod(_first_listing())
    if old is None:
        return 4

    roll = Roll(old, standing=began)
    probes = Probes()
    probes.start()
    tracker = None
    try:
        while not probes.measuring():
            time.sleep(0.1)
        since = _clock(_now())
        print(f"roll-check: measuring since {since}; pushing: {' '.join(push)}")
        before = _origin_main()
        if subprocess.run(push, check=False).returncode != 0:
            print("roll-check: the push failed; nothing was measured")
            return 5
        pushed = _origin_main()
        if pushed != before:
            tracker = _track(pushed)
        _watch(roll, probes, tracker, args.timeout)
    finally:
        if tracker is not None:
            tracker.kill()
        probes.end()
    return _report(roll, probes, args.timeout)


if __name__ == "__main__":
    sys.exit(main())
