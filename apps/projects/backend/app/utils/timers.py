"""A timer that runs something once, and that a test can put its own in place of."""

import threading
from collections.abc import Callable
from typing import Protocol


class Timer(Protocol):
    """A timer started, which `cancel()` keeps from running."""

    def cancel(self) -> None: ...


type StartTimer = Callable[[float, Callable[[], None]], Timer]
"""Runs the callback once, after that many seconds, on a thread of its own."""


def start_timer(seconds: float, run: Callable[[], None]) -> Timer:
    timer = threading.Timer(seconds, run)
    timer.daemon = True
    timer.start()
    return timer
