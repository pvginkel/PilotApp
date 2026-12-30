"""The timer that runs something once."""

import threading

from app.utils.timers import start_timer
from tests.support.supervisor import WAIT_SECONDS


class TestStartTimer:
    def test_it_runs_the_callback_on_a_thread_that_no_exit_waits_for(self) -> None:
        ran = threading.Event()
        threads: list[threading.Thread] = []

        def run() -> None:
            threads.append(threading.current_thread())
            ran.set()

        start_timer(0.01, run)

        assert ran.wait(WAIT_SECONDS)
        assert threads[0] is not threading.current_thread()
        assert threads[0].daemon

    def test_a_cancelled_one_never_does(self) -> None:
        ran: list[str] = []
        first = start_timer(0.05, lambda: ran.append("cancelled"))

        first.cancel()

        later = threading.Event()
        start_timer(0.1, later.set)
        assert later.wait(WAIT_SECONDS)
        assert ran == []
