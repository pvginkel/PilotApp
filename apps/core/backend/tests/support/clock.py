"""A clock a test moves on by hand, for a wait whose length the code measures
itself."""

from collections.abc import Callable, Iterator
from contextlib import ExitStack, contextmanager
from types import ModuleType, SimpleNamespace
from unittest.mock import patch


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
