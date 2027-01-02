"""What the app tells its page goes to Core, a real one of the test's own, whose page gets it on
the event's channel."""

import json
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from queue import Empty
from typing import Any
from unittest.mock import patch

import pytest
from flask import Flask
from sqlalchemy import delete, select

from app import models
from app.database import scoped_session
from app.engine.bus import ProjectChanged, WorkMoved
from app.models import Project, StandaloneChatRun, User
from app.models.reference import StandaloneChatKind, UserKind
from app.schemas.task_schema import TaskStatus
from app.services.container import ServiceContainer
from app.services.sse_connection_manager import SSEConnection
from app.services.standalone_chat_use import chat_changed
from app.services.task_service import TaskService
from tests.support.core import OwnCore
from tests.support.core_pages import Event, SendingApp, page_of_core
from tests.support.dashboard import chat_run, commit_record
from tests.support.environments import ENV
from tests.support.fake_controller import ServedFakeController, client_of
from tests.support.fake_sidecar import STORE_ENVIRONMENT_ID
from tests.support.heard import hearing
from tests.support.people import put_person
from tests.support.supervisor import wait_until

MARK = "projects/mark"
"""The channel by which a test knows how far a page has heard."""


@pytest.fixture
def sending(ample_checks: None, app_of_own_core: Flask) -> Iterator[SendingApp]:
    """The app with its web socket open once its Core is there, with ada, whose project,
    work item and chat it has, and ben."""
    commit_record(app_of_own_core)
    container: ServiceContainer = app_of_own_core.container
    with scoped_session(container) as db:
        put_person(container, "ben", "Ben Example")
        work = _work(db.scalars(select(models.Session)).all())
        container.record_service().place_work(
            db.get_one(Project, work.project_id), work, "Camp"
        )
        chat_run(db, StandaloneChatKind.PILOT, STORE_ENVIRONMENT_ID)
    sending = SendingApp(app_of_own_core)
    # On the bus from here on.
    container.project_event_service()
    sending.runs.fire_startup()
    yield sending
    sending.runs.shutdown()


def _work(sessions: Any) -> models.Session:
    (work,) = (each for each in sessions if each.kind_code == "work")
    return work


def _count(sending: SendingApp, request_id: str | None) -> str:
    """Have the dashboard count for ada. It gives the task."""
    container = sending.container
    with scoped_session(container):
        view = container.address_service().view("t=all")
    started = container.task_service().start_task(
        container.attribute_counts_task(),
        caller_subject="subject-ada",
        request_id=request_id,
        view=view,
        now=datetime.now(UTC),
    )
    return started.task_id


def _types(stream: SSEConnection) -> list[str]:
    """What is queued on the stream, in order."""
    types = []
    while True:
        try:
            frame = stream.next_frame(timeout=0)
        except Empty:
            return types
        assert frame is not None
        types.append(json.loads(frame.removeprefix("data: "))["type"])


def _status(tasks: TaskService, task_id: str) -> TaskStatus:
    info = tasks.get_task_status(task_id)
    assert info is not None
    return info.status


def _mark(sending: SendingApp, number: int) -> Event:
    """An event of the test's, which the page gets behind all that was sent before it."""
    sending.channels.send(MARK, "mark", {"number": number})
    return {"type": "mark", "payload": {"number": number}, "channel": MARK}


class TestEachEvent:
    def test_is_once_on_its_channel(
        self,
        sending: SendingApp,
        own_core: OwnCore,
        fake_controller: ServedFakeController,
    ) -> None:
        """Each by what sends it, however many people there are, and as the app sent it. Another
        program's stream here has the projects' two alone."""
        container = sending.container
        connections = container.sse_connection_manager()
        stream = connections.on_connect("program", "subject-ada")
        client_of(container, fake_controller)
        fake_controller.add_environment(ENV, status="running")
        with scoped_session(container) as db:
            ada = db.scalars(select(User).where(User.handle == "ada")).one()
            work = _work(db.scalars(select(models.Session)).all())
            run = db.scalars(select(StandaloneChatRun)).one()
        chat_id = run.standalone_chat_id
        project_id = work.project_id
        assert project_id is not None

        def committed(act: Callable[[], object]) -> Callable[[], None]:
            def do() -> None:
                with scoped_session(container):
                    act()

            return do

        bus = container.engine_bus()
        sent_by: list[tuple[str, str, Callable[[], object]]] = [
            (
                "projects/projects",
                "project_changed",
                committed(lambda: bus.emit(ProjectChanged(project_id))),
            ),
            (
                f"projects/project-{project_id}/feed",
                "work_moved",
                committed(lambda: bus.emit(WorkMoved(project_id, work.id))),
            ),
            (
                "projects/chats",
                "standalone_chat_changed",
                committed(
                    lambda: chat_changed(
                        container, chat_id, "turn_began", run_id=run.id
                    )
                ),
            ),
            (
                "projects/chats/ada",
                "standalone_chat_changed",
                committed(
                    lambda: container.standalone_chat_read_service().read(chat_id, ada)
                ),
            ),
            ("projects/usage", "usage_changed", container.week_usage_service().tell),
            (
                "projects/conditions",
                "conditions_changed",
                container.condition_service().tell,
            ),
            (
                "projects/environments",
                "fleet_changed",
                lambda: container.fleet_view().listed([]),
            ),
            (
                "projects/environments",
                "environment_start_ended",
                lambda: container.environment_person_start().ask(ENV),
            ),
            (
                "projects/collection",
                "collection_changed",
                committed(lambda: container.walk_service().end()),
            ),
        ]
        core = own_core.start(own_core.database())
        sending.wait_until_open()
        channels = {channel for channel, _, _ in sent_by}

        with (
            hearing(container, *channels) as heard,
            page_of_core(core, *channels, "projects/chats/ben", MARK) as page,
        ):
            for number, (channel, name, send) in enumerate(sent_by):
                send()

                sent = heard.next()
                assert sent["type"] == name
                assert page.event() == {**sent, "channel": channel}
                mark = _mark(sending, number)
                assert page.event() == mark
        assert _types(stream) == ["project_changed", "work_moved"]
        connections.on_disconnect(stream)

    def test_of_a_count_is_on_the_channel_of_the_id_that_the_page_asked_with(
        self, sending: SendingApp, own_core: OwnCore
    ) -> None:
        core = own_core.start(own_core.database())
        sending.wait_until_open()

        with page_of_core(core, "projects/page-adas-tab/tasks", MARK) as page:
            started = _count(sending, "adas-tab")
            events = [page.event()]
            while events[-1]["payload"]["event_type"] != "task_completed":
                events.append(page.event())
            mark = _mark(sending, 1)
            assert page.event() == mark

        assert events[0]["payload"]["event_type"] == "task_started"
        assert {event["payload"]["event_type"] for event in events[1:-1]} == {
            "progress_update"
        }
        assert {event["payload"]["task_id"] for event in events} == {started}

    def test_of_a_task_that_was_asked_for_without_an_id_is_on_none(
        self, sending: SendingApp
    ) -> None:
        tasks = sending.container.task_service()
        with patch.object(sending.channels, "send") as sent:
            started = _count(sending, None)
            wait_until(
                lambda: _status(tasks, started) is TaskStatus.COMPLETED, "the count"
            )

        sent.assert_not_called()

    def test_of_a_change_that_is_rolled_back_is_none(
        self, sending: SendingApp, own_core: OwnCore
    ) -> None:
        container = sending.container
        with scoped_session(container) as db:
            project_id = db.scalars(select(Project.id)).one()
        core = own_core.start(own_core.database())
        sending.wait_until_open()

        with page_of_core(core, "projects/projects", "projects/chats", MARK) as page:
            with pytest.raises(RuntimeError), scoped_session(container):
                container.engine_bus().emit(ProjectChanged(project_id))
                chat_changed(container, project_id, "titled", run_id=None)
                raise RuntimeError

            mark = _mark(sending, 1)
            assert page.event() == mark

    def test_goes_to_core_where_the_app_has_nobody_to_tell(
        self, sending: SendingApp, own_core: OwnCore
    ) -> None:
        container = sending.container
        with scoped_session(container) as db:
            assert db.execute(delete(User).where(User.handle == "ben"))
            # Ada's rows stay, and she is no person to tell.
            ada = db.scalars(select(User).where(User.handle == "ada")).one()
            ada.kind_code, ada.avatar_slot = UserKind.SERVICE, None
        core = own_core.start(own_core.database())
        sending.wait_until_open()

        with page_of_core(core, "projects/usage") as page:
            container.week_usage_service().tell()

            event = page.event()
        usage = container.week_usage_service().usage().model_dump(mode="json")
        assert (event["type"], event["payload"]) == ("usage_changed", usage)
