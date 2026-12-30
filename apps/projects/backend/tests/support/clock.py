"""A clock a test moves on by hand, for a wait whose length the code measures
itself, and the timers that go by one."""

from collections.abc import Callable, Iterator
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta
from types import ModuleType, SimpleNamespace
from unittest.mock import patch

from tests.support.supervisor import wait_until


@dataclass
class HeldTimer:
    at: datetime
    run: Callable[[], None]
    is_cancelled: bool = False

    def cancel(self) -> None:
        self.is_cancelled = True


class AppClock:
    """The time of day by a clock that stands still until the test moves it, and the timers
    that code on it starts, for whatever takes a clock and a `StartTimer`."""

    def __init__(self, now: datetime) -> None:
        self.now = now
        self._timers: list[HeldTimer] = []

    def __call__(self) -> datetime:
        return self.now

    def start_timer(self, seconds: float, run: Callable[[], None]) -> HeldTimer:
        timer = HeldTimer(self.now + timedelta(seconds=seconds), run)
        self._timers.append(timer)
        return timer

    @property
    def waiting(self) -> list[HeldTimer]:
        """The timers that are still to run."""
        return [timer for timer in self._timers if not timer.is_cancelled]

    def wait_for_a_timer(self) -> None:
        """Until there is one, which another thread starts."""
        wait_until(lambda: bool(self.waiting), "a timer started")

    def move_on(self, seconds: float) -> None:
        """Each timer runs whose time has come by then, on the test's thread."""
        self.now += timedelta(seconds=seconds)
        for timer in self.waiting:
            if timer.at <= self.now:
                self._timers.remove(timer)
                timer.run()


@contextmanager
def clock_by_hand(*modules: ModuleType) -> Iterator[Callable[[float], None]]:
    """`modules` on a clock standing still while the block runs, but for the
    seconds the block moves it on by: a wait they measure on it has passed when
    the test says so, however long the host took to get there. Only the
    modules' own name `time` is replaced."""
    now = 0.0

    def move_on(seconds: float) -> None:
        nonlocal now
        now += seconds

    def read() -> float:
        return now

    clock = SimpleNamespace(perf_counter=read, monotonic=read)
    with ExitStack() as replaced:
        for module in modules:
            replaced.enter_context(patch.object(module, "time", clock))
        yield move_on
