"""/api/projects/testing: a work item's worker's registrations and attachments with
their effects and the list of steps it publishes (TEST-6)."""

import uuid
from typing import Any

import pytest
from flask.testing import FlaskClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import models
from app.models import (
    Attachment,
    Document,
    Environment,
    Item,
    ItemAttachment,
    ProgressStep,
    Project,
    StepTiming,
    StepTranscript,
)
from app.models.reference import ProgressState, SessionState
from app.services.container import ServiceContainer
from app.services.controller_client import ControllerClient
from app.services.session_record_service import read_records
from tests.api.testing_record.support import (
    REGISTERED,
    WORK_REPO,
    _count,
    _progress_path,
    _registrations_path,
    _turn_in_flight,
    _worker_attachments_path,
)
from tests.support.fake_controller import ServedFakeController


@pytest.mark.usefixtures("person")
class TestCreateRegistration:
    @pytest.fixture
    def work_item(
        self,
        session: Session,
        container: ServiceContainer,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        project: Project,
        environment: Environment,
    ) -> models.Session:
        """A work item's Session running in an environment the fake holds,
        where its worker wrote the document's file."""
        fake_controller.add_environment(environment.id, status="running")
        fake_controller.put_file(
            environment.id, REGISTERED, b"# Two sites\n\n```question id=Q1\n```\n"
        )
        run = models.Session(
            project_id=project.id,
            environment_id=environment.id,
            kind_code="work",
            cwd="/work/Camp",
            token_hash="2" * 64,
            state_code=SessionState.RUNNING,
        )
        session.add(run)
        session.flush()
        container.record_service().place_work(
            project, run, "Building the camp", repo=WORK_REPO
        )
        return run

    def test_it_registers_the_file_as_the_sessions_worker_does(
        self, client: FlaskClient, session: Session, work_item: models.Session
    ) -> None:
        response = client.post(
            _registrations_path(work_item.id), json={"path": REGISTERED}
        )

        assert response.status_code == 201
        item_id = uuid.UUID(response.get_json()["id"])
        document = session.get_one(Document, item_id)
        assert (
            document.source_environment_id,
            document.source_path,
            document.published_text,
        ) == (work_item.environment_id, REGISTERED, None)
        assert session.get_one(Item, item_id).created_by_session_id == work_item.id
        again = client.post(
            _registrations_path(work_item.id), json={"path": REGISTERED}
        )
        assert (again.status_code, again.get_json()) == (200, {"id": str(item_id)})

    def test_a_tool_use_id_names_the_effect_in_the_turn_in_flight(
        self, client: FlaskClient, session: Session, work_item: models.Session
    ) -> None:
        _turn_in_flight(session, work_item)

        response = client.post(
            _registrations_path(work_item.id),
            json={"path": REGISTERED, "tool_use_id": "toolu_01"},
        )

        assert response.status_code == 201
        [record] = read_records(session, work_item.id, limit=10)
        assert record.record.payload["toolUseId"] == "toolu_01"
        assert record.record.payload["effect"]["verb"] == "Registered"

    def test_an_item_that_is_no_work_item_is_not_found(
        self, client: FlaskClient, item: Item
    ) -> None:
        for item_id in (item.id, uuid.uuid4()):
            response = client.post(
                _registrations_path(item_id), json={"path": REGISTERED}
            )

            assert response.status_code == 404

    def test_a_work_item_whose_start_gave_it_no_environment_conflicts(
        self, client: FlaskClient, session: Session, work_item: models.Session
    ) -> None:
        work_item.environment_id = None
        session.flush()

        response = client.post(
            _registrations_path(work_item.id), json={"path": REGISTERED}
        )

        assert response.status_code == 409
        assert response.get_json()["error"] == (
            f"Cannot register document {REGISTERED} because work item"
            f" {work_item.id} has no environment yet"
        )

    def test_a_file_that_cannot_be_registered_conflicts_with_the_reason(
        self, client: FlaskClient, work_item: models.Session
    ) -> None:
        path = "/work/Camp/docs/missing.md"

        response = client.post(_registrations_path(work_item.id), json={"path": path})

        assert response.status_code == 409
        assert response.get_json()["error"].startswith(
            f"Cannot register document {path} because the controller answered 404"
        )

    def test_an_empty_path_is_invalid(
        self, client: FlaskClient, work_item: models.Session
    ) -> None:
        response = client.post(_registrations_path(work_item.id), json={"path": ""})

        assert response.status_code == 400

    def test_a_controller_that_does_not_answer_is_502(
        self,
        client: FlaskClient,
        fake_controller: ServedFakeController,
        work_item: models.Session,
    ) -> None:
        fake_controller.outage()

        response = client.post(
            _registrations_path(work_item.id), json={"path": REGISTERED}
        )

        assert response.status_code == 502


SURVEY = "/work/Camp/docs/survey"


@pytest.mark.usefixtures("person")
class TestCreateWorkerAttachment:
    @pytest.fixture
    def work_item(
        self,
        session: Session,
        container: ServiceContainer,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        project: Project,
        environment: Environment,
    ) -> models.Session:
        """A work item's Session running in an environment the fake holds,
        its brief in flight, where its worker wrote a folder of two files."""
        fake_controller.add_environment(environment.id, status="running")
        fake_controller.put_file(environment.id, f"{SURVEY}/sites.md", b"# Sites\n")
        fake_controller.put_file(environment.id, f"{SURVEY}/costs.csv", b"a,b\n")
        run = models.Session(
            project_id=project.id,
            environment_id=environment.id,
            kind_code="work",
            cwd="/work/Camp",
            token_hash="2" * 64,
            state_code=SessionState.RUNNING,
        )
        session.add(run)
        session.flush()
        container.record_service().place_work(
            project, run, "Building the camp", repo=WORK_REPO
        )
        _turn_in_flight(session, run)
        return run

    def test_it_attaches_the_folder_as_the_sessions_worker_does_with_its_effect(
        self, client: FlaskClient, session: Session, work_item: models.Session
    ) -> None:
        response = client.post(
            _worker_attachments_path(work_item.id),
            json={"path": SURVEY, "tool_use_id": "toolu_01"},
        )

        assert response.status_code == 201
        ids = [uuid.UUID(id_) for id_ in response.get_json()["ids"]]
        attachments = [session.get_one(Attachment, id_) for id_ in ids]
        assert [attachment.filename for attachment in attachments] == [
            "costs.csv",
            "sites.md",
        ]
        assert (
            session.scalars(
                select(ItemAttachment.item_id).where(
                    ItemAttachment.attachment_id.in_(ids)
                )
            ).all()
            == [work_item.id] * 2
        )
        [record] = read_records(session, work_item.id, limit=10)
        assert record.record.payload == {
            "type": "effect",
            "toolUseId": "toolu_01",
            "effect": {
                "verb": "Attached",
                "label": "survey, 2 files",
                "itemId": str(work_item.id),
            },
        }

    def test_to_names_the_item_it_hangs_on(
        self,
        client: FlaskClient,
        session: Session,
        container: ServiceContainer,
        project: Project,
        work_item: models.Session,
    ) -> None:
        notice = container.document_service().bear_item(
            project, "notice", "Sites", work_item, "# Sites\n"
        )

        response = client.post(
            _worker_attachments_path(work_item.id),
            json={"path": f"{SURVEY}/sites.md", "to": str(notice.id)},
        )

        assert response.status_code == 201
        [id_] = response.get_json()["ids"]
        assert session.scalars(
            select(ItemAttachment.item_id).where(
                ItemAttachment.attachment_id == uuid.UUID(id_)
            )
        ).all() == [notice.id]

    def test_an_item_that_is_no_work_item_is_not_found(
        self, client: FlaskClient, item: Item
    ) -> None:
        for item_id in (item.id, uuid.uuid4()):
            response = client.post(
                _worker_attachments_path(item_id), json={"path": SURVEY}
            )

            assert response.status_code == 404

    def test_a_path_that_cannot_be_copied_conflicts_with_the_reason(
        self, client: FlaskClient, work_item: models.Session
    ) -> None:
        path = "/work/Camp/docs/missing.md"

        response = client.post(
            _worker_attachments_path(work_item.id), json={"path": path}
        )

        assert response.status_code == 409
        assert response.get_json()["error"].startswith(f"Cannot attach {path}")

    def test_an_empty_path_is_invalid(
        self, client: FlaskClient, work_item: models.Session
    ) -> None:
        response = client.post(
            _worker_attachments_path(work_item.id), json={"path": ""}
        )

        assert response.status_code == 400


@pytest.mark.usefixtures("person")
class TestCreateProgress:
    @pytest.fixture
    def work_item(
        self,
        session: Session,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> models.Session:
        """A work item's Session, its turn running."""
        run = models.Session(
            project_id=project.id,
            environment_id=environment.id,
            kind_code="work",
            cwd="/work/Camp",
            token_hash="2" * 64,
            state_code=SessionState.RUNNING,
        )
        session.add(run)
        session.flush()
        container.record_service().place_work(
            project, run, "Building the camp", repo=WORK_REPO
        )
        return run

    def test_it_replaces_the_list_as_the_worker_does_and_answers_it(
        self, client: FlaskClient, session: Session, work_item: models.Session
    ) -> None:
        published = client.post(
            _progress_path(work_item.id),
            json={
                "steps": [
                    {"code": "P1.code", "label": "P1 · code", "state": "done"},
                    {"code": "test", "label": "Test", "state": "active"},
                ]
            },
        )

        response = client.post(
            _progress_path(work_item.id),
            json={
                "steps": [
                    {"code": "P1.code", "label": "P1 · code"},
                    {"code": "test", "label": "Test"},
                    {"code": "docs", "label": "Docs"},
                ]
            },
        )

        assert published.status_code == 200, published.get_json()
        assert (response.status_code, response.get_json()) == (
            200,
            {
                "steps": [
                    {
                        "code": "P1.code",
                        "label": "P1 · code",
                        "state": "done",
                        "why": None,
                    },
                    {"code": "test", "label": "Test", "state": "active", "why": None},
                    {"code": "docs", "label": "Docs", "state": "pending", "why": None},
                ]
            },
        )
        assert [
            (step.code, step.state_code)
            for step in session.scalars(
                select(ProgressStep)
                .where(ProgressStep.work_id == work_item.id)
                .order_by(ProgressStep.position)
            )
        ] == [
            ("P1.code", ProgressState.DONE),
            ("test", ProgressState.ACTIVE),
            ("docs", ProgressState.PENDING),
        ]

    def test_no_steps_remove_the_list(
        self, client: FlaskClient, session: Session, work_item: models.Session
    ) -> None:
        client.post(
            _progress_path(work_item.id),
            json={"steps": [{"code": "test", "label": "Test"}]},
        )

        response = client.post(_progress_path(work_item.id), json={"steps": []})

        assert (response.status_code, response.get_json()) == (200, {"steps": []})
        assert _count(session, ProgressStep) == 0

    def test_a_steps_why_is_stored_and_answered_with_it(
        self, client: FlaskClient, session: Session, work_item: models.Session
    ) -> None:
        """DB 327: on any step, a step without one answering none."""
        why = "The reviewer found the downgrade left the column"

        response = client.post(
            _progress_path(work_item.id),
            json={
                "steps": [
                    {"code": "P1.code", "label": "P1 · code", "state": "done"},
                    {"code": "P1.code-2", "label": "P1 · code 2", "why": why},
                ]
            },
        )

        assert (response.status_code, response.get_json()) == (
            200,
            {
                "steps": [
                    {
                        "code": "P1.code",
                        "label": "P1 · code",
                        "state": "done",
                        "why": None,
                    },
                    {
                        "code": "P1.code-2",
                        "label": "P1 · code 2",
                        "state": "pending",
                        "why": why,
                    },
                ]
            },
        )
        assert [
            step.why
            for step in session.scalars(
                select(ProgressStep)
                .where(ProgressStep.work_id == work_item.id)
                .order_by(ProgressStep.position)
            )
        ] == [None, why]

    def test_a_steps_kind_conversations_duration_and_mark_are_taken_as_the_tools(
        self, client: FlaskClient, session: Session, work_item: models.Session
    ) -> None:
        """The real route's schema and service (F156.1, F156.2): the fields
        kept on the step, and a step that goes done with a kind and a duration
        timed."""
        thread = "6f1d2c9e-0b7a-4e58-9a31-5c8e2f4d7b06"
        step = {
            "code": "P1.code",
            "label": "P1 · code",
            "kind": "code-writer",
            "conversations": [thread],
        }

        listed = client.post(
            _progress_path(work_item.id),
            json={"steps": [{**step, "marked": False}]},
        )
        done = client.post(
            _progress_path(work_item.id),
            json={
                "steps": [{**step, "state": "done", "duration": 1440, "marked": True}]
            },
        )
        refused = client.post(
            _progress_path(work_item.id),
            json={"steps": [{**step, "state": "active", "duration": 5}]},
        )
        unknown = client.post(
            _progress_path(work_item.id), json={"steps": [{**step, "size": 3}]}
        )

        assert [
            response.status_code for response in (listed, done, refused, unknown)
        ] == [200, 200, 409, 400]
        assert refused.get_json()["error"] == (
            f"Cannot set the progress of work item {work_item.id} because step"
            " P1.code has a duration and is not done"
        )
        [stored] = session.scalars(select(ProgressStep)).all()
        assert (stored.kind_code, stored.marked, stored.listed_ahead) == (
            "code-writer",
            True,
            True,
        )
        assert [
            (naming.code, naming.session_id)
            for naming in session.scalars(select(StepTranscript))
        ] == [("P1.code", thread)]
        assert [
            (
                timing.work_id,
                timing.code,
                timing.kind_code,
                timing.duration,
                timing.listed_ahead,
                timing.marked,
                timing.repo,
            )
            for timing in session.scalars(select(StepTiming))
        ] == [(work_item.id, "P1.code", "code-writer", 1440, True, True, WORK_REPO)]

    def test_an_item_that_is_no_work_item_is_not_found(
        self, client: FlaskClient, item: Item
    ) -> None:
        for item_id in (item.id, uuid.uuid4()):
            response = client.post(_progress_path(item_id), json={"steps": []})

            assert response.status_code == 404

    def test_a_session_with_no_turn_running_is_refused(
        self, client: FlaskClient, session: Session, work_item: models.Session
    ) -> None:
        work_item.state_code = SessionState.STOPPED
        session.flush()

        response = client.post(
            _progress_path(work_item.id),
            json={"steps": [{"code": "test", "label": "Test"}]},
        )

        assert response.status_code == 403
        assert _count(session, ProgressStep) == 0

    def test_a_work_item_whose_start_gave_it_no_environment_conflicts(
        self, client: FlaskClient, session: Session, work_item: models.Session
    ) -> None:
        work_item.environment_id = None
        session.flush()

        response = client.post(_progress_path(work_item.id), json={"steps": []})

        assert response.status_code == 409
        assert response.get_json()["error"] == (
            f"Cannot set the progress of work item {work_item.id} because work"
            f" item {work_item.id} has no environment yet"
        )

    def test_a_repeated_code_conflicts_and_changes_nothing(
        self, client: FlaskClient, session: Session, work_item: models.Session
    ) -> None:
        response = client.post(
            _progress_path(work_item.id),
            json={
                "steps": [
                    {"code": "test", "label": "Test"},
                    {"code": "test", "label": "Test again"},
                ]
            },
        )

        assert response.status_code == 409
        assert response.get_json()["error"] == (
            f"Cannot set the progress of work item {work_item.id} because code"
            " test is repeated"
        )
        assert _count(session, ProgressStep) == 0

    @pytest.mark.parametrize(
        "body",
        [
            {},
            {"steps": [{"code": "", "label": "Test"}]},
            {"steps": [{"code": "test", "label": ""}]},
            {"steps": [{"code": "test", "label": "Test", "state": "failed"}]},
            {"steps": [{"code": "c" * 65, "label": "Test"}]},
            {"steps": [{"code": "test", "label": "l" * 121}]},
            {"steps": [{"code": "test", "label": "Test", "why": ""}]},
            {"steps": [{"code": "test", "label": "Test", "why": "w" * 121}]},
            {"steps": [{"code": "test", "label": "Test", "note": "x"}]},
            {"steps": [{"code": f"s{n}", "label": "Step"} for n in range(101)]},
        ],
        ids=[
            "no steps",
            "an empty code",
            "an empty label",
            "a state outside the three",
            "a code past 64",
            "a label past 120",
            "an empty why",
            "a why past 120",
            "a field it does not know",
            "a list past 100",
        ],
    )
    def test_a_body_the_worker_s_call_refuses_is_invalid(
        self,
        client: FlaskClient,
        session: Session,
        work_item: models.Session,
        body: dict[str, Any],
    ) -> None:
        response = client.post(_progress_path(work_item.id), json=body)

        assert response.status_code == 400
        assert _count(session, ProgressStep) == 0
