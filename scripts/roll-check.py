#!/usr/bin/env python3
"""The roll check: watch pilot-dev from before a push until its new pod serves.

Usage:
    scripts/roll-check.py [--timeout SECONDS] -- <push command...>

For example, in the background:
    scripts/roll-check.py -- git push origin main

pilot-dev rolls under the strategy Recreate: the old pod is gone before the new
one starts, so every roll has a gap in which the site answers nothing. The check
says how long it was, and fails on a read that failed outside it. It rides the
roll a push causes, and holds the push until it is measuring. Its files are in
`roll` in the folder DEV_DELIVERY_DIR names, in tmp/roll without one:

1. It lists pilot-dev's pods, up to three tries, and takes the one to watch, the
   old pod, named in `old`: the one that is ready, or the only one there is.
   Without either it stops, since nothing serves. A pod that ended, `Failed` or
   `Succeeded`, counts in no listing: it serves nothing, never will, and no roll
   deletes it. An eviction leaves one.
2. It reads the site (`/`, the UI's nginx, 200) and `/api/auth/self` (the
   backend through that nginx, 401: no session) every half second, each
   answer's UTC time, status and URL appended to `probes`.
3. Once both URLs have answered, it runs the push command, its output passed
   through. A push that fails, or takes over two minutes, ends the check.
4. It lists the pods every 5 s, appended to `pods` with the time: name, phase,
   each container's readiness, the pod's own, its deletion's time and grace, and
   its template's hash. No pod of the first listing is taken for the new one, nor
   any of the old pod's template, which every roll changes: an old pod that is
   evicted or deleted has one like it from its ReplicaSet, which is then the one
   to watch. Once the gap has opened it goes on until the site has been back for
   15 s, or for ten minutes from the gap's start where it does not come back.
   Where none opens it ends --timeout (8220 s) after the push at the latest.
5. Beside that, where the push moved this checkout's origin/main, a
   `track_build.py` of its own follows the PilotApp/Build-Main build of the
   commit, its progress in `build` and its summary in `summary`. A build another
   one superseded is followed into that one, which carries the commit. Its end
   is the check's too where it rolls nothing: other than green, or green with no
   pin line in the console Jenkins gives of it, as a build that skips its work
   ends (scripts/build-parts.py). One that wrote its pins leaves the roll 15
   minutes, and one that is not followed and may still run 75, so that a sync
   that fails or a build that never came does not hold the stage for the rest of
   the window. Once the old pod's termination has started only step 4 ends the
   check, and so it does for a push that starts no build, one of PilotDeploy's: a
   roll under way is watched to its end.
6. It prints how often each URL gave each status, the first and last times of
   the reads that failed outside the gap, how long the site was down and from
   when to when, and the pod the roll produced, also in `new`.

It ends by itself, whatever hangs: each command it runs has a limit.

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
    With no roll there is no gap, and every failed read is a failure: the end of
    an old pod whose own ReplicaSet replaces it opens none.

Exit status, where a failed read is one outside the gap with another status than
its URL's own (000 is no answer):
    0  the new pod is ready, the site was down for two minutes at most, and no
       read failed
    1  as 0, but a read failed
    2  the old pod outlived the check: no roll came, or its termination did not
       end
    3  as 2, and a read failed
    4  no check: the pod listing failed or named no pod to watch, or the site's
       first reads hung; the push was not run
    5  the push command failed, or was cut off after two minutes, in which case
       it may have gone out; nothing was measured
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
    14 the check itself broke, its error in the output: whether the push went out
       and what it rolled is not known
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
import traceback
import urllib.error
import urllib.request
from collections import Counter
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import TextIO

ROOT = Path(__file__).resolve().parent.parent
OUT = Path(os.environ.get("DEV_DELIVERY_DIR") or ROOT / "tmp") / "roll"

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
    "DELETION:.metadata.deletionTimestamp,GRACE:.metadata.deletionGracePeriodSeconds,"
    "TEMPLATE:.metadata.labels.pod-template-hash",
]  # fmt: skip
"""One line a pod, `<none>` for a column it has no value for."""

ENDED = ("Failed", "Succeeded")
"""The phases of a pod that serves nothing and never will."""

FIRST_LISTING_TRIES = 3
PROBE_INTERVAL = 0.5
PROBE_TIMEOUT = 5
LIST_INTERVAL = 5

LIMIT = 120
"""How many seconds git has, the push among them."""

LIST_LIMIT = 30
"""How many seconds a listing has, over the 10 s kubectl gives its request."""

MEASURING_WITHIN = 60
"""How many seconds the first read of each URL has, over PROBE_TIMEOUT."""

APPEARS_WITHIN = 120
"""How many seconds the push's build may take to appear."""

BUILD_LONGEST = 3600
"""How many seconds a build takes at most: the Jenkinsfile's own cap."""

ROLL_WINDOW = 900
"""How many seconds a roll has once the commit it rolls is on origin: the 120 s
Argo CD may take to see it, its ten-minute deadline, which holds the old pod's
termination and the new pod's start, and SETTLE after it, with room."""

WINDOW = APPEARS_WITHIN + 2 * BUILD_LONGEST + ROLL_WINDOW
"""How long after the push the check waits for a roll to begin: a build that a
newer one supersedes at its very end, that newer one, and all its roll has
(docs/slice-delivery.md)."""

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
    "track_build.py", "PilotApp/Build-Main", "--appear-timeout", str(APPEARS_WITHIN),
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

NO_CHECK = 4
NO_PUSH = 5
BROKE = 14


def _say(text: str) -> None:
    """Prints it at once: a check that is ended from outside keeps what it said."""
    print(f"roll-check: {text}", flush=True)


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
    """Two readers, one per URL, appending every answer to `probes`."""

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
        """Waits until each URL has answered; whether they did in their time."""
        deadline = time.monotonic() + MEASURING_WITHIN
        while time.monotonic() < deadline:
            with self.lock:
                if {read.url for read in self.answers} == set(PROBES):
                    return True
            time.sleep(0.1)
        return False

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
    """One pod of a listing: its line, its name, its phase, whether it is ready,
    when its termination started, and the pod template its ReplicaSet makes it of."""

    line: str
    name: str
    phase: str
    ready: bool
    terminating: datetime | None
    template: str


def _pod(line: str) -> Pod:
    name, phase, _, ready, deletion, grace, template = line.split()
    terminating = None
    if deletion != "<none>":
        terminating = datetime.fromisoformat(deletion) - timedelta(seconds=int(grace))
    serves = ready == "True" and terminating is None
    return Pod(line, name, phase, serves, terminating, template)


def _pods() -> list[Pod]:
    """The pods that have not ended. A listing that fails raises a
    SubprocessError."""
    listed = subprocess.run(
        LIST_PODS, capture_output=True, text=True, check=True, timeout=LIST_LIMIT
    )
    pods = [_pod(line) for line in listed.stdout.splitlines() if line.strip()]
    return [pod for pod in pods if pod.phase not in ENDED]


def _why(failed: subprocess.CalledProcessError | subprocess.TimeoutExpired) -> str:
    return str(failed.stderr or failed).strip()


def _first_listing() -> list[Pod]:
    """The pods before the push; none where every try failed."""
    for attempt in range(1, FIRST_LISTING_TRIES + 1):
        try:
            return _pods()
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as error:
            _say(f"pod listing {attempt} failed: {_why(error)}")
    return []


def _old_pod(pods: list[Pod]) -> Pod | None:
    """The pod to watch: the ready one, or the only one there is."""
    ready = [pod for pod in pods if pod.ready]
    if not ready and len(pods) != 1:
        return None
    return (ready or pods)[0]


def _origin_main() -> str:
    """The commit of this checkout's origin/main, which a push to it moves."""
    command = ["git", "-C", str(ROOT), "rev-parse", "--verify", "origin/main"]
    result = subprocess.run(
        command, capture_output=True, text=True, check=False, timeout=LIMIT
    )
    return result.stdout.strip()


def _pushed(push: list[str]) -> bool:
    """Runs the push; whether it succeeded, in its time."""
    try:
        return subprocess.run(push, check=False, timeout=LIMIT).returncode == 0
    except subprocess.TimeoutExpired:
        _say(f"the push was cut off after {LIMIT} s")
        return False


def _track(sha: str) -> subprocess.Popen[bytes] | None:
    """The tracker of the commit's build, or None when it does not start."""
    with (OUT / "summary").open("w") as summary, (OUT / "build").open("w") as progress:
        try:
            return subprocess.Popen(
                [*TRACK_BUILD, "--hash", sha], stdout=summary, stderr=progress
            )
        except OSError as error:
            _say(f"the build is not followed: {error}")
            return None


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


def _after_build(tracked: int) -> NoRoll | int:
    """What the build leaves to wait for, once its tracker has ended with this
    exit: nothing where it rolls nothing, else the seconds its roll may take."""
    summary = (OUT / "summary").read_text().strip()
    if tracked == 1 and summary:
        return NoRoll("other than green", summary, 6)
    green = GREEN_BUILD.findall(summary)
    if tracked != 0 or not green:
        _say(f"the build is not followed ({OUT / 'build'}), and may still run")
        return BUILD_LONGEST + ROLL_WINDOW
    try:
        if not any(_wrote_pins(number) for number in green):
            return NoRoll("green and wrote no pin", summary, 8)
        _say(f"the build ended green and wrote its pins: the roll has {ROLL_WINDOW} s")
    except (OSError, http.client.HTTPException) as error:
        _say(f"the green build's console is not read: {error}")
    return ROLL_WINDOW


@dataclass
class Roll:
    """What the listings showed of the old pod's end and the new one's start, and
    a build that ended and rolls nothing."""

    old: str
    template: str
    """The old pod's, which every roll changes."""
    before: set[str]
    """The names of the first listing's pods, none of which is the new one."""
    standing: datetime
    """The last time the old pod is known to have had no termination."""
    opened: datetime | None = None
    """When the gap opened."""
    gone: datetime | None = None
    """When a listing first missed the old pod."""
    ready: bool = False
    """Whether a listing showed a new pod ready."""
    new: list[str] = field(default_factory=list)
    """The last listing's pods that the first one did not have, of another
    template."""
    no_roll: NoRoll | None = None

    def listed(self, pods: list[Pod], began: datetime, ended: datetime) -> None:
        """Takes in one listing, asked for and answered at these times."""
        added = [pod for pod in pods if pod.name not in self.before]
        old = next((pod for pod in pods if pod.name == self.old), None)
        old = old or self._replaced(added)
        if old is not None and old.terminating is None:
            self.standing = began
        elif self.opened is None:
            self.opened = self.standing
            if old is not None and old.terminating is not None:
                self.opened = max(self.standing, old.terminating + SERVES - CLOCKS)
        if old is None and self.gone is None:
            self.gone = ended
        new = [pod for pod in added if pod.template != self.template]
        self.new = [pod.name for pod in new]
        self.ready = self.ready or any(pod.ready for pod in new)

    def _replaced(self, pods: list[Pod]) -> Pod | None:
        """The pod that takes the place of an old one that is gone, where its
        ReplicaSet made it another: that end was no roll's, and opened no gap."""
        for pod in pods:
            if pod.template == self.template:
                _say(
                    f"{self.old} ended outside a roll: {pod.name}, of the same"
                    " ReplicaSet, is watched in its place"
                )
                self.old = pod.name
                self.opened = self.gone = None
                return pod
        return None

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
    try:
        pods = _pods()
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as error:
        log.write(f"{_now():%H:%M:%S} no listing: {_why(error)}\n")
        return
    ended = _now()
    log.writelines(f"{ended:%H:%M:%S} {pod.line}\n" for pod in pods)
    roll.listed(pods, began, ended)


def _watch(
    roll: Roll, probes: Probes, tracker: subprocess.Popen[bytes] | None, timeout: int
) -> None:
    """Lists the pods until the roll is over, the build has ended and rolls
    nothing, or the window has passed with no roll begun, which the build's end can
    cut short."""
    deadline = time.monotonic() + timeout
    with (OUT / "pods").open("a", buffering=1) as log:
        while roll.opened is not None or time.monotonic() < deadline:
            _list(roll, log)
            if roll.over(probes.against(roll.opened, roll.gone)):
                return
            if (
                roll.opened is None
                and tracker is not None
                and tracker.poll() is not None
            ):
                left = _after_build(tracker.returncode)
                if isinstance(left, NoRoll):
                    roll.no_roll = left
                    return
                deadline = min(deadline, time.monotonic() + left)
                tracker = None
            time.sleep(LIST_INTERVAL)


def _report_gap(reads: Reads) -> None:
    if reads.fell is None:
        _say("no read failed in the roll's gap")
    elif reads.back is None:
        _say(f"the site is down since {_clock(reads.fell)}")
    else:
        over = f", over the limit of {GAP_LIMIT} s" if reads.down > GAP_LIMIT else ""
        _say(
            f"the site was down for {reads.down:.1f} s,"
            f" from {_clock(reads.fell)} to {_clock(reads.back)}{over}"
        )


def _report_roll(roll: Roll, reads: Reads) -> int:
    """Prints what the roll came to; the check's exit status, the reads that
    failed outside the gap aside."""
    if roll.no_roll is not None:
        print(roll.no_roll.summary)
        _say(f"the build ended {roll.no_roll.ended}: no roll to wait for")
        return roll.no_roll.status
    if roll.opened is None:
        _say(f"the old pod {roll.old} outlived the check: no roll came")
        return 2
    _report_gap(reads)
    if roll.gone is None:
        _say(f"the old pod {roll.old} is terminating, and not gone")
        return 2
    new = " ".join(roll.new) or "none"
    _say(f"the old pod {roll.old} is gone; the new pod: {new}")
    if not roll.ready or reads.back is None:
        lack = "the site did not come back" if roll.ready else "no new pod got ready"
        _say(f"the roll did not end: {lack}")
        return 12
    return 10 if reads.down > GAP_LIMIT else 0


def _report(roll: Roll, probes: Probes) -> int:
    """Prints what the reads and the roll came to; the check's exit status."""
    (OUT / "new").write_text("".join(f"{name}\n" for name in roll.new))
    _say("the reads, by URL and status:")
    print("\n".join(probes.tally()))
    reads = probes.against(roll.opened, roll.gone)
    if reads.outside:
        _say(
            f"{len(reads.outside)} reads failed outside a roll's gap,"
            f" the first at {_clock(reads.outside[0].at)},"
            f" the last at {_clock(reads.outside[-1].at)}"
            f" ({OUT}/probes and {OUT}/pods have each)"
        )
    return _report_roll(roll, reads) | (1 if reads.outside else 0)


def _check(push: list[str], timeout: int) -> int:
    """The check of the push, as the text above has it."""
    OUT.mkdir(parents=True, exist_ok=True)
    for stale in OUT.iterdir():
        stale.unlink()

    began = _now()
    pods = _first_listing()
    old = _old_pod(pods)
    if old is None:
        listed = "".join(f"\n{pod.line}" for pod in pods)
        _say(f"no check, and the push was not run: no pod to watch{listed}")
        return NO_CHECK
    (OUT / "old").write_text(f"{old.name}\n")
    _say(f"the old pod is {old.name}")

    roll = Roll(old.name, old.template, {pod.name for pod in pods}, standing=began)
    probes = Probes()
    probes.start()
    tracker = None
    try:
        if not probes.measuring():
            _say("no check, and the push was not run: the site's first reads hang")
            return NO_CHECK
        _say(f"measuring since {_clock(_now())}; pushing: {' '.join(push)}")
        before = _origin_main()
        if not _pushed(push):
            _say("the push failed; nothing was measured")
            return NO_PUSH
        pushed = _origin_main()
        if pushed != before:
            tracker = _track(pushed)
        _watch(roll, probes, tracker, timeout)
    finally:
        if tracker is not None:
            tracker.kill()
        probes.end()
    return _report(roll, probes)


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
    try:
        return _check(push, args.timeout)
    except Exception:
        # Python's own exit for it, 1, says that the roll went well.
        traceback.print_exc()
        return BROKE


if __name__ == "__main__":
    sys.exit(main())
