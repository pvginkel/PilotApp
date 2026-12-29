"""/api/projects/testing: a pre-ruling pass's questions to a registered document's
writer, its clarification run, notes and alerts (TEST-6)."""

import uuid
from collections.abc import Callable
from typing import Any

import pytest
from dependency_injector import providers
from flask.testing import FlaskClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import models
from app.models import (
    ClarificationRun,
    Document,
    Environment,
    Item,
    PilotNote,
    Project,
    Turn,
    Work,
    WriterQuestion,
)
from app.models.reference import SessionState, WorkTrigger
from app.services.container import ServiceContainer
from app.utils.after_commit import clear_after_commit_callbacks
from tests.api.testing_record.support import (
    QUESTIONED,
    REGISTERED,
    _alerts_path,
    _clarification_path,
    _notes_path,
    _starts,
    _timeline_item,
    _within,
    _writer_questions_path,
)
from tests.support.supervisor import Supervise


@pytest.mark.usefixtures("person")
class TestCreateWriterQuestions:
    @pytest.fixture
    def document(
        self,
        session: Session,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> Item:
        """A document a worker registered, read at its run's end, committed
        so that a refused call's rollback keeps it."""
        run = models.Session(
            project_id=project.id,
            environment_id=environment.id,
            kind_code="work",
            cwd="/work/Camp",
            token_hash="2" * 64,
            state_code=SessionState.IDLE,
        )
        session.add(run)
        session.flush()
        documents = container.document_service()
        item = documents.register(project, run, REGISTERED).item
        documents.publish_read(session.get_one(Document, item.id), QUESTIONED, run.id)
        session.commit()
        return item

    def test_a_passs_questions_are_asked_in_one_job_turn_and_its_blocks_say_so(
        self,
        client: FlaskClient,
        session: Session,
        project: Project,
        document: Item,
    ) -> None:
        response = client.post(
            _writer_questions_path(document.id),
            json={
                "questions": [
                    {"block": "Q2", "question": "Which lake?"},
                    {"block": "Q1", "question": "Which site?"},
                ]
            },
        )

        assert response.status_code == 201
        assert response.get_json() == {"blocks": ["Q1", "Q2"]}
        [job] = session.scalars(
            select(models.Session).where(models.Session.kind_code == "job")
        )
        assert (job.project_id, job.state_code) == (project.id, SessionState.IDLE)
        [turn] = session.scalars(select(Turn).where(Turn.session_id == job.id))
        assert turn.ended_at is not None
        assert [
            (question.turn_id, question.question)
            for question in session.scalars(
                select(WriterQuestion).order_by(WriterQuestion.id)
            )
        ] == [(turn.id, "Which lake?"), (turn.id, "Which site?")]
        line = _timeline_item(client, str(project.id), str(document.id))
        assert [
            part["block"]["id"]
            for part in line["body"]
            if part["type"] == "block" and part["block"]["writer_asked"]
        ] == ["Q1", "Q2"]

    def test_an_unknown_item_or_block_is_not_found(
        self, client: FlaskClient, document: Item
    ) -> None:
        unknown = client.post(
            _writer_questions_path(uuid.uuid4()),
            json={"questions": [{"block": "Q1", "question": "Which?"}]},
        )
        no_block = client.post(
            _writer_questions_path(document.id),
            json={"questions": [{"block": "Q9", "question": "Which?"}]},
        )

        assert (unknown.status_code, no_block.status_code) == (404, 404)

    def test_a_block_asked_about_already_conflicts(
        self, client: FlaskClient, session: Session, document: Item
    ) -> None:
        body = {"questions": [{"block": "Q1", "question": "Which?"}]}
        assert (
            client.post(_writer_questions_path(document.id), json=body).status_code
            == 201
        )

        response = client.post(_writer_questions_path(document.id), json=body)

        assert response.status_code == 409
        assert response.get_json()["error"].endswith(
            "because its writer was asked about block Q1 already"
        )

    @pytest.mark.parametrize(
        "body",
        [
            {"questions": []},
            {"questions": [{"block": "", "question": "Which?"}]},
            {"questions": [{"block": "Q1", "question": ""}]},
        ],
        ids=["no-question", "an-empty-block", "an-empty-question"],
    )
    def test_a_body_that_is_not_questions_is_invalid(
        self, client: FlaskClient, document: Item, body: dict[str, Any]
    ) -> None:
        response = client.post(_writer_questions_path(document.id), json=body)

        assert response.status_code == 400


@pytest.mark.usefixtures("person")
class TestCreateNotesAndAlerts:
    @pytest.fixture
    def documents(
        self,
        session: Session,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
    ) -> tuple[Item, Item]:
        """Two open documents of the project, committed so that a refused
        call's rollback keeps them."""
        bear = container.document_service().bear_item
        camp = bear(project, "document", "Camp plan", project_session, QUESTIONED)
        site = bear(project, "document", "Camp site", project_session, QUESTIONED)
        session.commit()
        return camp, site

    def test_a_note_is_written_in_a_passs_turn_and_read_on_its_block(
        self,
        client: FlaskClient,
        session: Session,
        project: Project,
        documents: tuple[Item, Item],
    ) -> None:
        camp, _ = documents

        response = client.post(
            _notes_path(camp.id),
            json={
                "block": "Q1",
                "text": "The north shore flooded.",
                "suggested_answer": "Lake Ilm",
                "suggested_note": "Dry ground",
            },
        )

        assert response.status_code == 200
        assert response.get_json() == {"outcome": "written"}
        [job] = session.scalars(
            select(models.Session).where(models.Session.kind_code == "job")
        )
        assert (job.project_id, job.state_code) == (project.id, SessionState.IDLE)
        [turn] = session.scalars(select(Turn).where(Turn.session_id == job.id))
        assert turn.ended_at is not None
        [note] = session.scalars(select(PilotNote))
        assert note.turn_id == turn.id
        line = _timeline_item(client, str(project.id), str(camp.id))
        assert {
            part["block"]["id"]: _within(
                part["block"]["pilots_note"],
                {
                    "text": "The north shore flooded.",
                    "suggested_answer": "Lake Ilm",
                    "suggested_note": "Dry ground",
                    "differs": False,
                },
            )
            for part in line["body"]
            if part["type"] == "block"
        } == {"Q1": True, "Q2": False}

    def test_a_note_on_the_item_as_a_whole_and_its_withdrawal(
        self,
        client: FlaskClient,
        project: Project,
        documents: tuple[Item, Item],
    ) -> None:
        camp, _ = documents

        written = client.post(_notes_path(camp.id), json={"text": "Read it first."})
        shown = _timeline_item(client, str(project.id), str(camp.id))["pilots_note"]
        withdrawn = client.post(_notes_path(camp.id), json={})

        assert written.get_json() == {"outcome": "written"}
        assert _within(shown, {"text": "Read it first.", "late": False})
        assert withdrawn.get_json() == {"outcome": "withdrawn"}
        assert (
            _timeline_item(client, str(project.id), str(camp.id))["pilots_note"] is None
        )

    def test_an_alert_is_written_in_a_passs_turn_and_read_on_its_item(
        self,
        client: FlaskClient,
        project: Project,
        documents: tuple[Item, Item],
    ) -> None:
        camp, site = documents

        response = client.post(
            _alerts_path(camp.id),
            json={"text": "Pick the site first.", "awaits": f"{site.id}/Q2"},
        )

        assert response.status_code == 200
        assert response.get_json() == {"outcome": "written"}
        assert _timeline_item(client, str(project.id), str(camp.id))["send_alert"] == {
            "text": "Pick the site first.",
            "awaits": {"item": str(site.id), "title": "Camp site", "block": "Q2"},
        }

    def test_what_the_tools_refuse_conflicts_and_an_unknown_item_is_not_found(
        self, client: FlaskClient, documents: tuple[Item, Item]
    ) -> None:
        camp, _ = documents

        unknown = client.post(_notes_path(uuid.uuid4()), json={"text": "Why."})
        no_block = client.post(_notes_path(camp.id), json={"block": "Q9", "text": "?"})
        none_stands = client.post(_notes_path(camp.id), json={"block": "Q1"})
        half = client.post(_alerts_path(camp.id), json={"text": "First."})

        assert (unknown.status_code, no_block.status_code) == (404, 404)
        assert (none_stands.status_code, half.status_code) == (409, 409)
        assert none_stands.get_json()["error"].endswith(
            f"because no note of Pilot's stands on {camp.id}/Q1"
        )

    @pytest.mark.parametrize(
        ("path", "body"),
        [
            (_notes_path, {"block": ""}),
            (_notes_path, {"text": ""}),
            (_notes_path, {"answer": "Yes"}),
            (_alerts_path, {"text": "First.", "awaits": "D1"}),
        ],
        ids=["an-empty-block", "empty-text", "an-unknown-field", "a-bare-local-id"],
    )
    def test_a_body_that_is_not_a_note_or_an_alert_is_invalid(
        self,
        client: FlaskClient,
        documents: tuple[Item, Item],
        path: Callable[[uuid.UUID], str],
        body: dict[str, Any],
    ) -> None:
        response = client.post(path(documents[0].id), json=body)

        assert response.status_code == 400


@pytest.mark.usefixtures("person")
class TestCreateClarification:
    @pytest.fixture
    def document(
        self,
        session: Session,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> Item:
        """A document a worker's run registered, read at its run's end,
        committed so that a refused call's rollback keeps it."""
        run = models.Session(
            project_id=project.id,
            environment_id=environment.id,
            kind_code="work",
            conversation_id="conv-camp",
            cwd="/work/Camp",
            token_hash="2" * 64,
            state_code=SessionState.IDLE,
        )
        session.add(run)
        session.flush()
        container.record_service().place_work(project, run, "Writing the refinement")
        documents = container.document_service()
        item = documents.register(project, run, REGISTERED).item
        documents.publish_read(session.get_one(Document, item.id), QUESTIONED, run.id)
        session.commit()
        return item

    def test_the_reply_is_the_documents_clarification_split_per_block(
        self,
        client: FlaskClient,
        session: Session,
        project: Project,
        document: Item,
    ) -> None:
        client.post(
            _writer_questions_path(document.id),
            json={
                "questions": [
                    {"block": "Q2", "question": "Which lake?"},
                    {"block": "Q1", "question": "Which site?"},
                ]
            },
        )

        response = client.post(
            _clarification_path(document.id),
            json={"reply": "## Q1\nThe north shore.\n\n## Q2\nLake Ilm."},
        )

        assert response.status_code == 201
        run_id = uuid.UUID(response.get_json()["id"])
        run = session.get_one(models.Session, run_id)
        assert (run.kind_code, run.conversation_id) == ("work", "conv-camp")
        assert session.get_one(Work, run_id).trigger_code is None
        [asking] = session.scalars(
            select(Work).where(Work.trigger_code == WorkTrigger.WORKER_TURN_ENDED)
        )
        assert asking.trigger_item_id == document.created_by_session_id
        line = _timeline_item(client, str(project.id), str(document.id))
        [clarification] = line["clarifications"]
        assert [
            (each["block"], each["reply"]) for each in clarification["questions"]
        ] == [("Q1", "The north shore."), ("Q2", "Lake Ilm.")]
        assert clarification["split"] is True
        run_line = _timeline_item(client, str(project.id), str(run_id))
        assert run_line["title"] == "Clarify refinement.md"
        assert run_line["done"]["cause"] == "turn_ended"

    def test_an_unknown_item_is_not_found(self, client: FlaskClient) -> None:
        response = client.post(
            _clarification_path(uuid.uuid4()), json={"reply": "Lake Ilm."}
        )

        assert response.status_code == 404

    @pytest.mark.usefixtures("controller_client", "fake_controller")
    def test_with_no_reply_the_run_is_placed_to_start_through_the_gate(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        supervise: Supervise,
        session: Session,
        project: Project,
        document: Item,
    ) -> None:
        clear_after_commit_callbacks()
        container.session_start_service.override(
            providers.Object(_starts(container, supervise, controller_configured=True))
        )
        try:
            client.post(
                _writer_questions_path(document.id),
                json={"questions": [{"block": "Q1", "question": "Which site?"}]},
            )

            response = client.post(_clarification_path(document.id), json={})
            again = client.post(_clarification_path(document.id), json={})
        finally:
            container.session_start_service.reset_last_overriding()
            clear_after_commit_callbacks()

        assert response.status_code == 201
        run_id = uuid.UUID(response.get_json()["id"])
        run = session.get_one(models.Session, run_id)
        assert (run.conversation_id, run.state_code) == (
            "conv-camp",
            SessionState.STARTING,
        )
        clarification = session.get_one(ClarificationRun, run_id)
        assert (clarification.reply, clarification.replied_at) == (None, None)
        run_line = _timeline_item(client, str(project.id), str(run_id))
        assert (run_line["title"], run_line["done"]) == ("Clarify refinement.md", None)
        [line] = _timeline_item(client, str(project.id), str(document.id))[
            "clarifications"
        ]
        assert (line["reply"], [each["block"] for each in line["questions"]]) == (
            None,
            ["Q1"],
        )
        assert again.status_code == 409

    def test_a_document_asked_nothing_or_replied_to_already_conflicts(
        self, client: FlaskClient, document: Item
    ) -> None:
        asked_nothing = client.post(
            _clarification_path(document.id), json={"reply": "Lake Ilm."}
        )
        client.post(
            _writer_questions_path(document.id),
            json={"questions": [{"block": "Q1", "question": "Which site?"}]},
        )
        assert (
            client.post(
                _clarification_path(document.id), json={"reply": "North."}
            ).status_code
            == 201
        )

        again = client.post(_clarification_path(document.id), json={"reply": "South."})

        assert (asked_nothing.status_code, again.status_code) == (409, 409)
        assert asked_nothing.get_json()["error"].endswith(
            "because its writer was asked nothing"
        )
        assert again.get_json()["error"].endswith(
            "because the pass that asked has its clarification run already"
        )

    @pytest.mark.parametrize(
        "body", [{"reply": ""}, {"reply": 7}], ids=["an-empty-one", "no-text"]
    )
    def test_a_reply_that_is_no_text_is_invalid(
        self, client: FlaskClient, document: Item, body: dict[str, Any]
    ) -> None:
        response = client.post(_clarification_path(document.id), json=body)

        assert response.status_code == 400
