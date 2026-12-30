"""A task's events, each sent to who started it; its progress update, with
what the task has answered so far, so that a page shows a task's answer as it
comes; and a task cancelled, which
never runs where no worker has taken it yet, and ends a shutdown's wait for
it."""

import json
import logging
import threading
import time
from collections.abc import Iterator
from queue import Empty
from typing import Any

import pytest
from pydantic import BaseModel

from app.schemas.task_schema import TaskStatus
from app.services.base_task import BaseTask, ProgressHandle, SubProgressHandle
from app.services.container import ServiceContainer
from app.services.sse_connection_manager import SSEConnection
from app.services.task_service import TaskCaller, TaskProgressHandle, TaskService
from app.utils.lifecycle_coordinator import LifecycleCoordinator
from tests.support.dashboard import WATCHED
from tests.support.tasks import Held, Ran, after, holding

SUBJECT = "ada"


@pytest.fixture
def ada(container: ServiceContainer) -> Iterator[SSEConnection]:
    manager = container.sse_connection_manager()
    connection = manager.on_connect("ada-tasks", SUBJECT)
    yield connection
    manager.on_disconnect(connection)


class Reports(BaseTask):
    """A task that says once how far it is, and fails with `fails`."""

    def execute(self, progress_handle: ProgressHandle, **kwargs: Any) -> BaseModel:
        progress_handle.send_progress("Halfway", 0.5)
        if kwargs["fails"]:
            raise RuntimeError("it can't be done")
        return Ran()


def _progress(connection: SSEConnection) -> list[dict[str, Any]]:
    queued = []
    while True:
        try:
            frame = connection.next_frame(timeout=0)
        except Empty:
            return queued
        assert frame is not None
        envelope = json.loads(frame.removeprefix("data: "))
        assert envelope["type"] == "task_event"
        assert envelope["payload"]["event_type"] == "progress_update"
        queued.append(envelope["payload"]["data"])


def _task_events(connection: SSEConnection) -> list[dict[str, Any]]:
    queued = []
    while True:
        try:
            frame = connection.next_frame(timeout=0)
        except Empty:
            return queued
        assert frame is not None
        queued.append(json.loads(frame.removeprefix("data: "))["payload"])


class TestTaskService:
    def test_a_task_cancelled_before_a_worker_takes_it_never_runs(
        self, container: ServiceContainer, ada: SSEConnection
    ) -> None:
        tasks = container.task_service()

        with holding(tasks) as held:
            pending = Held()
            pending.free.set()
            started = tasks.start_task(pending, caller_subject=SUBJECT)
            assert tasks.cancel_task(started.task_id)
            after(tasks, held)

        assert not pending.ran.is_set()
        found = tasks.get_task_status(started.task_id)
        assert found is not None
        assert (found.status, found.result) == (TaskStatus.CANCELLED, None)
        assert [
            event for event in _task_events(ada) if event["task_id"] == started.task_id
        ] == []

    def test_each_event_is_sent_to_who_started_the_task_with_the_id_they_gave(
        self, request: pytest.FixtureRequest
    ) -> None:
        lifecycle = LifecycleCoordinator(graceful_shutdown_timeout=600)
        request.addfinalizer(lifecycle.shutdown)
        sent: list[tuple[TaskCaller, str, str]] = []
        tasks = TaskService(
            lifecycle,
            lambda caller, event: sent.append(
                (caller, event["task_id"], event["event_type"])
            ),
            max_workers=1,
        )

        callers = [
            TaskCaller(SUBJECT, "adas-page"),
            TaskCaller(SUBJECT),
            TaskCaller(None),
        ]
        started = []
        for caller in callers:
            task = Reports()
            started.append(
                tasks.start_task(
                    task,
                    caller_subject=caller.subject,
                    request_id=caller.request_id,
                    fails=caller.subject is None,
                )
            )
        tasks._executor.shutdown(wait=True)

        assert sent == [
            (caller, each.task_id, event)
            for caller, each in zip(callers, started, strict=True)
            for event in (
                "task_started",
                "progress_update",
                "task_failed" if caller.subject is None else "task_completed",
            )
        ]

    def test_a_shutdown_ends_once_the_task_it_waits_for_ends_cancelled(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.INFO, logger="app.services.task_service")
        # A process of its own: the shutdown ends the services it holds.
        lifecycle = LifecycleCoordinator(graceful_shutdown_timeout=600)
        tasks = TaskService(lifecycle, lambda caller, event: None)
        held = Held()
        started = tasks.start_task(held)
        assert held.ran.wait(WATCHED)

        shutdown = threading.Thread(target=lifecycle.shutdown, daemon=True)
        shutdown.start()
        until = time.monotonic() + WATCHED
        while "Waiting for 1 active tasks" not in caplog.text:
            assert time.monotonic() < until
            time.sleep(0.01)
        assert tasks.cancel_task(started.task_id)
        held.free.set()
        shutdown.join(WATCHED)

        assert not shutdown.is_alive()


def _handle(container: ServiceContainer) -> TaskProgressHandle:
    return TaskProgressHandle(
        "task-1", container.page_events().send_task_event, TaskCaller(SUBJECT)
    )


class TestTaskProgressHandle:
    def test_an_update_carries_what_the_task_has_answered_so_far(
        self, container: ServiceContainer, ada: SSEConnection
    ) -> None:
        handle = _handle(container)

        handle.send_progress("Counted the calls", 0.5, {"counts": {"project": 2}})

        assert _progress(ada) == [
            {
                "text": "Counted the calls",
                "value": 0.5,
                "data": {"counts": {"project": 2}},
            }
        ]

    def test_an_update_of_its_text_and_value_alone_carries_none(
        self, container: ServiceContainer, ada: SSEConnection
    ) -> None:
        handle = _handle(container)

        handle.send_progress_text("Starting")
        handle.send_progress("Halfway", 0.5)

        assert _progress(ada) == [
            {"text": "Starting", "value": 0.0, "data": None},
            {"text": "Halfway", "value": 0.5, "data": None},
        ]

    def test_a_sub_task_passes_its_data_on_at_its_parents_scale(
        self, container: ServiceContainer, ada: SSEConnection
    ) -> None:
        parent = _handle(container)

        SubProgressHandle(parent, 0.5, 1.0).send_progress("Second half", 0.5, {"n": 1})

        assert _progress(ada) == [
            {"text": "Second half", "value": 0.75, "data": {"n": 1}}
        ]
