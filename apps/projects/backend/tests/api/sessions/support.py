"""The helpers the session routes' tests share."""

from datetime import UTC, datetime

from flask.testing import FlaskClient
from sqlalchemy.orm import Session as DbSession

from app import models
from app.models import Environment, Project, Turn
from app.models.reference import EnvironmentUse, SessionState, TurnCause, WorkTrigger
from app.services.container import ServiceContainer
from app.utils.after_commit import clear_after_commit_callbacks

SUBJECT = "subject-ada"


STEPS = [
    {"code": "test", "label": "Test", "state": "active", "why": None},
    {"code": "docs", "label": "Docs", "state": "pending", "why": None},
]


"""A work item's list of steps, as its status carries it."""


def sign_in(client: FlaskClient, subject: str) -> None:
    response = client.post(
        "/api/projects/testing/auth/session",
        json={"subject": subject, "roles": ["editor"]},
    )
    assert response.status_code == 201, response.get_json()


def _work_item(
    container: ServiceContainer,
    session: DbSession,
    project: Project,
    run: models.Session,
    state: SessionState,
) -> models.Session:
    """`run` placed as a work item, in `state`, its brief's turn ended
    unless it runs."""
    container.record_service().place_work(project, run, "Build the camp")
    now = datetime.now(UTC)
    session.add(
        Turn(
            session_id=run.id,
            seq=1,
            message="The brief",
            started_at=now,
            ended_at=None if state == SessionState.RUNNING else now,
            cause_code=TurnCause.BRIEF,
        )
    )
    run.state_code = state
    run.turns = 1
    session.flush()
    clear_after_commit_callbacks()
    return run


def _job(
    container: ServiceContainer,
    session: DbSession,
    project: Project,
    run: models.Session,
    state: SessionState,
) -> models.Session:
    """`run` placed as the setup, Pilot's own work item, in `state`, its
    brief's turn ended unless it runs."""
    run.kind_code = "job"
    session.flush()
    container.record_service().place_work(
        project, run, "Setting up the project", trigger=WorkTrigger.SETUP
    )
    now = datetime.now(UTC)
    session.add(
        Turn(
            session_id=run.id,
            seq=1,
            message="/plan",
            started_at=now,
            ended_at=None if state == SessionState.RUNNING else now,
            cause_code=TurnCause.BRIEF,
        )
    )
    run.state_code = state
    run.turns = 1
    session.flush()
    clear_after_commit_callbacks()
    return run


def _in_pilots_own(session: DbSession, run: models.Session) -> models.Session:
    """`run` moved to an environment of Pilot's own, named after its project."""
    own = Environment(
        id="example-example-own",
        name="camp",
        exempt=False,
        last_state="stopped",
        use_code=EnvironmentUse.POOL,
        server_created_at=datetime.now(UTC),
        repo="example/Example",
    )
    session.add(own)
    session.flush()
    run.environment_id = own.id
    session.flush()
    return run
