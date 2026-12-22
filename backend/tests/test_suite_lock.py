"""The test suite lock (tests/support/suite_lock.py): a run on xdist's workers
takes the lock a Playwright run takes, held until the run ends, and none
outside KubeCoder."""

import os
import re
import subprocess
import sys
import threading
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import cast

import pytest

from tests import conftest
from tests.support import suite_lock
from tests.support.locks import in_thread
from tests.support.suite_lock import (
    HolderNote,
    SuiteLockTimeout,
    acquire_suite_lock,
    describe_holder,
    format_wait,
    hold_suite_lock,
    read_holder_note,
    suite_lock_file,
    waiting_line,
)

_BACKEND_DIR = Path(__file__).resolve().parent.parent

# Invented holders.
FIRST: HolderNote = {
    "environment": "pytest-first",
    "host": "first-host",
    "pid": "101",
    "started": "2026-01-01T10:00:00.000Z",
}
SECOND: HolderNote = {
    "environment": "pytest-second",
    "host": "second-host",
    "pid": "202",
    "started": "2026-01-01T10:20:00.000Z",
}
THIRD: HolderNote = {
    "environment": "pytest-third",
    "host": "third-host",
    "pid": "303",
    "started": "2026-01-01T10:10:00.000Z",
}


def _is_locked(file: Path) -> bool:
    """Whether `flock`, as a Playwright run takes the lock, finds it held."""
    return subprocess.run(["flock", "--nonblock", str(file), "true"]).returncode != 0


@pytest.fixture
def lock_file(tmp_path: Path) -> Path:
    file = tmp_path / ".locks" / "test-suite.lock"
    file.parent.mkdir()
    return file


class TestSuiteLock:
    def test_keeps_a_second_run_waiting_tells_it_whose_run_holds_it_and_lets_it_give_up(
        self, lock_file: Path
    ) -> None:
        first = acquire_suite_lock(lock_file, wait_seconds=1, holder=FIRST)
        try:
            heard: list[HolderNote] = []
            with pytest.raises(SuiteLockTimeout) as gave_up:
                acquire_suite_lock(
                    lock_file,
                    wait_seconds=2,
                    holder=SECOND,
                    on_wait=lambda holder, waited: heard.append(holder),
                )

            assert gave_up.value.holder == FIRST
            assert heard == [FIRST]
            assert (
                describe_holder(FIRST, datetime(2026, 1, 1, 10, 12, tzinfo=UTC))
                == "the run in pytest-first (pid 101 on first-host, running for 12 min)"
            )
        finally:
            first.release()

    def test_goes_to_the_next_run_once_the_holder_lets_it_go(
        self, lock_file: Path
    ) -> None:
        first = acquire_suite_lock(lock_file, wait_seconds=1, holder=FIRST)
        first.release()

        second = acquire_suite_lock(lock_file, wait_seconds=5, holder=SECOND)
        try:
            assert read_holder_note(lock_file) == SECOND
        finally:
            second.release()

    def test_keeps_a_run_with_no_bound_waiting_until_the_holder_lets_it_go(
        self, lock_file: Path
    ) -> None:
        first = acquire_suite_lock(lock_file, wait_seconds=1, holder=FIRST)
        heard: list[HolderNote] = []
        noticed = threading.Event()

        def on_wait(holder: HolderNote, waited: float) -> None:
            heard.append(holder)
            noticed.set()

        waiting = in_thread(
            lambda: acquire_suite_lock(
                lock_file, wait_seconds=None, holder=SECOND, on_wait=on_wait
            )
        )
        try:
            assert noticed.wait(5)
            assert heard == [FIRST]
            # Past the notice, and past what a bound of one second would have
            # allowed.
            waiting.thread.join(1.5)
            assert waiting.thread.is_alive()
        finally:
            first.release()

        second = waiting.result()
        try:
            assert read_holder_note(lock_file) == SECOND
        finally:
            second.release()

    def test_says_again_and_again_that_it_waits_and_for_whom(
        self, lock_file: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(suite_lock, "WAIT_REPEAT_SECONDS", 0.05)
        first = acquire_suite_lock(lock_file, wait_seconds=1, holder=FIRST)
        heard: list[tuple[HolderNote, float]] = []
        repeated = threading.Event()
        next_holder = threading.Event()

        def on_wait(holder: HolderNote, waited: float) -> None:
            heard.append((holder, waited))
            if len(heard) >= 3:
                repeated.set()
            if holder == THIRD:
                next_holder.set()

        waiting = in_thread(
            lambda: acquire_suite_lock(
                lock_file, wait_seconds=None, holder=SECOND, on_wait=on_wait
            )
        )
        try:
            assert repeated.wait(5)
            # Another run's note, as one that took the lock meanwhile writes it.
            lock_file.write_text("".join(f"{k}: {v}\n" for k, v in THIRD.items()))
            assert next_holder.wait(5)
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
            with pytest.raises(SuiteLockTimeout):
                acquire_suite_lock(lock_file, wait_seconds=0, holder=SECOND)
        finally:
            playwright.stdin.close()
            playwright.wait()

        lock = acquire_suite_lock(lock_file, wait_seconds=0, holder=SECOND)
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
            f"lock = acquire_suite_lock(Path({str(lock_file)!r}), wait_seconds=5,"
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
        monkeypatch.delenv("PYTEST_SUITE_LOCK_WAIT", raising=False)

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
                f"the run in pytest-this (pid {os.getpid()} on "
            )
            assert describe_holder(note).endswith(", running for 0 min)")
        finally:
            lock.release()
        assert capsys.readouterr().out == (
            f"🔒 Holding the test suite lock after waiting 0 s ({lock_file})\n"
        )

    def test_says_how_long_it_waited_for_the_holder(
        self, lock_file: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        first = acquire_suite_lock(lock_file, wait_seconds=0, holder=FIRST)
        # Past the notice, so that the run says it waits before it holds.
        release = threading.Timer(1.5, first.release)
        release.start()
        try:
            lock = hold_suite_lock()
        finally:
            release.join()
        assert lock is not None
        lock.release()

        waiting, holding = capsys.readouterr().out.splitlines()
        assert waiting.startswith(
            "⏳ Waiting for the test suite lock, held by the run in pytest-first "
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
            "(pid 101 on a-host). This run has waited 3 min 1 s. A targeted run on "
            "one worker takes no lock: the backend without -n, Playwright at "
            "--workers 1."
        )
        assert waiting_line({}, 1.0, "2 min").startswith(
            "⏳ Waiting up to 2 min for the test suite lock, held by a run that left "
            "no note. This run has waited 1 s. "
        )

    def test_gives_up_after_its_bound_having_run_nothing(
        self,
        lock_file: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        monkeypatch.setenv("PYTEST_SUITE_LOCK_WAIT", "2")
        first = acquire_suite_lock(lock_file, wait_seconds=0, holder=FIRST)
        try:
            with pytest.raises(pytest.exit.Exception) as gave_up:
                hold_suite_lock()
        finally:
            first.release()

        held_by = "held by the run in pytest-first (pid 101 on first-host, running for"
        assert gave_up.value.returncode == 75
        assert gave_up.value.msg.startswith(
            f"⛔ Gave up after 2 s waiting for the test suite lock, {held_by}"
        )
        assert gave_up.value.msg.endswith(f"({lock_file}). Exit code 75.")
        assert capsys.readouterr().out.startswith(
            f"⏳ Waiting up to 2 s for the test suite lock, {held_by}"
        )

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
