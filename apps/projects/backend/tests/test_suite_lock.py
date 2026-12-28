"""The test suite lock (tests/support/suite_lock.py): a run on xdist's workers
takes the lock a Playwright run takes, held until the run ends, and none
outside KubeCoder. One that finds it held stops at once, unless it asked to
wait."""

import os
import re
import subprocess
import sys
import threading
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import cast

import pytest

from tests import conftest
from tests.support import suite_lock
from tests.support.locks import in_thread
from tests.support.suite_lock import (
    HolderNote,
    SuiteLockHeld,
    acquire_suite_lock,
    describe_holder,
    format_wait,
    held_line,
    hold_suite_lock,
    read_holder_note,
    suite_lock_file,
    waiting_line,
)
from tests.support.supervisor import WAIT_SECONDS

_BACKEND_DIR = Path(__file__).resolve().parent.parent

# Invented holders, without the `started` the lock gives each as it takes it.
FIRST: HolderNote = {
    "environment": "pytest-first",
    "host": "first-host",
    "pid": "101",
}
SECOND: HolderNote = {
    "environment": "pytest-second",
    "host": "second-host",
    "pid": "202",
}
THIRD: HolderNote = {
    "environment": "pytest-third",
    "host": "third-host",
    "pid": "303",
}


def _run(note: HolderNote) -> HolderNote:
    """The run a holder's note names, less when it took the lock."""
    return {key: value for key, value in note.items() if key != "started"}


def _is_locked(file: Path) -> bool:
    """Whether `flock`, as a Playwright run takes the lock, finds it held."""
    return subprocess.run(["flock", "--nonblock", str(file), "true"]).returncode != 0


@pytest.fixture
def lock_file(tmp_path: Path) -> Path:
    file = tmp_path / ".locks" / "test-suite.lock"
    file.parent.mkdir()
    return file


class TestSuiteLock:
    def test_turns_a_second_run_away_at_once_and_tells_it_whose_run_holds_it(
        self, lock_file: Path
    ) -> None:
        first = acquire_suite_lock(lock_file, wait=False, holder=FIRST)
        try:
            heard: list[HolderNote] = []
            asked = time.monotonic()
            with pytest.raises(SuiteLockHeld) as held:
                acquire_suite_lock(
                    lock_file,
                    wait=False,
                    holder=SECOND,
                    on_wait=lambda holder, waited: heard.append(holder),
                )

            assert time.monotonic() - asked < suite_lock.WAIT_NOTICE_SECONDS
            assert _run(held.value.holder) == FIRST
            assert heard == []
            assert _run(read_holder_note(lock_file)) == FIRST
        finally:
            first.release()

    def test_goes_to_the_next_run_once_the_holder_lets_it_go(
        self, lock_file: Path
    ) -> None:
        first = acquire_suite_lock(lock_file, wait=False, holder=FIRST)
        first.release()

        second = acquire_suite_lock(lock_file, wait=False, holder=SECOND)
        try:
            assert _run(read_holder_note(lock_file)) == SECOND
        finally:
            second.release()

    def test_keeps_a_run_that_asked_waiting_until_the_holder_lets_it_go(
        self, lock_file: Path
    ) -> None:
        first = acquire_suite_lock(lock_file, wait=False, holder=FIRST)
        heard: list[HolderNote] = []
        noticed = threading.Event()

        def on_wait(holder: HolderNote, waited: float) -> None:
            heard.append(_run(holder))
            noticed.set()

        waiting = in_thread(
            lambda: acquire_suite_lock(
                lock_file, wait=True, holder=SECOND, on_wait=on_wait
            )
        )
        try:
            assert noticed.wait(WAIT_SECONDS)
            assert heard == [FIRST]
            waiting.thread.join(1.5)
            assert waiting.thread.is_alive()
            released = datetime.now(UTC)
        finally:
            first.release()

        second = waiting.result()
        try:
            note = read_holder_note(lock_file)
            assert _run(note) == SECOND
            # From when it got the lock, not from when it asked for it. The
            # note is in whole milliseconds.
            started = datetime.fromisoformat(note["started"])
            assert started > released - timedelta(milliseconds=1)
        finally:
            second.release()

    def test_says_again_and_again_that_it_waits_and_for_whom(
        self, lock_file: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(suite_lock, "WAIT_REPEAT_SECONDS", 0.05)
        first = acquire_suite_lock(lock_file, wait=False, holder=FIRST)
        heard: list[tuple[HolderNote, float]] = []
        repeated = threading.Event()
        next_holder = threading.Event()

        def on_wait(holder: HolderNote, waited: float) -> None:
            heard.append((_run(holder), waited))
            if len(heard) >= 3:
                repeated.set()
            if holder == THIRD:
                next_holder.set()

        waiting = in_thread(
            lambda: acquire_suite_lock(
                lock_file, wait=True, holder=SECOND, on_wait=on_wait
            )
        )
        try:
            assert repeated.wait(WAIT_SECONDS)
            # Another run's note, as one that took the lock meanwhile writes it.
            lock_file.write_text("".join(f"{k}: {v}\n" for k, v in THIRD.items()))
            assert next_holder.wait(WAIT_SECONDS)
        finally:
            first.release()
        waiting.result().release()

        holders = [holder for holder, _ in heard]
        assert holders[:3] == [FIRST, FIRST, FIRST]
        assert holders[-1] == THIRD
        waits = [waited for _, waited in heard]
        assert waits[0] >= suite_lock.WAIT_NOTICE_SECONDS
        assert waits == sorted(waits)
        # The lock is taken, so nothing says any more that the run waits.
        assert not [t for t in threading.enumerate() if t.name == "suite-lock-wait"]

    def test_waits_for_a_playwright_run_and_keeps_one_waiting(
        self, lock_file: Path
    ) -> None:
        # A Playwright run's holder, as test-suite-lock.ts spawns it.
        playwright = subprocess.Popen(
            ["flock", str(lock_file), "sh", "-c", "echo locked && exec cat"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
        )
        assert playwright.stdin is not None and playwright.stdout is not None
        try:
            assert playwright.stdout.readline() == b"locked\n"
            with pytest.raises(SuiteLockHeld):
                acquire_suite_lock(lock_file, wait=False, holder=SECOND)
        finally:
            playwright.stdin.close()
            playwright.wait()

        lock = acquire_suite_lock(lock_file, wait=False, holder=SECOND)
        try:
            assert _is_locked(lock_file)
        finally:
            lock.release()
        assert not _is_locked(lock_file)

    def test_dies_with_a_holder_that_is_killed(self, lock_file: Path) -> None:
        # A run of its own, holding the lock until it is killed.
        script = (
            "import time\n"
            "from pathlib import Path\n"
            "from tests.support.suite_lock import acquire_suite_lock\n"
            f"lock = acquire_suite_lock(Path({str(lock_file)!r}), wait=False,"
            f" holder={FIRST!r})\n"
            "print('held', flush=True)\n"
            "time.sleep(60)\n"
        )
        holder = subprocess.Popen(
            [sys.executable, "-c", script],
            cwd=_BACKEND_DIR,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        assert holder.stdout is not None and holder.stderr is not None
        try:
            line = holder.stdout.readline()
            assert line == "held\n", holder.stderr.read()
            assert _is_locked(lock_file)
        finally:
            holder.kill()
            holder.wait()

        assert not _is_locked(lock_file)

    def test_is_held_by_this_run_taken_in_its_controller(
        self, request: pytest.FixtureRequest
    ) -> None:
        file = suite_lock_file()
        if file is None or not hasattr(request.config, "workerinput"):
            pytest.skip("no lock outside KubeCoder, nor on one process")

        assert _is_locked(file)
        note = read_holder_note(file)
        assert note["environment"] == os.environ["KUBECODER_ENVIRONMENT_ID"]
        # The workers are the controller's children.
        assert note["pid"] == str(os.getppid())

    def test_is_taken_only_inside_kubecoder(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        assert suite_lock_file({}) is None

        monkeypatch.setattr(suite_lock, "SPEC_REPO", tmp_path / "PilotAppSpecs")
        assert suite_lock_file({"KUBECODER_ENVIRONMENT_ID": "pytest-this"}) is None


class TestHoldSuiteLock:
    @pytest.fixture(autouse=True)
    def inside_kubecoder(
        self, monkeypatch: pytest.MonkeyPatch, lock_file: Path
    ) -> None:
        monkeypatch.setattr(suite_lock, "SPEC_REPO", lock_file.parent.parent)
        monkeypatch.setattr(suite_lock, "LOCK_FILE", lock_file)
        monkeypatch.setenv("KUBECODER_ENVIRONMENT_ID", "pytest-this")
        monkeypatch.delenv(suite_lock.WAIT_VARIABLE, raising=False)

    def test_holds_the_lock_for_this_run_and_names_it(
        self, lock_file: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        lock = hold_suite_lock()
        assert lock is not None
        try:
            assert _is_locked(lock_file)
            note = read_holder_note(lock_file)
            assert note["environment"] == "pytest-this"
            assert note["pid"] == str(os.getpid())
            assert describe_holder(note).startswith(
                f"the run in pytest-this, for 0 min (pid {os.getpid()} on "
            )
        finally:
            lock.release()
        assert capsys.readouterr().out == (
            f"🔒 Holding the test suite lock after waiting 0 s ({lock_file})\n"
        )

    def test_waits_where_asked_to_and_says_how_long_it_waited(
        self,
        lock_file: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        monkeypatch.setenv("TEST_SUITE_LOCK_WAIT", "1")
        first = acquire_suite_lock(lock_file, wait=False, holder=FIRST)

        def let_go(holder: HolderNote, waited: float) -> str:
            """The holder lets the lock go as the run says that it waits,
            which the run says to its end before it holds the lock."""
            first.release()
            return waiting_line(holder, waited)

        monkeypatch.setattr(suite_lock, "waiting_line", let_go)
        # For a run that never says so: it would wait for ever.
        unsaid = threading.Timer(WAIT_SECONDS, first.release)
        unsaid.start()
        try:
            lock = hold_suite_lock()
        finally:
            unsaid.cancel()
        assert lock is not None
        lock.release()

        waiting, holding = capsys.readouterr().out.splitlines()
        assert waiting.startswith(
            "⏳ Waiting for the test suite lock, held by the run in pytest-first, for "
        )
        held = re.fullmatch(
            rf"🔒 Holding the test suite lock after waiting (\d+) s \({re.escape(str(lock_file))}\)",
            holding,
        )
        assert held is not None, holding
        assert int(held.group(1)) >= 1

    def test_words_a_wait_as_a_playwright_run_does(self) -> None:
        # test-suite-lock.ts's formatWait: whole seconds, minutes past 60 s.
        assert format_wait(0.4) == "0 s"
        assert format_wait(59.9) == "59 s"
        assert format_wait(192.4) == "3 min 12 s"
        assert format_wait(3600) == "60 min 0 s"

    def test_says_that_it_waits_in_the_words_a_playwright_run_does(self) -> None:
        # test-suite-lock.ts's waitingLine.
        holder = {"environment": "a-run", "host": "a-host", "pid": "101"}
        assert waiting_line(holder, 181.2) == (
            "⏳ Waiting for the test suite lock, held by the run in a-run "
            "(pid 101 on a-host). This run has waited 3 min 1 s. A targeted check "
            "takes no lock on one process (backend: no -n, not even -n 1; "
            "Playwright: --workers=1)."
        )
        assert waiting_line({}, 1.0).startswith(
            "⏳ Waiting for the test suite lock, held by a run that left no note. "
            "This run has waited 1 s. "
        )

    def test_says_that_the_lock_is_held_in_the_words_a_playwright_run_does(
        self,
    ) -> None:
        # test-suite-lock.ts's heldLine.
        holder = {"environment": "a-run", "host": "a-host", "pid": "101"}
        assert held_line(holder, Path("/a/lock")) == (
            "⛔ The test suite lock is held by the run in a-run (pid 101 on a-host). "
            "A targeted check takes no lock on one process (backend: no -n, not even "
            "-n 1; Playwright: --workers=1). A full gate waits for it: kc project "
            "test, or the same command with TEST_SUITE_LOCK_WAIT=1 before its cexec. "
            "This run ran no test, so none failed (/a/lock). Exit code 75."
        )

    def test_says_for_how_long_the_holder_has_held_the_lock(self) -> None:
        # test-suite-lock.ts's describeHolder.
        note = FIRST | {"started": "2026-01-01T10:00:00.000Z"}
        assert (
            describe_holder(note, datetime(2026, 1, 1, 10, 12, tzinfo=UTC))
            == "the run in pytest-first, for 12 min (pid 101 on first-host)"
        )

    @pytest.mark.parametrize("asked", [None, "", "0"])
    def test_stops_at_once_where_the_lock_is_held_having_run_nothing(
        self,
        lock_file: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        asked: str | None,
    ) -> None:
        if asked is not None:
            monkeypatch.setenv("TEST_SUITE_LOCK_WAIT", asked)
        first = acquire_suite_lock(lock_file, wait=False, holder=FIRST)
        try:
            with pytest.raises(pytest.exit.Exception) as stopped:
                hold_suite_lock()
            note = read_holder_note(lock_file)
        finally:
            first.release()

        assert stopped.value.returncode == 75
        assert stopped.value.msg == held_line(note, lock_file)
        assert capsys.readouterr().out == ""

    def test_takes_none_outside_kubecoder(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.delenv("KUBECODER_ENVIRONMENT_ID")

        assert hold_suite_lock() is None

    def test_is_taken_by_no_run_on_one_process(self, lock_file: Path) -> None:
        # A targeted `uv run pytest tests/...`, as conftest's hook reads its
        # config.
        config = SimpleNamespace(
            stash=pytest.Stash(),
            getoption={"dist": "no", "collectonly": False}.get,
        )
        conftest.pytest_sessionstart(
            cast(pytest.Session, SimpleNamespace(config=config))
        )

        assert len(config.stash) == 0
        assert not _is_locked(lock_file)
