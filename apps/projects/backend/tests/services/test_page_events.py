"""What the app tells today's page goes to Core too, a real one of the test's own, whose page
gets it on the event's channel."""

import ast
import json
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest
from flask import Flask
from sqlalchemy import delete, select

import app
from app import models
from app.database import scoped_session
from app.engine.bus import ProjectChanged, WorkMoved
from app.models import Project, StandaloneChatRun, User
from app.models.reference import StandaloneChatKind, UserKind
from app.services.container import ServiceContainer
from app.services.sse_connection_manager import SSEConnection
from app.services.standalone_chat_use import chat_changed
from tests.support.core import OwnCore
from tests.support.core_pages import Event, SendingApp, page_of_core
from tests.support.dashboard import chat_run, commit_record
from tests.support.environments import ENV
from tests.support.fake_controller import ServedFakeController, client_of
from tests.support.fake_sidecar import STORE_ENVIRONMENT_ID
from tests.support.people import put_person
from tests.support.supervisor import WAIT_SECONDS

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


@pytest.fixture
def adas_stream(sending: SendingApp) -> Iterator[SSEConnection]:
    """Today's, of ada's page."""
    manager = sending.container.sse_connection_manager()
    connection = manager.on_connect("adas-tab", "subject-ada")
    yield connection
    manager.on_disconnect(connection)


def _work(sessions: Any) -> models.Session:
    (work,) = (each for each in sessions if each.kind_code == "work")
    return work


def _on_todays(connection: SSEConnection) -> dict[str, Any]:
    frame = connection.next_frame(timeout=WAIT_SECONDS)
    assert frame is not None
    event: dict[str, Any] = json.loads(frame.removeprefix("data: "))
    return event


def _until_it_ends(connection: SSEConnection) -> list[dict[str, Any]]:
    """The events of a task that ran to its end, off today's stream."""
    events = [_on_todays(connection)]
    while events[-1]["payload"]["event_type"] != "task_completed":
        events.append(_on_todays(connection))
    return events


def _count(sending: SendingApp, request_id: str | None) -> str:
    """Have the dashboard count for ada. It gives the task."""
    container = sending.container
    with scoped_session(container):
        view = container.address_service().view("t=all")
    started = container.counts_starter().start(
        container.attribute_counts_task(),
        "subject-ada",
        request_id,
        view=view,
        now=datetime.now(UTC),
    )
    return started.task_id


def _mark(sending: SendingApp, number: int) -> Event:
    """An event of the test's, which the page gets behind all that was sent before it."""
    sending.channels.send(MARK, "mark", {"number": number})
    return {"type": "mark", "payload": {"number": number}, "channel": MARK}


class TestEachEvent:
    def test_is_once_on_its_channel_as_it_is_on_todays_stream(
        self,
        sending: SendingApp,
        own_core: OwnCore,
        adas_stream: SSEConnection,
        fake_controller: ServedFakeController,
    ) -> None:
        """Each by what sends it. Two people hear it on today's stream, but for the read
        mark's, which is ada's alone."""
        container = sending.container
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

        with page_of_core(core, *channels, "projects/chats/ben", MARK) as page:
            for number, (channel, name, send) in enumerate(sent_by):
                send()

                todays = _on_todays(adas_stream)
                assert todays["type"] == name
                assert page.event() == {**todays, "channel": channel}
                mark = _mark(sending, number)
                assert page.event() == mark

    def test_of_a_count_is_on_the_channel_of_the_id_that_the_page_asked_with(
        self, sending: SendingApp, own_core: OwnCore, adas_stream: SSEConnection
    ) -> None:
        core = own_core.start(own_core.database())
        sending.wait_until_open()

        with page_of_core(core, "projects/page-adas-tab/tasks", MARK) as page:
            started = _count(sending, "adas-tab")
            todays = _until_it_ends(adas_stream)

            assert page.events(len(todays)) == [
                {**event, "channel": "projects/page-adas-tab/tasks"} for event in todays
            ]
            mark = _mark(sending, 1)
            assert page.event() == mark
        assert {event["payload"]["task_id"] for event in todays} == {started}
        assert len(todays) > 3

    def test_of_a_count_is_there_too_where_the_app_holds_no_stream_with_the_id(
        self, sending: SendingApp, own_core: OwnCore
    ) -> None:
        """As for a page that has Core's stream alone."""
        core = own_core.start(own_core.database())
        sending.wait_until_open()

        with page_of_core(core, "projects/page-elsewhere/tasks") as page:
            started = _count(sending, "elsewhere")
            events = [page.event()]
            while events[-1]["payload"]["event_type"] != "task_completed":
                events.append(page.event())

        assert events[0]["payload"]["event_type"] == "task_started"
        assert {event["payload"]["event_type"] for event in events[1:-1]} == {
            "progress_update"
        }
        assert {event["payload"]["task_id"] for event in events} == {started}

    def test_of_a_task_that_was_asked_for_without_an_id_is_on_none(
        self, sending: SendingApp, adas_stream: SSEConnection
    ) -> None:
        with patch.object(sending.channels, "send") as sent:
            _count(sending, None)
            assert len(_until_it_ends(adas_stream)) > 3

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


class TestTheOnePlace:
    def test_nobody_else_sends_on_todays_stream(self) -> None:
        """So whoever has a new event names its channel, or says that it has none."""
        folder = Path(app.__file__).parent

        def sends(module: Path) -> bool:
            return any(
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr == "send_event"
                for node in ast.walk(ast.parse(module.read_text()))
            )

        senders = {
            str(module.relative_to(folder))
            for module in folder.rglob("*.py")
            if sends(module)
        }

        assert senders == {
            "services/page_events.py",
            # The task service, by `PageEvents.send_task_event`.
            "services/task_service.py",
            # The frontend's version, which is for today's page alone.
            "services/frontend_version_service.py",
            # What a test says to one connection.
            "api/testing_sse.py",
            # The lines of the log, to a client that is no connection.
            "utils/log_capture.py",
        }
