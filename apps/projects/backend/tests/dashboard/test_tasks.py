"""The two counts as tasks (F154.6): By's counts handed on a statement at a
time as the task's progress, then whole as its result; the quick filters'
counts and amounts as its result; each stopped once cancelled, and cancelled,
its running statement with it, when its page cancels it or the stream it was
asked on ends (F154.11). The record is `tests.support.dashboard.record`'s."""

import json
import time
from collections.abc import Iterator
from datetime import UTC, datetime
from queue import Empty
from typing import Any

import pytest
from dependency_injector import providers
from flask import Flask
from sqlalchemy import text
from sqlalchemy.orm import Session as DbSession

from app import models
from app.dashboard.address import View
from app.dashboard.bounds import POLL, Bounds
from app.dashboard.tasks import AttributeCountsTask, QuickFilterCountsTask
from app.database import scoped_session
from app.models import Project, User
from app.schemas.dashboard import AttributeCountsSchema, QuickFilterCountsSchema
from app.schemas.task_schema import TaskStatus
from app.services.container import ServiceContainer
from app.services.sse_connection_manager import SSEConnection
from tests.support.dashboard import (
    Record,
    commit_record,
    ended,
    engine_of,
    locked,
    record,
    waiting,
)
from tests.support.supervisor import WAIT_SECONDS
from tests.support.tasks import after, holding

NOW = datetime(2026, 11, 20, tzinfo=UTC)


class _Recorded:
    """A progress handle that keeps what the task sends, and on its first
    update cancels `cancelled` where one is given."""

    def __init__(self, cancelled: AttributeCountsTask | None = None) -> None:
        self.updates: list[tuple[str, float, dict[str, Any] | None]] = []
        self.cancelled = cancelled

    def send_progress_text(self, text: str) -> None:
        self.send_progress(text, 0.0)

    def send_progress_value(self, value: float) -> None:
        self.send_progress("", value)

    def send_progress(
        self, text: str, value: float, data: dict[str, Any] | None = None
    ) -> None:
        self.updates.append((text, value, data))
        if self.cancelled is not None:
            self.cancelled.cancel()


@pytest.fixture
def worked(
    session: DbSession, person: User, project: Project, project_session: models.Session
) -> Record:
    return record(session, person, project, project_session)


@pytest.mark.usefixtures("worked")
class TestAttributeCountsTask:
    def test_each_statements_counts_come_as_its_progress_and_all_as_its_result(
        self, container: ServiceContainer
    ) -> None:
        view = container.address_service().view("t=all")
        handle = _Recorded()

        result = container.attribute_counts_task().execute(handle, view=view, now=NOW)

        assert isinstance(result, AttributeCountsSchema)
        counts = {count.dimension: count.count for count in result.counts}
        assert (counts["project"], counts["event_kind"]) == (2, 10)
        ran = len(handle.updates)
        assert ran > 2
        assert [(text, value) for text, value, _ in handle.updates] == [
            (f"Counted the attributes in {done} of {ran} statements", done / ran)
            for done in range(1, ran + 1)
        ]
        event = handle.updates[-1][2]
        assert event == {
            "counts": [
                {"dimension": "event_kind", "count": 10},
                {"dimension": "event_error", "count": 2},
            ]
        }
        assert {
            count["dimension"]: count["count"]
            for _, _, data in handle.updates
            for count in (data or {})["counts"]
        } == counts

    def test_cancelled_it_stops_at_its_next_statement(
        self, container: ServiceContainer
    ) -> None:
        view = container.address_service().view("t=all")
        task = container.attribute_counts_task()
        handle = _Recorded(cancelled=task)

        result = task.execute(handle, view=view, now=NOW)

        assert len(handle.updates) == 1
        assert result == AttributeCountsSchema(counts=[])


@pytest.mark.usefixtures("worked")
class TestQuickFilterCountsTask:
    def test_its_result_is_each_quick_filters_count_and_amount(
        self, container: ServiceContainer
    ) -> None:
        view = container.address_service().view("t=all")
        handle = _Recorded()

        result = container.quick_filter_counts_task().execute(
            handle, view=view, now=NOW
        )

        assert isinstance(result, QuickFilterCountsSchema)
        assert [
            (count.key, count.count, count.amount) for count in result.quick_filters
        ] == [
            ("compactions", 1, None),
            ("expensive", 0, 0.0),
            ("misses", 1, 1.0),
            ("outliers", 0, None),
            ("past_ttl", 1, 0.0),
        ]
        assert handle.updates == []

    def test_cancelled_it_reads_nothing(self, container: ServiceContainer) -> None:
        view = container.address_service().view("t=all")
        task = container.quick_filter_counts_task()
        task.cancel()

        result = task.execute(_Recorded(), view=view, now=NOW)

        assert result == QuickFilterCountsSchema(quick_filters=[])

    def test_a_task_is_made_anew_for_each_start(
        self, container: ServiceContainer
    ) -> None:
        assert container.quick_filter_counts_task() is not (
            container.quick_filter_counts_task()
        )
        assert isinstance(container.attribute_counts_task(), AttributeCountsTask)
        assert isinstance(container.quick_filter_counts_task(), QuickFilterCountsTask)


@pytest.fixture
def committed(committed_app: Flask) -> Flask:
    """An app on a database of its own holding `record`'s record, committed,
    so that a task's thread reads it on a session of its own."""
    commit_record(committed_app)
    return committed_app


@pytest.fixture
def streams(committed: Flask) -> Iterator[dict[str, SSEConnection]]:
    """On the committed app, two streams of ada's."""
    manager = committed.container.sse_connection_manager()
    opened = {name: manager.on_connect(name, "ada") for name in ("ada-1", "ada-2")}
    yield opened
    for connection in opened.values():
        manager.on_disconnect(connection)


@pytest.fixture
def bounds(committed: Flask) -> Iterator[Bounds]:
    """The committed app's engine under a bounds of the test's."""
    held = Bounds(timeout_seconds=2 * WAIT_SECONDS, at_once=2, pool=5)
    with committed.container.dashboard_bounds.override(providers.Object(held)):
        yield held


def _view(app: Flask) -> View:
    with scoped_session(app.container):
        return app.container.address_service().view("t=all")


def _completed(connection: SSEConnection, tasks: set[str]) -> list[str]:
    """The tasks `tasks` in the order their completion came over the stream."""
    completed: list[str] = []
    while len(completed) < len(tasks):
        frame = connection.next_frame(timeout=30)
        assert frame is not None
        payload = json.loads(frame.removeprefix("data: "))["payload"]
        if (
            payload.get("event_type") == "task_completed"
            and payload["task_id"] in tasks
        ):
            completed.append(payload["task_id"])
    return completed


class TestTheCountTasks:
    def test_a_count_asked_while_bys_counts_run_gets_the_slot_at_their_next_statement(
        self,
        committed: Flask,
        streams: dict[str, SSEConnection],
        bounds: Bounds,
    ) -> None:
        container = committed.container
        engine = engine_of(committed)
        view = _view(committed)
        starter = container.counts_starter()

        with locked(engine, "calls"):
            by = starter.start(
                container.attribute_counts_task(), "ada", "ada-1", view=view, now=NOW
            )
            waiting(engine)
            quick = starter.start(
                container.quick_filter_counts_task(),
                "ada",
                "ada-1",
                view=view,
                now=NOW,
            )
            time.sleep(5 * POLL)

        assert _completed(streams["ada-1"], {by.task_id, quick.task_id}) == [
            quick.task_id,
            by.task_id,
        ]


class TestCountsStarter:
    def test_a_task_asked_on_a_stream_ends_its_statement_when_the_stream_ends(
        self,
        committed: Flask,
        streams: dict[str, SSEConnection],
        bounds: Bounds,
    ) -> None:
        container = committed.container
        engine = engine_of(committed)
        view = _view(committed)

        with locked(engine, "calls"):
            started = container.counts_starter().start(
                container.quick_filter_counts_task(),
                "ada",
                "ada-1",
                view=view,
                now=NOW,
            )
            running = waiting(engine)
            container.sse_connection_manager().on_disconnect(streams["ada-1"])

            assert ended(engine, running)
            with (
                scoped_session(container) as db,
                bounds.read(db, time.monotonic() + WAIT_SECONDS, count=True) as read,
            ):
                assert read.execute(text("SELECT 1")).scalar_one() == 1

        found = container.task_service().get_task_status(started.task_id)
        assert found is not None
        assert found.status == TaskStatus.CANCELLED

    def test_a_task_whose_stream_ended_before_it_ran_never_answers(
        self,
        committed: Flask,
        streams: dict[str, SSEConnection],
        bounds: Bounds,
    ) -> None:
        container = committed.container
        tasks = container.task_service()
        manager = container.sse_connection_manager()
        view = _view(committed)

        with holding(tasks) as held:
            started = container.counts_starter().start(
                container.attribute_counts_task(), "ada", "ada-1", view=view, now=NOW
            )
            manager.on_disconnect(streams["ada-1"])
            again = manager.on_connect("ada-1", "ada")
            after(tasks, held)

        frames: list[str] = []
        try:
            while True:
                frame = again.next_frame(timeout=0)
                assert frame is not None
                frames.append(frame)
        except Empty:
            pass
        finally:
            manager.on_disconnect(again)
        assert [frame for frame in frames if started.task_id in frame] == []
        found = tasks.get_task_status(started.task_id)
        assert found is not None
        assert found.status == TaskStatus.CANCELLED

    def test_a_task_asked_on_another_stream_runs_on(
        self,
        committed: Flask,
        streams: dict[str, SSEConnection],
        bounds: Bounds,
    ) -> None:
        container = committed.container
        engine = engine_of(committed)
        view = _view(committed)

        with locked(engine, "calls"):
            started = container.counts_starter().start(
                container.quick_filter_counts_task(),
                "ada",
                "ada-2",
                view=view,
                now=NOW,
            )
            running = waiting(engine)
            container.sse_connection_manager().on_disconnect(streams["ada-1"])
            time.sleep(5 * POLL)

            assert waiting(engine) == running

        frame = streams["ada-2"].next_frame(timeout=30)
        while frame is not None and "task_completed" not in frame:
            frame = streams["ada-2"].next_frame(timeout=30)
        assert frame is not None
        assert started.task_id in frame

    def test_a_task_asked_with_the_id_of_no_stream_here_runs_until_it_is_cancelled(
        self,
        committed: Flask,
        streams: dict[str, SSEConnection],
        bounds: Bounds,
    ) -> None:
        container = committed.container
        engine = engine_of(committed)
        tasks = container.task_service()
        view = _view(committed)

        with locked(engine, "calls"):
            started = container.counts_starter().start(
                container.quick_filter_counts_task(),
                "ada",
                "elsewhere-1",
                view=view,
                now=NOW,
            )
            running = waiting(engine)
            for stream in streams.values():
                container.sse_connection_manager().on_disconnect(stream)
            time.sleep(5 * POLL)
            assert waiting(engine) == running

            assert tasks.cancel_task(started.task_id)

            assert ended(engine, running)

        found = tasks.get_task_status(started.task_id)
        assert found is not None
        assert found.status == TaskStatus.CANCELLED
