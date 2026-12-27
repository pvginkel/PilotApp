"""The helpers the work model's tests share."""

import uuid

from sqlalchemy.orm import Session as DbSession

from app.models import Environment, Item, Project, Session, Work
from app.models.reference import SessionState, WorkTrigger


def _run(
    project: Project,
    environment: Environment,
    run_id: uuid.UUID,
    kind_code: str = "work",
) -> Session:
    return Session(
        id=run_id,
        project_id=project.id,
        environment_id=environment.id,
        kind_code=kind_code,
        cwd="/work/Example",
        token_hash=uuid.uuid4().hex * 2,
        state_code=SessionState.STARTING,
    )


def _entry(project: Project, creator: Session, entry_id: uuid.UUID, seq: int) -> Item:
    return Item(
        id=entry_id,
        project_id=project.id,
        seq=seq,
        kind_code="work",
        title="Fixing the client for v4",
        created_by_session_id=creator.id,
    )


def _work(project: Project, work_id: uuid.UUID, **overrides: object) -> Work:
    values: dict[str, object] = {
        "id": work_id,
        "project_id": project.id,
        "session_kind_code": "work",
        "autopilot": False,
    }
    values.update(overrides)
    return Work(**values)


def _job(
    session: DbSession,
    project: Project,
    environment: Environment,
    creator: Session,
    seq: int,
    kind_code: str = "job",
) -> uuid.UUID:
    """A Work of `kind_code` in `project`, the setup when a job; its id."""
    work_id = uuid.uuid4()
    session.add_all(
        [
            _entry(project, creator, work_id, seq=seq),
            _run(project, environment, work_id, kind_code=kind_code),
        ]
    )
    session.flush()
    session.add(
        _work(
            project,
            work_id,
            session_kind_code=kind_code,
            trigger_code=WorkTrigger.SETUP if kind_code == "job" else None,
        )
    )
    session.flush()
    return work_id
