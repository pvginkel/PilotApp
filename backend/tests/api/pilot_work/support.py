"""The helpers the pilot-work routes' tests share."""

from sqlalchemy.orm import Session as DbSession

from app import models
from app.models import Environment, Project
from app.models.reference import SessionState
from app.services.container import ServiceContainer
from app.services.pilot_server import token_hash

DOCUMENTS = "/tools/pilot-work/documents"


ATTACHMENTS = "/tools/pilot-work/attachments"


PROGRESS = "/tools/pilot-work/progress"


STEP_TIMINGS = "/tools/pilot-work/step-timings"


DEBRIEF = "/tools/pilot-work/debrief"


TOKEN = "worker-token"


def _bearer(token: str = TOKEN) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _session(
    session: DbSession,
    container: ServiceContainer,
    project: Project,
    environment: Environment,
    kind: str = "work",
    state: SessionState = SessionState.RUNNING,
) -> models.Session:
    """A Session of `kind` whose bearer is `TOKEN`, running unless `state`
    says otherwise; a work one with its Work."""
    run = models.Session(
        project_id=project.id,
        environment_id=environment.id,
        kind_code=kind,
        cwd="/work/Example",
        token_hash=token_hash(TOKEN),
        state_code=state,
    )
    session.add(run)
    session.flush()
    if kind == "work":
        container.record_service().place_work(project, run, "Refining the camp")
    return run


_PUBLISHED = {
    "steps": [
        {"code": "P1.code", "label": "P1 · the client", "state": "done"},
        {"code": "P1.review", "label": "P1 · review", "state": "active"},
        {"code": "test", "label": "Test"},
    ]
}


_WHY = "The reviewer found the migration's downgrade left the column"
