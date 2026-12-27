"""The test suite lock, the backend's side: a run on xdist's workers, as
``kc project test`` runs the suite, takes the lock a Playwright run takes
(frontend/tests/support/test-suite-lock.ts). Every environment of the project
runs on one 8-core node, and a suite on eight processes beside another
environment's Playwright run at four workers fails that run's tests on their
timeouts. A run that finds the lock held runs nothing and stops at once,
unless it asked to wait.

The lock is a flock on a file in the spec repo, whose checkout every
environment of the project mounts from one directory on that node: one kernel,
so the flock reaches across their pods, and it excludes the `flock` child that
holds a Playwright run's. The run holds it on an open file of its own, which
the kernel closes however the process ends, and the lock goes with it.
"""

import fcntl
import os
import threading
import time
from collections.abc import Callable, Generator, Mapping
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from socket import gethostname
from typing import IO

import pytest

# The spec repo's checkout, at this path in every environment of the project.
# Never relative to this checkout: a run-slice phase runs the suite in a
# worktree under /work/scratch.
SPEC_REPO = Path("/work/PilotAppSpecs")

# test-suite-lock.ts's LOCK_FILE. The spec repo's git ignores /.locks/.
LOCK_FILE = SPEC_REPO / ".locks" / "test-suite.lock"

# Set to `1`, it asks a run to wait for the lock, in both suites. Every gate sets
# it, one that runs a selection of the suite as much as one that runs it whole:
# the `test` verbs of .kubecoder/project.yaml, and the direct runs of
# the root's docs/suites.md. `cexec` hands its caller's variables on, so it
# stands before the `cexec` of a command.
WAIT_VARIABLE = "TEST_SUITE_LOCK_WAIT"

# How long a run has waited when it first says so.
WAIT_NOTICE_SECONDS = 1.0

# How often a run that still waits says so again.
WAIT_REPEAT_SECONDS = 30.0

# The exit code of a run that found the lock held: EX_TEMPFAIL, try again later,
# a Playwright run's too.
LOCK_HELD_EXIT_CODE = 75

# The run that takes no lock, in both suites' words. xdist distributes at `-n 1`
# too, so that run takes the lock.
TARGETED_CHECK = (
    "A targeted check takes no lock on one process "
    "(backend: no -n, not even -n 1; Playwright: --workers=1)."
)

# The `key: value` lines the holder writes into the lock's file.
HolderNote = dict[str, str]


class SuiteLockHeld(Exception):
    def __init__(self, holder: HolderNote) -> None:
        super().__init__("Another run holds the test suite lock")
        self.holder = holder


class HeldLock:
    """The lock, held on ``handle``: closing it lets the lock go, and so does
    dropping the last reference to this object."""

    def __init__(self, handle: IO[str]) -> None:
        self._handle = handle

    def release(self) -> None:
        self._handle.close()


def suite_lock_file(env: Mapping[str, str] = os.environ) -> Path | None:
    """The lock's file, or None where no lock is taken: outside KubeCoder, as
    in CI, or beside no spec repo."""
    if not env.get("KUBECODER_ENVIRONMENT_ID") or not SPEC_REPO.exists():
        return None
    return LOCK_FILE


def read_holder_note(file: Path) -> HolderNote:
    try:
        text = file.read_text()
    except FileNotFoundError:
        # No file yet: no holder has written one.
        return {}
    note: HolderNote = {}
    for line in text.split("\n"):
        key, separator, value = line.partition(": ")
        if key and separator:
            note[key] = value
    return note


def acquire_suite_lock(
    file: Path,
    *,
    wait: bool,
    holder: HolderNote,
    on_wait: Callable[[HolderNote, float], None] | None = None,
) -> HeldLock:
    """Take the lock on ``file`` and write ``holder`` into it, with the moment
    it was taken as its ``started``. Where another run holds it, raise
    SuiteLockHeld at once, or, with ``wait``, wait for it without a bound:
    ``on_wait`` then hears the holder's note and the seconds waited after
    WAIT_NOTICE_SECONDS, and again every WAIT_REPEAT_SECONDS until the wait
    ends."""
    file.parent.mkdir(parents=True, exist_ok=True)
    handle = file.open("a")
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        if not wait:
            handle.close()
            raise SuiteLockHeld(read_holder_note(file)) from None
        asked = time.monotonic()

        def say_waiting() -> None:
            if on_wait is not None:
                on_wait(read_holder_note(file), time.monotonic() - asked)

        with _repeating(say_waiting):
            fcntl.flock(handle, fcntl.LOCK_EX)
    note = holder | {"started": _utc_now()}
    file.write_text("".join(f"{key}: {value}\n" for key, value in note.items()))
    return HeldLock(handle)


@contextmanager
def _repeating(say: Callable[[], None]) -> Generator[None]:
    """Call ``say`` after WAIT_NOTICE_SECONDS and then every
    WAIT_REPEAT_SECONDS until the block ends, on a thread of its own: the wait
    inside the block is one blocking flock, which keeps the run's turn where a
    run that polls could lose it again and again."""
    ended = threading.Event()

    def repeat() -> None:
        pause = WAIT_NOTICE_SECONDS
        while not ended.wait(pause):
            say()
            pause = WAIT_REPEAT_SECONDS

    thread = threading.Thread(target=repeat, name="suite-lock-wait", daemon=True)
    thread.start()
    try:
        yield
    finally:
        ended.set()
        # So that no line comes after what the run says next.
        thread.join()


def hold_suite_lock() -> HeldLock | None:
    """Take the test suite lock for this run, or none where none is taken.
    The run holds it for as long as it references the lock it is handed. Where
    another run holds it, this one ends here with LOCK_HELD_EXIT_CODE, having
    run nothing, unless WAIT_VARIABLE asks it to wait. A run that waits says so
    every WAIT_REPEAT_SECONDS, and each run says on taking the lock how long it
    waited."""
    file = suite_lock_file()
    if file is None:
        return None

    asked = time.monotonic()
    try:
        lock = acquire_suite_lock(
            file,
            wait=os.environ.get(WAIT_VARIABLE) == "1",
            holder={
                "environment": os.environ["KUBECODER_ENVIRONMENT_ID"],
                "host": gethostname(),
                "pid": str(os.getpid()),
            },
            on_wait=lambda holder, waited: print(
                waiting_line(holder, waited), flush=True
            ),
        )
    except SuiteLockHeld as error:
        pytest.exit(held_line(error.holder, file), returncode=LOCK_HELD_EXIT_CODE)
    # The wait, 0 s included, so that a run's time splits into the wait for the
    # lock and the run.
    waited = format_wait(time.monotonic() - asked)
    print(f"🔒 Holding the test suite lock after waiting {waited} ({file})", flush=True)
    return lock


def held_line(holder: HolderNote, file: Path) -> str:
    """What a run says that found the lock held and stops, in
    test-suite-lock.ts's heldLine words: the small run first, which needs no
    lock."""
    return (
        f"⛔ The test suite lock is held by {describe_holder(holder)}. "
        f"{TARGETED_CHECK} "
        "A full gate waits for it: kc project test, or the same command with "
        f"{WAIT_VARIABLE}=1 before its cexec. "
        f"This run ran no test, so none failed ({file}). "
        f"Exit code {LOCK_HELD_EXIT_CODE}."
    )


def waiting_line(holder: HolderNote, waited: float) -> str:
    """What a run says while it waits, in test-suite-lock.ts's waitingLine
    words."""
    return (
        "⏳ Waiting for the test suite lock, "
        f"held by {describe_holder(holder)}. "
        f"This run has waited {format_wait(waited)}. {TARGETED_CHECK}"
    )


def describe_holder(holder: HolderNote, now: datetime | None = None) -> str:
    """The run that holds the lock and for how long it has, in
    test-suite-lock.ts's describeHolder words."""
    if not holder.get("environment"):
        return "a run that left no note"
    held = ""
    try:
        started = datetime.fromisoformat(holder.get("started", ""))
    except ValueError:
        pass
    else:
        elapsed = (now or datetime.now(UTC)) - started
        held = f", for {max(0, round(elapsed.total_seconds() / 60))} min"
    return (
        f"the run in {holder['environment']}{held} "
        f"(pid {holder.get('pid', '?')} on {holder.get('host', '?')})"
    )


def format_wait(seconds: float) -> str:
    """A wait in whole seconds, in test-suite-lock.ts's formatWait words."""
    minutes, rest = divmod(max(0, int(seconds)), 60)
    return f"{minutes} min {rest} s" if minutes else f"{rest} s"


def _utc_now() -> str:
    """The time now as the note has it, JavaScript's toISOString."""
    now = datetime.now(UTC).isoformat(timespec="milliseconds")
    return now.replace("+00:00", "Z")
