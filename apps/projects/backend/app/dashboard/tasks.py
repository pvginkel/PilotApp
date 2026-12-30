"""The two counts as tasks (F154.6), on the app's task form: started by a
route that answers at once, their events going over the stream the page
holds to the caller alone, each answering when it is done, every statement
under the engine's timeout.

- **By's counts**: each statement's counts of the attributes as a
  progress update as it ends, its `data` that statement's counts alone,
  which the reader merges, then all of them as its result.
- **The quick filters' counts and amounts**: all of them as its result.

Each runs on a session of its own thread, `BaseSessionTask`'s, and stops
once cancelled, through `/api/projects/ui/tasks` or by the end of the stream it was
asked on (`CountsStarter`), its running statement with it (F154.11).
"""

import threading
from datetime import datetime
from typing import Any

from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.dashboard.address import View
from app.dashboard.counts import Count
from app.exceptions import ReadStoppedException, StreamNotConnectedException
from app.schemas.dashboard import (
    AttributeCountSchema,
    AttributeCountsSchema,
    QuickFilterCountSchema,
    QuickFilterCountsSchema,
)
from app.schemas.task_schema import TaskStartResponse, TaskStatus
from app.services.base_task import BaseSessionTask, BaseTask, ProgressHandle
from app.services.sse_connection_manager import SSEConnectionManager
from app.services.task_service import TaskService


def _counts(counts: tuple[Count, ...]) -> AttributeCountsSchema:
    return AttributeCountsSchema(
        counts=[
            AttributeCountSchema(dimension=count.dimension, count=count.count)
            for count in counts
        ]
    )


class AttributeCountsTask(BaseSessionTask):
    """By's counts of a view, `view` and `now` its keywords."""

    def execute_session(
        self, session: Session, progress_handle: ProgressHandle, **kwargs: Any
    ) -> BaseModel:
        view: View = kwargs["view"]
        now: datetime = kwargs["now"]

        def counted(part: tuple[Count, ...], done: int, statements: int) -> None:
            progress_handle.send_progress(
                f"Counted the attributes in {done} of {statements} statements",
                done / statements,
                _counts(part).model_dump(mode="json"),
            )

        try:
            counts = self.container.counts_service().attributes(
                view, now, counted, lambda: self.is_cancelled
            )
        except ReadStoppedException:
            # Cancelled: the task service drops a cancelled task's result.
            return _counts(())
        return _counts(counts)


class QuickFilterCountsTask(BaseSessionTask):
    """The quick filters' counts and amounts of a view, `view` and `now`
    its keywords."""

    def execute_session(
        self, session: Session, progress_handle: ProgressHandle, **kwargs: Any
    ) -> BaseModel:
        view: View = kwargs["view"]
        now: datetime = kwargs["now"]
        try:
            counts = self.container.counts_service().quick_filters(
                view, now, lambda: self.is_cancelled
            )
        except ReadStoppedException:
            # Cancelled: the task service drops a cancelled task's result.
            return QuickFilterCountsSchema(quick_filters=[])
        return QuickFilterCountsSchema(
            quick_filters=[
                QuickFilterCountSchema(
                    key=count.key, count=count.count, amount=count.amount
                )
                for count in counts
            ]
        )


class CountsStarter:
    """Starts a count task for its caller, and cancels it when the stream it
    was asked on ends: nobody then listens for its answer."""

    def __init__(
        self, task_service: TaskService, sse_connection_manager: SSEConnectionManager
    ) -> None:
        self._tasks = task_service
        self._streams = sse_connection_manager
        self._asked: dict[str, set[str]] = {}
        self._lock = threading.Lock()
        sse_connection_manager.register_on_disconnect(self._ended)

    def start(
        self, task: BaseTask, subject: str | None, stream: str | None, **kwargs: Any
    ) -> TaskStartResponse:
        """`task` started for the caller `subject` with `kwargs`, and
        cancelled when the stream `stream` ends, where one is named. Its
        events have that name with them.

        Raises:
            StreamNotConnectedException: this process holds no stream
                `stream`
        """
        if stream is None:
            return self._tasks.start_task(task, caller_subject=subject, **kwargs)
        # Under the lock the stream's end takes: a stream that ends after
        # the check finds its task asked.
        with self._lock:
            if not self._streams.has_connection(stream):
                raise StreamNotConnectedException(
                    f"start the dashboard's counts on SSE connection {stream}"
                )
            started = self._tasks.start_task(
                task, caller_subject=subject, request_id=stream, **kwargs
            )
            self._asked[stream] = {
                *self._running(self._asked.get(stream, set())),
                started.task_id,
            }
        return started

    def _running(self, asked: set[str]) -> set[str]:
        """Those of the tasks `asked` that have not ended."""
        running = set()
        for task_id in asked:
            info = self._tasks.get_task_status(task_id)
            if info is not None and info.status in (
                TaskStatus.PENDING,
                TaskStatus.RUNNING,
            ):
                running.add(task_id)
        return running

    def _ended(self, stream: str) -> None:
        with self._lock:
            asked = self._asked.pop(stream, set())
        for task_id in asked:
            self._tasks.cancel_task(task_id)
