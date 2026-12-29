"""The session routes: a work item's Stop (F67), and a stopped one's Close,
which closes it for good (DB 345)."""

import uuid
from datetime import UTC, datetime
from typing import Any

import pytest
from flask.testing import FlaskClient
from sqlalchemy.orm import Session as DbSession

from app import models
from app.models import Item, Project, User
from app.models.reference import ProgressState, SessionState
from app.schemas.pilot_work import ProgressStepRequestSchema
from app.services.container import ServiceContainer
from app.services.pilot_work_service import Worker
from tests.api.sessions.support import STEPS, SUBJECT, _job, _work_item, sign_in


class TestStopSession:
    def test_it_stops_the_work_item_and_answers_its_status(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        session: DbSession,
        person: User,
        project: Project,
        project_session: models.Session,
    ) -> None:
        run = _work_item(
            container, session, project, project_session, SessionState.RUNNING
        )
        sign_in(client, SUBJECT)

        response = client.post(f"/api/projects/ui/sessions/{run.id}/stop")

        assert response.status_code == 200, response.get_json()
        body = response.get_json()
        assert (body["state"], body["current_line"]) == ("stopped", None)
        assert body["stopped_at"] is not None
        assert body["stopped_by"]["handle"] == "ada"
        assert session.get_one(models.Session, run.id).stopped_by_user_id == person.id

    def test_the_stopped_work_item_keeps_its_steps(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        session: DbSession,
        person: User,
        project: Project,
        project_session: models.Session,
    ) -> None:
        """F145.1: Stop then Resume keeps the list (F26.7)."""
        run = _work_item(
            container, session, project, project_session, SessionState.RUNNING
        )
        assert run.environment_id is not None
        container.pilot_work_service().set_progress(
            Worker(run.id, project.id, run.environment_id, run.id),
            [
                ProgressStepRequestSchema(
                    code="test", label="Test", state=ProgressState.ACTIVE
                ),
                ProgressStepRequestSchema(code="docs", label="Docs", state=None),
            ],
        )
        sign_in(client, SUBJECT)

        response = client.post(f"/api/projects/ui/sessions/{run.id}/stop")

        assert response.status_code == 200, response.get_json()
        assert response.get_json()["progress"] == STEPS

    def test_a_held_work_item_with_no_environment_yet_answers_its_status(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        session: DbSession,
        person: User,
        project: Project,
    ) -> None:
        held = models.Session(
            project_id=project.id,
            kind_code="work",
            cwd="/work/Example",
            token_hash="2" * 64,
            state_code=SessionState.HELD,
        )
        session.add(held)
        session.flush()
        run = _work_item(container, session, project, held, SessionState.HELD)
        sign_in(client, SUBJECT)

        response = client.post(f"/api/projects/ui/sessions/{run.id}/stop")
        records = client.get(f"/api/projects/ui/sessions/{run.id}/records")

        assert response.status_code == 200, response.get_json()
        body = response.get_json()
        assert (body["state"], body["environment"]) == ("stopped", None)
        assert records.status_code == 200, records.get_json()
        # C13: its unsent turn's stop, the record the session log reads.
        (record,) = records.get_json()["records"]
        assert (record["kind"], record["turn"], record["payload"]) == (
            "server",
            1,
            {"type": "stopped-unsent"},
        )

    def test_an_idle_work_item_owed_its_nudge_is_stopped(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        session: DbSession,
        person: User,
        project: Project,
        project_session: models.Session,
    ) -> None:
        """W8: halted or paused at its turn's end, its nudge owed no more."""
        run = _work_item(
            container, session, project, project_session, SessionState.IDLE
        )
        run.nudge_owed_at = datetime.now(UTC)
        session.flush()
        sign_in(client, SUBJECT)

        response = client.post(f"/api/projects/ui/sessions/{run.id}/stop")

        assert response.status_code == 200, response.get_json()
        body = response.get_json()
        assert body["state"] == "stopped"
        assert body["stopped_by"]["handle"] == "ada"
        assert session.get_one(models.Session, run.id).nudge_owed_at is None

    @pytest.mark.parametrize(
        ("state", "refusal"),
        [
            (SessionState.IDLE, "its turn has ended"),
            (SessionState.STOPPED, "it is stopped already"),
        ],
    )
    def test_a_work_item_it_cannot_stop_is_409(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        session: DbSession,
        person: User,
        project: Project,
        project_session: models.Session,
        state: SessionState,
        refusal: str,
    ) -> None:
        run = _work_item(container, session, project, project_session, state)
        sign_in(client, SUBJECT)

        response = client.post(f"/api/projects/ui/sessions/{run.id}/stop")

        assert response.status_code == 409
        assert response.get_json()["error"] == (
            f"Cannot stop Build the camp because {refusal}"
        )

    def test_a_session_with_no_work_item_is_409(
        self,
        client: FlaskClient,
        person: User,
        project_session: models.Session,
    ) -> None:
        sign_in(client, SUBJECT)

        response = client.post(f"/api/projects/ui/sessions/{project_session.id}/stop")

        assert response.status_code == 409

    def test_pilots_own_work_is_409(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        session: DbSession,
        person: User,
        project: Project,
        project_session: models.Session,
    ) -> None:
        job = _job(container, session, project, project_session, SessionState.RUNNING)
        sign_in(client, SUBJECT)

        response = client.post(f"/api/projects/ui/sessions/{job.id}/stop")

        assert response.status_code == 409
        assert response.get_json()["error"] == (
            "Cannot stop Setting up the project because it is Pilot's own work"
        )

    def test_a_caller_without_a_handle_is_409(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        session: DbSession,
        person: User,
        project: Project,
        project_session: models.Session,
    ) -> None:
        run = _work_item(
            container, session, project, project_session, SessionState.RUNNING
        )
        sign_in(client, "subject-newcomer")

        response = client.post(f"/api/projects/ui/sessions/{run.id}/stop")

        assert response.status_code == 409
        assert "you have not chosen your handle yet" in response.get_json()["error"]

    def test_an_unknown_session_is_404(self, client: FlaskClient, person: User) -> None:
        sign_in(client, SUBJECT)

        response = client.post(f"/api/projects/ui/sessions/{uuid.uuid4()}/stop")

        assert response.status_code == 404

    def test_without_the_editor_role_it_is_403(
        self, client: FlaskClient, project_session: models.Session
    ) -> None:
        response = client.post(
            "/api/projects/testing/auth/session", json={"subject": SUBJECT, "roles": []}
        )
        assert response.status_code == 201

        response = client.post(f"/api/projects/ui/sessions/{project_session.id}/stop")

        assert response.status_code == 403

    def test_without_a_token_it_is_unauthenticated(
        self, oidc_client: FlaskClient
    ) -> None:
        response = oidc_client.post(f"/api/projects/ui/sessions/{uuid.uuid4()}/stop")

        assert response.status_code == 401


class TestCloseSession:
    """`POST /api/projects/ui/sessions/<id>/close`: a stopped or failed work item, or
    one waiting on its documents, closed for good (DB 345 to 350, 651)."""

    @pytest.mark.parametrize("state", [SessionState.STOPPED, SessionState.FAILED])
    def test_it_closes_the_work_item_for_good_and_answers_its_status_as_it_stands(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        session: DbSession,
        person: User,
        project: Project,
        project_session: models.Session,
        state: SessionState,
    ) -> None:
        run = _work_item(container, session, project, project_session, state)
        sign_in(client, SUBJECT)

        response = client.post(f"/api/projects/ui/sessions/{run.id}/close")

        assert response.status_code == 200, response.get_json()
        body = response.get_json()
        assert (body["state"], body["note"]) == (state.value, None)
        item = session.get_one(Item, run.id, populate_existing=True)
        assert (item.done_cause_code, item.done_by_user_id) == ("cancelled", person.id)
        entry = next(
            entry
            for entry in client.get(
                f"/api/projects/ui/projects/{project.id}/timeline"
            ).get_json()["items"]
            if entry["id"] == str(run.id)
        )
        assert (
            entry["done"]["cause"],
            entry["done"]["by"]["handle"],
            entry["done"]["undo"],
        ) == ("cancelled", "ada", False)

    @pytest.mark.parametrize(
        ("state", "refusal"),
        [
            (SessionState.RUNNING, "it is running, and its Stop comes first"),
            (
                SessionState.HELD,
                "its start waits at the gate, and its Stop comes first",
            ),
            (SessionState.ENDED, "its session has ended"),
        ],
    )
    def test_a_work_item_neither_stopped_nor_failed_is_409(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        session: DbSession,
        person: User,
        project: Project,
        project_session: models.Session,
        state: SessionState,
        refusal: str,
    ) -> None:
        run = _work_item(container, session, project, project_session, state)
        sign_in(client, SUBJECT)

        response = client.post(f"/api/projects/ui/sessions/{run.id}/close")

        assert response.status_code == 409
        assert response.get_json()["error"] == (
            f"Cannot close Build the camp because {refusal}"
        )
        assert session.get_one(Item, run.id, populate_existing=True).done_at is None

    def test_one_closed_already_and_one_of_an_archived_project_are_409(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        session: DbSession,
        person: User,
        project: Project,
        project_session: models.Session,
    ) -> None:
        run = _work_item(
            container, session, project, project_session, SessionState.STOPPED
        )
        sign_in(client, SUBJECT)
        project.archived = True
        session.flush()

        archived = client.post(f"/api/projects/ui/sessions/{run.id}/close")

        project.archived = False
        session.flush()
        assert (
            client.post(f"/api/projects/ui/sessions/{run.id}/close").status_code == 200
        )
        again = client.post(f"/api/projects/ui/sessions/{run.id}/close")

        assert (archived.status_code, again.status_code) == (409, 409)
        assert archived.get_json()["error"] == (
            "Cannot close Build the camp because its project is archived"
        )
        assert again.get_json()["error"] == (
            "Cannot close Build the camp because it is closed for good"
        )

    def test_one_waiting_on_its_documents_is_closed_and_its_timeline_says_so(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        session: DbSession,
        person: User,
        project: Project,
        project_session: models.Session,
    ) -> None:
        """DB 345, 651: its turn ended, the latest of its conversation, a
        document of it open; its line offers the Close until it is taken."""
        run = _work_item(
            container, session, project, project_session, SessionState.IDLE
        )
        run.conversation_id = "conversation-camp"
        registered = (
            container.document_service()
            .register(project, run, "/work/Example/docs/camp.md")
            .item
        )
        container.record_service().work_done(run.id, datetime.now(UTC))
        session.flush()
        sign_in(client, SUBJECT)

        def line() -> dict[str, Any]:
            items = client.get(
                f"/api/projects/ui/projects/{project.id}/timeline"
            ).get_json()
            return next(entry for entry in items["items"] if entry["id"] == str(run.id))

        assert line()["work"]["waiting_on_documents"] is True

        response = client.post(f"/api/projects/ui/sessions/{run.id}/close")

        assert response.status_code == 200, response.get_json()
        body = response.get_json()
        assert (body["state"], body["waiting_on_documents"]) == ("idle", False)
        entry = line()
        assert (entry["done"]["cause"], entry["done"]["by"]["handle"]) == (
            "cancelled",
            "ada",
        )
        assert entry["work"]["waiting_on_documents"] is False
        assert session.get_one(Item, registered.id).done_at is None

    def test_one_done_with_no_document_open_is_409(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        session: DbSession,
        person: User,
        project: Project,
        project_session: models.Session,
    ) -> None:
        run = _work_item(
            container, session, project, project_session, SessionState.IDLE
        )
        run.conversation_id = "conversation-camp"
        container.record_service().work_done(run.id, datetime.now(UTC))
        session.flush()
        sign_in(client, SUBJECT)

        response = client.post(f"/api/projects/ui/sessions/{run.id}/close")

        assert response.status_code == 409
        assert response.get_json()["error"] == (
            "Cannot close Build the camp because no document of its conversation"
            " is open"
        )

    def test_a_session_with_no_work_item_is_409(
        self,
        client: FlaskClient,
        person: User,
        project_session: models.Session,
    ) -> None:
        sign_in(client, SUBJECT)

        response = client.post(f"/api/projects/ui/sessions/{project_session.id}/close")

        assert response.status_code == 409

    def test_pilots_own_work_is_409(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        session: DbSession,
        person: User,
        project: Project,
        project_session: models.Session,
    ) -> None:
        job = _job(container, session, project, project_session, SessionState.STOPPED)
        sign_in(client, SUBJECT)

        response = client.post(f"/api/projects/ui/sessions/{job.id}/close")

        assert response.status_code == 409
        assert response.get_json()["error"] == (
            "Cannot close Setting up the project because it is Pilot's own work"
        )

    def test_a_caller_without_a_handle_is_409(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        session: DbSession,
        person: User,
        project: Project,
        project_session: models.Session,
    ) -> None:
        run = _work_item(
            container, session, project, project_session, SessionState.STOPPED
        )
        sign_in(client, "subject-newcomer")

        response = client.post(f"/api/projects/ui/sessions/{run.id}/close")

        assert response.status_code == 409
        assert "you have not chosen your handle yet" in response.get_json()["error"]
        assert session.get_one(Item, run.id, populate_existing=True).done_at is None

    def test_an_unknown_session_is_404(self, client: FlaskClient, person: User) -> None:
        sign_in(client, SUBJECT)

        response = client.post(f"/api/projects/ui/sessions/{uuid.uuid4()}/close")

        assert response.status_code == 404

    def test_without_the_editor_role_it_is_403(
        self, client: FlaskClient, project_session: models.Session
    ) -> None:
        response = client.post(
            "/api/projects/testing/auth/session", json={"subject": SUBJECT, "roles": []}
        )
        assert response.status_code == 201

        response = client.post(f"/api/projects/ui/sessions/{project_session.id}/close")

        assert response.status_code == 403

    def test_without_a_token_it_is_unauthenticated(
        self, oidc_client: FlaskClient
    ) -> None:
        response = oidc_client.post(f"/api/projects/ui/sessions/{uuid.uuid4()}/close")

        assert response.status_code == 401
