"""A task that is cancelled: it never runs where no worker has taken it yet, and
it ends a shutdown's wait for it."""

import logging
import threading
import time
from collections.abc import Iterator
from typing import Any

import pytest
from pydantic import BaseModel

from app.schemas.task_schema import TaskStatus
from app.services.base_task import BaseTask, ProgressHandle
from app.services.sse_connection_manager import SSEConnectionManager
from app.services.task_service import TaskService
from app.utils.lifecycle_coordinator import LifecycleCoordinator

# How long, in seconds, a test waits for a thread.
WAIT = 10.0


class Ran(BaseModel):
    """A `Held` task's answer."""


class Held(BaseTask):
    """A task that marks that it ran, then runs until `free` is set."""

    def __init__(self) -> None:
        super().__init__()
        self.ran = threading.Event()
        self.free = threading.Event()

    def execute(self, progress_handle: ProgressHandle, **kwargs: Any) -> BaseModel:
        self.ran.set()
        assert self.free.wait(WAIT)
        return Ran()


@pytest.fixture
def lifecycle() -> LifecycleCoordinator:
    """A process's of its own: a shutdown ends the services it holds."""
    return LifecycleCoordinator(graceful_shutdown_timeout=600)


@pytest.fixture
def tasks(lifecycle: LifecycleCoordinator) -> Iterator[TaskService]:
    """A task service with one worker."""
    service = TaskService(lifecycle, SSEConnectionManager(lifecycle), max_workers=1)
    yield service
    lifecycle.shutdown()


class TestTaskService:
    def test_a_task_cancelled_before_a_worker_takes_it_never_runs(
        self, tasks: TaskService
    ) -> None:
        first, cancelled, last = Held(), Held(), Held()
        cancelled.free.set()
        last.free.set()
        tasks.start_task(first)
        assert first.ran.wait(WAIT)

        task_id = tasks.start_task(cancelled).task_id
        assert tasks.cancel_task(task_id)
        # The one worker takes them in the order they were started.
        tasks.start_task(last)
        first.free.set()
        assert last.ran.wait(WAIT)

        assert not cancelled.ran.is_set()
        found = tasks.get_task_status(task_id)
        assert found is not None
        assert (found.status, found.result) == (TaskStatus.CANCELLED, None)

    def test_a_shutdown_ends_once_the_task_it_waits_for_ends_cancelled(
        self,
        lifecycle: LifecycleCoordinator,
        tasks: TaskService,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        caplog.set_level(logging.INFO, logger="app.services.task_service")
        held = Held()
        started = tasks.start_task(held)
        assert held.ran.wait(WAIT)

        shutdown = threading.Thread(target=lifecycle.shutdown, daemon=True)
        shutdown.start()
        until = time.monotonic() + WAIT
        while "Waiting for 1 active tasks" not in caplog.text:
            assert time.monotonic() < until
            time.sleep(0.01)
        assert tasks.cancel_task(started.task_id)
        held.free.set()
        shutdown.join(WAIT)

        assert not shutdown.is_alive()
