"""The session routes: a work item's Resume (F67), and Retry on a job of
Pilot's own that failed or stopped."""

import uuid
from collections.abc import Iterator
from datetime import UTC, datetime

import pytest
from dependency_injector import providers
from flask.testing import FlaskClient
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.models import Item, ProgressStep, Project, Turn, User, Work
from app.models.reference import ProgressState, RecordKind, SessionState, WorkTrigger
from app.services.chat_close_service import ChatCloseService
from app.services.container import ServiceContainer
from app.services.environment_pool import EnvironmentPool
from app.services.environment_service import EnvironmentService
from app.services.relay_service import CONTINUE, RelayService
from app.services.session_record_service import SessionRecordService
from app.services.session_start_service import SessionStartService
from app.services.start_gate import WorkSlots
from app.services.turn_end_read_service import TurnEndReadService
from tests.api.sessions.support import (
    STEPS,
    SUBJECT,
    _in_pilots_own,
    _job,
    _work_item,
    sign_in,
)
from tests.support.environments import reported_environment
from tests.support.supervisor import Supervise


def _starts(
    container: ServiceContainer, supervise: Supervise, *, controller_configured: bool
) -> SessionStartService:
    """The session starts, on a supervisor of their own whose loops never run."""
    supervisor, _ = supervise(container)
    environments = EnvironmentService(
        container=container,
        stop_after_seconds=1800,
    )
    pool = EnvironmentPool(
        container=container,
        supervisor=supervisor,
        environment_service=environments,
        delete_after_seconds=604800,
    )
    slots = WorkSlots(work_max=3, project_max=3)
    container.turn_end_read_service.override(
        providers.Object(
            TurnEndReadService(
                container=container,
                supervisor=supervisor,
                session_streams=container.session_stream_service(),
            )
        )
    )
    return SessionStartService(
        container=container,
        supervisor=supervisor,
        session_streams=container.session_stream_service(),
        environment_service=environments,
        environment_pool=pool,
        relay_service=RelayService(
            container=container,
            supervisor=supervisor,
            session_streams=container.session_stream_service(),
            environment_service=environments,
            work_slots=slots,
            pilot_server=container.pilot_server(),
            chat_closes=ChatCloseService(
                container=container,
                supervisor=supervisor,
                session_streams=container.session_stream_service(),
                close_after_seconds=3300,
            ),
        ),
        controller_outage=container.controller_outage(),
        work_slots=slots,
        usage_halts=container.usage_halts(),
        pilot_server=container.pilot_server(),
        controller_configured=controller_configured,
        environment_store=container.environment_store(),
    )


@pytest.fixture
def starts(container: ServiceContainer, supervise: Supervise) -> Iterator[None]:
    """The routes' session starts with a controller configured."""
    container.session_start_service.override(
        providers.Object(_starts(container, supervise, controller_configured=True))
    )
    try:
        yield
    finally:
        container.session_start_service.reset_last_overriding()


@pytest.mark.usefixtures("starts")
class TestResumeSession:
    def test_it_resumes_the_work_item_through_the_gate(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        session: DbSession,
        records: SessionRecordService,
        person: User,
        project: Project,
        project_session: models.Session,
    ) -> None:
        run = _work_item(
            container, session, project, project_session, SessionState.STOPPED
        )
        _in_pilots_own(session, run).conversation_id = "conv-1"
        # The brief went out: its stream is recorded.
        records.append(
            run.id,
            RecordKind.CLAUDE,
            payload={"type": "system", "session_id": "conv-1"},
            turn_id=session.scalars(
                select(Turn.id).where(Turn.session_id == run.id)
            ).one(),
            raw_offset=64,
            controller_session="pilot-1",
        )
        session.flush()
        sign_in(client, SUBJECT)

        response = client.post(f"/api/projects/ui/sessions/{run.id}/resume")

        assert response.status_code == 200, response.get_json()
        body = response.get_json()
        assert (body["state"], body["held_reason"]) == ("starting", None)
        assert body["current_line"]["text"] == "Starting camp…"
        assert [
            turn.message
            for turn in session.scalars(
                select(Turn).where(Turn.session_id == run.id).order_by(Turn.seq)
            )
        ] == ["The brief", CONTINUE]

    def test_the_resumed_work_item_keeps_its_steps(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        session: DbSession,
        person: User,
        project: Project,
        project_session: models.Session,
    ) -> None:
        """F145.1: Stop then Resume keeps the list (F26.7)."""
        run = _in_pilots_own(
            session,
            _work_item(
                container, session, project, project_session, SessionState.STOPPED
            ),
        )
        started = datetime.now(UTC)
        session.add_all(
            [
                ProgressStep(
                    work_id=run.id,
                    code="test",
                    label="Test",
                    position=1,
                    state_code=ProgressState.ACTIVE,
                    started_at=started,
                ),
                ProgressStep(
                    work_id=run.id,
                    code="docs",
                    label="Docs",
                    position=2,
                    state_code=ProgressState.PENDING,
                ),
            ]
        )
        session.flush()
        sign_in(client, SUBJECT)

        response = client.post(f"/api/projects/ui/sessions/{run.id}/resume")

        assert response.status_code == 200, response.get_json()
        assert response.get_json()["progress"] == STEPS

    def test_in_a_paused_project_it_answers_the_work_item_held(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        session: DbSession,
        person: User,
        project: Project,
        project_session: models.Session,
    ) -> None:
        run = _in_pilots_own(
            session,
            _work_item(
                container, session, project, project_session, SessionState.FAILED
            ),
        )
        project.paused = True
        session.flush()
        sign_in(client, SUBJECT)

        response = client.post(f"/api/projects/ui/sessions/{run.id}/resume")

        assert response.status_code == 200
        body = response.get_json()
        assert (body["state"], body["held_reason"], body["error"]) == (
            "held",
            "paused",
            None,
        )

    def test_a_work_item_placed_in_an_environment_by_name_resumes_there(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        session: DbSession,
        person: User,
        project: Project,
        project_session: models.Session,
    ) -> None:
        # F86.9: no repository, in an environment Pilot did not create; the
        # record's store is one Pilot created.
        environment = reported_environment(session, started=False)
        project_session.environment_id = environment.id
        run = _work_item(
            container, session, project, project_session, SessionState.STOPPED
        )
        assert session.get_one(Work, run.id).repo is None
        assert environment.server_created_at is None
        sign_in(client, SUBJECT)

        response = client.post(f"/api/projects/ui/sessions/{run.id}/resume")

        assert response.status_code == 200, response.get_json()
        body = response.get_json()
        assert (body["state"], body["held_reason"]) == ("starting", None)
        assert body["current_line"]["text"] == f"Starting {environment.name}…"
        assert run.environment_id == environment.id

    def test_a_work_item_it_cannot_resume_is_409(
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

        response = client.post(f"/api/projects/ui/sessions/{run.id}/resume")

        assert response.status_code == 409
        assert response.get_json()["error"] == (
            "Cannot resume Build the camp because it is running"
        )

    def test_a_work_item_closed_for_good_is_409_saying_so(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        session: DbSession,
        person: User,
        project: Project,
        project_session: models.Session,
    ) -> None:
        """A second browser still showing the stopped row's Resume: the
        server refuses it (DB 347)."""
        run = _work_item(
            container, session, project, project_session, SessionState.STOPPED
        )
        sign_in(client, SUBJECT)
        assert (
            client.post(f"/api/projects/ui/sessions/{run.id}/close").status_code == 200
        )

        response = client.post(f"/api/projects/ui/sessions/{run.id}/resume")

        assert response.status_code == 409
        assert response.get_json()["error"] == (
            "Cannot resume Build the camp because it is closed for good"
        )
        run = session.get_one(models.Session, run.id, populate_existing=True)
        assert (run.state_code, run.turns) == (SessionState.STOPPED, 1)

    def test_pilots_own_work_is_409(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        session: DbSession,
        person: User,
        project: Project,
        project_session: models.Session,
    ) -> None:
        job = _job(container, session, project, project_session, SessionState.FAILED)
        sign_in(client, SUBJECT)

        response = client.post(f"/api/projects/ui/sessions/{job.id}/resume")

        assert response.status_code == 409
        assert response.get_json()["error"] == (
            "Cannot resume Setting up the project because it is Pilot's own work"
        )

    def test_an_unknown_session_is_404(self, client: FlaskClient, person: User) -> None:
        sign_in(client, SUBJECT)

        response = client.post(f"/api/projects/ui/sessions/{uuid.uuid4()}/resume")

        assert response.status_code == 404

    def test_without_the_editor_role_it_is_403(
        self, client: FlaskClient, project_session: models.Session
    ) -> None:
        response = client.post(
            "/api/projects/testing/auth/session", json={"subject": SUBJECT, "roles": []}
        )
        assert response.status_code == 201

        response = client.post(f"/api/projects/ui/sessions/{project_session.id}/resume")

        assert response.status_code == 403

    def test_without_a_token_it_is_unauthenticated(
        self, oidc_client: FlaskClient
    ) -> None:
        response = oidc_client.post(f"/api/projects/ui/sessions/{uuid.uuid4()}/resume")

        assert response.status_code == 401


@pytest.mark.usefixtures("starts")
class TestRetrySession:
    def test_it_retries_the_failed_job_and_answers_its_line_retried(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        session: DbSession,
        person: User,
        project: Project,
        project_session: models.Session,
    ) -> None:
        """The new job, held behind another job of its project, is at the
        project's next place; the line answered names it. The pause holds no
        setup (D083)."""
        job = _job(container, session, project, project_session, SessionState.FAILED)
        ahead = models.Session(
            project_id=project.id,
            kind_code="job",
            cwd="/work/PilotProjects",
            token_hash=uuid.uuid4().hex,
            state_code=SessionState.RUNNING,
        )
        session.add(ahead)
        session.flush()
        container.record_service().place_work(
            project, ahead, "Deciding what is next", trigger=WorkTrigger.ITEM_DONE
        )
        sign_in(client, SUBJECT)

        response = client.post(f"/api/projects/ui/sessions/{job.id}/retry")

        assert response.status_code == 200, response.get_json()
        body = response.get_json()
        retry = session.get_one(models.Work, job.id).retried_by_id
        assert retry is not None
        assert (body["state"], body["pilots_own"], body["retried"]["id"]) == (
            "failed",
            True,
            str(retry),
        )
        assert datetime.fromisoformat(body["retried"]["at"]) == (
            session.get_one(models.Session, retry).created_at
        )
        assert session.get_one(models.Session, retry).state_code is SessionState.HELD
        assert session.get_one(models.Item, retry).title == "Setting up the project"
        retried = session.get_one(models.Item, job.id, populate_existing=True)
        assert (
            retried.done_at,
            retried.done_cause_code,
            retried.done_by_user_id,
        ) == (
            session.get_one(models.Session, retry).created_at,
            "cancelled",
            person.id,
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
        job = _job(container, session, project, project_session, SessionState.FAILED)
        sign_in(client, "subject-newcomer")

        response = client.post(f"/api/projects/ui/sessions/{job.id}/retry")

        assert response.status_code == 409
        assert "you have not chosen your handle yet" in response.get_json()["error"]
        assert session.get_one(models.Work, job.id).retried_by_id is None
        assert session.get_one(Item, job.id, populate_existing=True).done_at is None

    @pytest.mark.parametrize(
        ("state", "refusal"),
        [
            (SessionState.RUNNING, "it is running"),
            (SessionState.IDLE, "its turn has ended"),
        ],
    )
    def test_a_job_it_cannot_retry_is_409(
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
        job = _job(container, session, project, project_session, state)
        sign_in(client, SUBJECT)

        response = client.post(f"/api/projects/ui/sessions/{job.id}/retry")

        assert response.status_code == 409
        assert response.get_json()["error"] == (
            f"Cannot retry Setting up the project because {refusal}"
        )

    def test_a_workers_run_is_409(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        session: DbSession,
        person: User,
        project: Project,
        project_session: models.Session,
    ) -> None:
        run = _work_item(
            container, session, project, project_session, SessionState.FAILED
        )
        sign_in(client, SUBJECT)

        response = client.post(f"/api/projects/ui/sessions/{run.id}/retry")

        assert response.status_code == 409
        assert response.get_json()["error"] == (
            "Cannot retry Build the camp because it is a worker's run, which Resume"
            " carries on"
        )

    def test_an_unknown_session_is_404(self, client: FlaskClient, person: User) -> None:
        sign_in(client, SUBJECT)

        response = client.post(f"/api/projects/ui/sessions/{uuid.uuid4()}/retry")

        assert response.status_code == 404

    def test_without_the_editor_role_it_is_403(
        self, client: FlaskClient, project_session: models.Session
    ) -> None:
        response = client.post(
            "/api/projects/testing/auth/session", json={"subject": SUBJECT, "roles": []}
        )
        assert response.status_code == 201

        response = client.post(f"/api/projects/ui/sessions/{project_session.id}/retry")

        assert response.status_code == 403

    def test_without_a_token_it_is_unauthenticated(
        self, oidc_client: FlaskClient
    ) -> None:
        response = oidc_client.post(f"/api/projects/ui/sessions/{uuid.uuid4()}/retry")

        assert response.status_code == 401
