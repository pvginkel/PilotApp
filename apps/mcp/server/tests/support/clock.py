"""The clock that a wait goes by where a test steps it."""

import asyncio
from collections.abc import Callable


class SteppedClock:
    """A clock that nobody waits on: a sleep takes no time, and moves the clock on by what
    was asked."""

    def __init__(self) -> None:
        self.time = 0.0
        """How many seconds went by."""
        self._due: list[tuple[float, Callable[[], object]]] = []

    def now(self) -> float:
        return self.time

    def at(self, time: float, do: Callable[[], object]) -> None:
        """Has something done in the sleep that comes to a time."""
        self._due.append((time, do))

    def jumps(self, time: float, to: float) -> None:
        """The sleep that comes to a time ends only at a later one."""

        def jump() -> None:
            self.time = to

        self.at(time, jump)

    async def sleep(self, seconds: float) -> None:
        self.time += seconds
        for due in [each for each in self._due if each[0] <= self.time]:
            self._due.remove(due)
            await asyncio.to_thread(due[1])
