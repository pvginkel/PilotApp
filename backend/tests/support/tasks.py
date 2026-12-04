"""Tasks that hold the task service's workers, so that a task started
meanwhile waits, pending, for one."""

import threading
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from pydantic import BaseModel

from app.services.base_task import BaseTask, ProgressHandle
from app.services.task_service import TaskService
from tests.support.dashboard import WATCHED


class Ran(BaseModel):
    """A `Held` task's answer."""

    ran: bool = True


class Held(BaseTask):
    """A task that marks that it ran, then runs until `free` is set."""

    def __init__(self) -> None:
        super().__init__()
        self.ran = threading.Event()
        self.free = threading.Event()

    def execute(self, progress_handle: ProgressHandle, **kwargs: Any) -> BaseModel:
        self.ran.set()
        assert self.free.wait(WATCHED)
        return Ran()


@contextmanager
def holding(tasks: TaskService) -> Iterator[list[Held]]:
    """Every one of `tasks`' workers held by a `Held` task while the block
    runs, each freed at its end."""
    held = [Held() for _ in range(tasks.max_workers)]
    try:
        for task in held:
            tasks.start_task(task)
        for task in held:
            assert task.ran.wait(WATCHED)
        yield held
    finally:
        for task in held:
            task.free.set()


def after(tasks: TaskService, held: list[Held]) -> None:
    """Returns once every task waiting on `tasks`, whose workers `held`
    hold, has been taken and ended: `held[0]` freed, its worker takes them
    one at a time in the order they were started, then a task of this
    call's own."""
    last = Held()
    last.free.set()
    tasks.start_task(last)
    held[0].free.set()
    assert last.ran.wait(WATCHED)
