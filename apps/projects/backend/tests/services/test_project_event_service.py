"""A project's live events (F80.2), on the stream that another program holds: once
a change to what its timeline, head or tab shows commits, every person's
connections there hear of it, as one event naming the project; once a work item's
status moves, as one event carrying it. Every service user's connections hear
both as a person's do. Read off test connections' queues. On Core's channels both
are in `test_page_channels.py`."""

import json
import uuid
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from queue import Empty
from typing import Any

import pytest
from flask import Flask
from sqlalchemy.orm import Session as DbSession

from app import models
from app.database import scoped_session
from app.engine.bus import ProjectChanged, TreeHashMoved, WorkMoved
from app.models import Document, Project, User
from app.models.reference import ProgressState, SessionState
from app.schemas.pilot_work import ProgressStepRequestSchema
from app.services.container import ServiceContainer
from app.services.pilot_work_service import Worker
from app.services.project_event_service import ProjectEventService
from app.services.sse_connection_manager import SSEConnection, SSEConnectionManager
from app.utils.after_commit import clear_after_commit_callbacks
from app.utils.sender import SENDER_HEADER
from tests.support.estimates import listed, timed
from tests.support.people import put_person
from tests.support.working_on import Camp

DECISION = """---
title: Which tent?
---

```decision id=D1
options:
  - Dome
  - Tunnel
```
"""

type Connect = Callable[..., SSEConnection]


@pytest.fixture(autouse=True)
def _no_callbacks() -> Iterator[None]:
    clear_after_commit_callbacks()
    yield
    clear_after_commit_callbacks()


@pytest.fixture
def manager(container: ServiceContainer) -> SSEConnectionManager:
    return container.sse_connection_manager()


@pytest.fixture
def events(container: ServiceContainer) -> Iterator[ProjectEventService]:
    """A service of its own on the app's bus, taken off it afterwards."""
    bus = container.engine_bus()
    service = ProjectEventService(container, bus)
    yield service
    bus.unsubscribe(service.deliver)


@pytest.fixture
def connect(manager: SSEConnectionManager) -> Iterator[Connect]:
    """Opens a test connection, as the stream route registers one."""
    opened: list[SSEConnection] = []

    def open_one(
        request_id: str, subject: str | None, *, local_admin: bool = False
    ) -> SSEConnection:
        connection = manager.on_connect(request_id, subject, local_admin=local_admin)
        opened.append(connection)
        return connection

    yield open_one
    for connection in opened:
        manager.on_disconnect(connection)


def frames(connection: SSEConnection) -> list[dict[str, Any]]:
    """The events queued on the connection, in order."""
    queued = []
    while True:
        try:
            frame = connection.next_frame(timeout=0)
        except Empty:
            return queued
        assert frame is not None
        queued.append(json.loads(frame.removeprefix("data: ")))


def changed(project_id: uuid.UUID) -> dict[str, Any]:
    return {"type": "project_changed", "payload": {"project_id": str(project_id)}}


@pytest.mark.usefixtures("events")
class TestProjectEventService:
    def test_every_persons_connections_hear_of_the_change(
        self,
        container: ServiceContainer,
        connect: Connect,
        project: Project,
        person: User,
    ) -> None:
        ben = put_person(container, "ben", "Ben Example")
        assert ben.subject is not None
        ada_tab, ada_other_tab = (
            connect("ada-1", person.subject),
            connect("ada-2", person.subject),
        )
        ben_tab = connect("ben-1", ben.subject)

        with scoped_session(container):
            container.engine_bus().emit(ProjectChanged(project.id))

        assert [frames(tab) for tab in (ada_tab, ada_other_tab, ben_tab)] == [
            [changed(project.id)]
        ] * 3

    def test_every_service_users_connections_hear_every_projects_change_and_move(
        self,
        session: DbSession,
        container: ServiceContainer,
        connect: Connect,
        project: Project,
        project_session: models.Session,
        person: User,
        service_user: User,
    ) -> None:
        """A service user is a member of no project, and hears each one's
        two events as a person does."""
        container.record_service().place_work(project, project_session, "Camp")
        other = Project(created_by_user_id=person.id)
        session.add(other)
        session.flush()
        clear_after_commit_callbacks()
        ada_tab = connect("ada-1", person.subject)
        fleet_tabs = (
            connect("fleet-1", service_user.subject),
            connect("fleet-2", service_user.subject),
        )

        with scoped_session(container):
            container.engine_bus().emit(ProjectChanged(project.id))
            container.engine_bus().emit(ProjectChanged(other.id))
            container.engine_bus().emit(WorkMoved(project.id, project_session.id))

        heard = frames(ada_tab)
        assert [event["type"] for event in heard] == [
            "project_changed",
            "project_changed",
            "work_moved",
        ]
        assert [frames(tab) for tab in fleet_tabs] == [heard, heard]

    def test_a_connection_of_no_person_hears_nothing(
        self,
        container: ServiceContainer,
        connect: Connect,
        project: Project,
        person: User,
    ) -> None:
        newcomer = connect("newcomer-1", "subject-newcomer")
        unbound = connect("unbound-1", None)

        with scoped_session(container):
            container.engine_bus().emit(ProjectChanged(project.id))

        assert (frames(newcomer), frames(unbound)) == ([], [])

    def test_nothing_goes_out_before_the_commit_or_on_a_rollback(
        self,
        container: ServiceContainer,
        connect: Connect,
        project: Project,
        person: User,
    ) -> None:
        tab = connect("ada-1", person.subject)

        with pytest.raises(RuntimeError), scoped_session(container):
            container.engine_bus().emit(ProjectChanged(project.id))
            assert frames(tab) == []
            raise RuntimeError("the transaction fails")

        assert frames(tab) == []

    def test_the_engines_other_events_send_nothing(
        self,
        container: ServiceContainer,
        connect: Connect,
        project: Project,
        person: User,
    ) -> None:
        tab = connect("ada-1", person.subject)

        with scoped_session(container):
            container.engine_bus().emit(
                TreeHashMoved(f"draft-{project.number}/timeline.json", "a" * 64)
            )

        assert frames(tab) == []

    def test_an_answer_is_one_event_naming_its_project(
        self,
        session: DbSession,
        container: ServiceContainer,
        connect: Connect,
        project: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        with scoped_session(container):
            item = container.document_service().bear_item(
                project, "decision", "Which tent?", project_session, DECISION
            )
        tab = connect("ada-1", person.subject)

        # The answer publishes the text and marks the item done: the path and
        # the timeline both move.
        with scoped_session(container):
            container.record_service().answer(
                session.get_one(Document, item.id), "D1", person, "Dome"
            )

        assert frames(tab) == [changed(project.id)]

    def test_a_continuation_taking_the_answers_is_heard_on_another_connection(
        self,
        session: DbSession,
        container: ServiceContainer,
        connect: Connect,
        project: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        # Slice 005's I1: the Undo a person's other browser shows goes once a
        # continuation consumes the run's documents (review 1).
        ben = put_person(container, "ben", "Ben Example")
        project_session.conversation_id = "conv-1"
        project_session.state_code = SessionState.IDLE
        records = container.record_service()
        records.place_work(project, project_session, "Refining the camp")
        records.work_done(project_session.id, datetime.now(UTC))
        documents = container.document_service()
        item = documents.register(project, project_session, "/work/Example/a.md").item
        documents.publish_read(
            session.get_one(Document, item.id), DECISION, project_session.id
        )
        clear_after_commit_callbacks()
        bens_tab = connect("ben-1", ben.subject)

        with scoped_session(container):
            records.answer(session.get_one(Document, item.id), "D1", person, "Dome")
            assert frames(bens_tab) == []

        assert item.consumed_at is not None
        assert not records.offers_undo(item)
        assert changed(project.id) in frames(bens_tab)

    def test_each_project_changed_is_named(
        self,
        session: DbSession,
        container: ServiceContainer,
        connect: Connect,
        project: Project,
        person: User,
    ) -> None:
        other = Project(created_by_user_id=person.id)
        session.add(other)
        session.flush()
        tab = connect("ada-1", person.subject)

        with scoped_session(container):
            container.engine_bus().emit(ProjectChanged(project.id))
            container.engine_bus().emit(ProjectChanged(other.id))

        assert frames(tab) == [changed(project.id), changed(other.id)]

    def test_a_change_a_pages_request_commits_names_the_page_and_a_move_does_not(
        self,
        app: Flask,
        container: ServiceContainer,
        connect: Connect,
        project: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        container.record_service().place_work(project, project_session, "Camp")
        clear_after_commit_callbacks()
        tab = connect("ada-1", person.subject)

        with app.test_request_context(headers={SENDER_HEADER: "page1"}):
            container.engine_bus().emit(ProjectChanged(project.id))
            container.engine_bus().emit(WorkMoved(project.id, project_session.id))

        heard = frames(tab)
        assert heard[0] == {
            "type": "project_changed",
            "payload": {"project_id": str(project.id), "sender": "page1"},
        }
        assert heard[1]["type"] == "work_moved"
        assert "sender" not in heard[1]["payload"]
        assert len(heard) == 2

    def test_a_work_items_move_carries_its_status_as_it_reads_once_committed(
        self,
        container: ServiceContainer,
        connect: Connect,
        project: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        container.record_service().place_work(project, project_session, "Camp")
        clear_after_commit_callbacks()
        ada_tab = connect("ada-1", person.subject)
        ben = put_person(container, "ben", "Ben Example")
        ben_tab = connect("ben-1", ben.subject)

        with scoped_session(container):
            container.engine_bus().emit(WorkMoved(project.id, project_session.id))
            project_session.current_line = {
                "state": "thinking",
                "since": "2026-10-24T09:00:00+00:00",
            }

        moved = {
            "type": "work_moved",
            "payload": {
                "project_id": str(project.id),
                "item_id": str(project_session.id),
                "work": {
                    "state": "running",
                    "current_line": {
                        "state": "thinking",
                        "since": "2026-10-24T09:00:00Z",
                        "step": None,
                        "agent": None,
                        "task": None,
                        "text": None,
                    },
                    "environment": {
                        "id": project_session.environment_id,
                        "name": "Example-1",
                    },
                    "started_at": None,
                    "error": None,
                    "autopilot": False,
                    "pilots_own": False,
                    "setup": False,
                    "held_reason": None,
                    "held_running": None,
                    "note": None,
                    "waiting_on_documents": False,
                    "stopped_at": None,
                    "stopped_by": None,
                    "stopped_cause": None,
                    "nudge_owed": False,
                    "limit_wait": None,
                    "retried": None,
                    "progress": [],
                    "debriefed": False,
                    "estimate": None,
                },
            },
        }
        assert (frames(ada_tab), frames(ben_tab)) == ([moved], [moved])

    def test_a_work_items_move_carries_the_time_it_still_takes(
        self,
        container: ServiceContainer,
        session: DbSession,
        connect: Connect,
        project: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        """F156.8: the estimate reaches the line with the step's move, under
        the settings' 20 and 60."""
        container.record_service().place_work(project, project_session, "Camp")
        timed(session, project_session.id, "code-writer", 20)
        listed(session, project_session.id, "code-writer", pending=2)
        clear_after_commit_callbacks()
        tab = connect("ada-1", person.subject)

        with scoped_session(container):
            container.engine_bus().emit(WorkMoved(project.id, project_session.id))

        [moved] = frames(tab)
        # Its run has taken the ten timings of 20 minutes it holds, the
        # kind's history here.
        assert moved["payload"]["work"]["estimate"] == {
            "minutes": 40,
            "longer_than_usual": None,
            "marked": False,
            "kind": None,
            "ran_seconds": 200 * 60,
            "step_figures": [],
            "run_figures": None,
        }

    def test_a_jobs_move_carries_its_status_as_the_items_it_shows_on_hold_it(
        self,
        container: ServiceContainer,
        session: DbSession,
        connect: Connect,
        person: User,
    ) -> None:
        """F59.1: the job's move reaches each item it shows on, whose `job`
        holds the job's id and its status as the event carries them."""
        camp = Camp(container, session)
        run = camp.worker()
        survey = camp.registered(run, "# The survey\n\nNine of ten want the lake.\n")
        camp.ended(run)
        job = camp.job_after(run, SessionState.HELD)
        clear_after_commit_callbacks()
        tab = connect("ada-1", person.subject)

        with scoped_session(container):
            container.engine_bus().emit(WorkMoved(camp.project.id, job.id))

        shown = container.timeline_service().item_document(survey.id).job
        assert shown is not None
        assert frames(tab) == [
            {
                "type": "work_moved",
                "payload": {
                    "project_id": str(camp.project.id),
                    "item_id": str(shown.id),
                    "work": shown.work.model_dump(mode="json"),
                },
            }
        ]

    def test_a_change_of_a_work_items_steps_carries_its_list_and_nothing_else(
        self,
        container: ServiceContainer,
        connect: Connect,
        project: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        """F145.4: the list moves the item's tile through the live event, and
        nothing else of the project's screens."""
        container.record_service().place_work(project, project_session, "Camp")
        clear_after_commit_callbacks()
        tab = connect("ada-1", person.subject)
        assert project_session.environment_id is not None
        worker = Worker(
            project_session.id,
            project.id,
            project_session.environment_id,
            project_session.id,
        )

        with scoped_session(container):
            container.pilot_work_service().set_progress(
                worker,
                [
                    ProgressStepRequestSchema(
                        code="test", label="Test", state=ProgressState.ACTIVE
                    ),
                    ProgressStepRequestSchema(code="docs", label="Docs", state=None),
                ],
            )

        [frame] = frames(tab)
        assert (frame["type"], frame["payload"]["item_id"]) == (
            "work_moved",
            str(project_session.id),
        )
        assert frame["payload"]["work"]["progress"] == [
            {"code": "test", "label": "Test", "state": "active", "why": None},
            {"code": "docs", "label": "Docs", "state": "pending", "why": None},
        ]

    def test_a_move_of_a_session_with_no_work_item_sends_nothing(
        self,
        container: ServiceContainer,
        connect: Connect,
        project: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        tab = connect("ada-1", person.subject)

        with scoped_session(container):
            container.engine_bus().emit(WorkMoved(project.id, project_session.id))

        assert frames(tab) == []

    def test_a_failed_work_items_move_carries_its_error(
        self,
        container: ServiceContainer,
        connect: Connect,
        project: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        container.record_service().place_work(project, project_session, "Camp")
        project_session.state_code = SessionState.FAILED
        project_session.error = "The environment limit is reached"
        clear_after_commit_callbacks()
        tab = connect("ada-1", person.subject)

        with scoped_session(container):
            container.engine_bus().emit(WorkMoved(project.id, project_session.id))

        [frame] = frames(tab)
        assert (frame["type"], frame["payload"]["work"]["state"]) == (
            "work_moved",
            "failed",
        )
        assert frame["payload"]["work"]["error"] == "The environment limit is reached"
