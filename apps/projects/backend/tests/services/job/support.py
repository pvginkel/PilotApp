"""The helpers the jobs' tests share."""

import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session as DbSession
from werkzeug.wrappers import Request, Response

from app import models
from app.database import scoped_session
from app.models import Hold, Item, Project, ProjectTransition, Turn, User, Work
from app.models.reference import (
    ProjectState,
    RecordKind,
    SessionState,
    TransitionKind,
    TurnCause,
    UserKind,
)
from app.services.container import ServiceContainer
from app.services.job_service import JobService
from app.services.session_record_service import SessionRecordService
from app.services.session_scope import STORE_REPO
from app.services.session_start_service import SessionStartService
from app.services.supervisor import LoopHandle
from tests.support.environments import store_environment
from tests.support.fake_controller import ServedFakeController

AT = datetime(2026, 10, 27, 9, 30, 15, tzinfo=UTC)


FOLDER = "/work/Projects/soup-club"


OPERATION = "create Soup club"


class _Sent(ServedFakeController):
    """The fake, keeping each send's message and each headless create's body;
    `during_create`, when set, run once, as a headless create is answered."""

    def __init__(self, keepalive_seconds: float) -> None:
        super().__init__(keepalive_seconds)
        self.sent: list[str] = []
        self.create_bodies: list[dict[str, Any]] = []
        self.during_create: Callable[[], None] | None = None

    def _send(self, request: Request, env_id: str, name: str) -> Response:
        self.sent.append((request.get_json(silent=True) or {}).get("message"))
        return super()._send(request, env_id, name)

    def _create_session(self, request: Request, env_id: str) -> Response:
        self.create_bodies.append(request.get_json(silent=True) or {})
        hook, self.during_create = self.during_create, None
        if hook is not None:
            hook()
        return super()._create_session(request, env_id)


def _ada(db: DbSession) -> User:
    """Ada, the person who created the project, who retries its jobs here."""
    return db.scalars(select(User).where(User.handle == "ada")).one()


def _jobs(container: ServiceContainer, starts: SessionStartService) -> JobService:
    service: JobService = container.job_service(session_start_service=starts)
    return service


def _setup(
    container: ServiceContainer,
    starts: SessionStartService,
    project: Project,
    at: datetime = AT,
) -> models.Session:
    """The setup placed, triggered at `at`; its Session."""
    work = _jobs(container, starts).setup(project, at, OPERATION)
    return container.db_session().get_one(models.Session, work.id)


def _brief(container: ServiceContainer, job: models.Session) -> Turn:
    """The job's one Turn, its brief."""
    (turn,) = container.db_session().scalars(
        select(Turn).where(Turn.session_id == job.id)
    )
    return turn


LATER = datetime(2026, 10, 27, 9, 35, 40, tzinfo=UTC)


"""A second trigger of the project's, after `AT`."""


PAUSED_AT = datetime(2026, 10, 27, 9, 0, 0, tzinfo=UTC)


RESUMED_AT = datetime(2026, 10, 27, 10, 15, 0, tzinfo=UTC)


def _transition(
    db: DbSession, project: Project, person: User, kind: TransitionKind, at: datetime
) -> None:
    """The project paused or resumed at `at`, as its transition writes it."""
    db.add(
        ProjectTransition(
            project_id=project.id, kind_code=kind, at=at, by_user_id=person.id
        )
    )
    project.paused = kind is TransitionKind.PAUSED
    db.flush()


def _read(db: DbSession, job: models.Session) -> models.Session:
    return db.get_one(models.Session, job.id, populate_existing=True)


def _release(starts: SessionStartService) -> None:
    """The release loop's run, as its loop calls it."""
    starts.release(LoopHandle("start:held"))


def _in(db: DbSession, job: models.Session, state: SessionState) -> None:
    job.state_code = state
    db.flush()


def _holds(db: DbSession, job: models.Session) -> list[Hold]:
    """The job's Holds, in the order written."""
    return list(
        db.scalars(select(Hold).where(Hold.session_id == job.id).order_by(Hold.id))
    )


def _committed_opened(container: ServiceContainer) -> uuid.UUID:
    """An open project with its opening, committed; its id."""
    with scoped_session(container) as db:
        store_environment(db)
        person = User(
            kind_code=UserKind.PERSON,
            subject="subject-ada",
            handle="ada",
            name="Ada Example",
            avatar_slot=1,
        )
        db.add(person)
        db.flush()
        project = Project(
            created_by_user_id=person.id,
            state_code=ProjectState.OPEN,
            slug="soup-club",
            name="Soup club",
        )
        db.add(project)
        db.flush()
        container.document_service().bear_opening(
            project, "Ada Example started this project", person, "Soup?"
        )
        return project.id


def _waiting_on_a_lock(container: ServiceContainer) -> bool:
    """Whether a connection to the test's database waits on a lock."""
    other = container.session_maker()()
    try:
        return bool(
            other.scalar(
                select(func.count())
                .select_from(text("pg_stat_activity"))
                .where(
                    text("datname = current_database()"),
                    text("wait_event_type = 'Lock'"),
                )
            )
        )
    finally:
        other.rollback()
        other.close()


WORKER_ENV = "example-soup-3f2a1c"


def _worker_run(
    db: DbSession, container: ServiceContainer, project: Project, files: int
) -> tuple[models.Session, list[Item]]:
    """A worker's run whose turn ended well, as the relay ends it, having
    registered `files` documents, each read and published: the Session and
    the documents' items in the order registered."""
    if db.get(models.Environment, WORKER_ENV) is None:
        db.add(models.Environment(id=WORKER_ENV, name="Soup-1", exempt=False))
    run = models.Session(
        project_id=project.id,
        environment_id=WORKER_ENV,
        kind_code="work",
        cwd="/work/Soup",
        controller_session="claude-7",
        token_hash=uuid.uuid4().hex,
        state_code=SessionState.RUNNING,
    )
    db.add(run)
    db.flush()
    container.record_service().place_work(
        project, run, "Fixing the stock", repo="example/Soup"
    )
    documents = container.document_service()
    items = [
        documents.register(project, run, f"/work/Soup/notes-{n}.md").item
        for n in range(files)
    ]
    now = datetime.now(UTC)
    turn = Turn(
        session_id=run.id,
        seq=1,
        message="Fix the stock.",
        started_at=now,
        cause_code=TurnCause.BRIEF,
    )
    turn.ended_at = now
    db.add(turn)
    db.flush()
    SessionRecordService(
        db,
        container.session_stream_service(),
        container.session_uses(),
    ).append(
        run.id,
        RecordKind.RESULT,
        payload={"type": "result", "subtype": "success", "result": "Done."},
        turn_id=turn.id,
        raw_offset=1,
        controller_session="claude-7",
    )
    run.state_code = SessionState.IDLE
    container.record_service().work_done(run.id, now)
    for item in items:
        documents.publish_read(
            db.get_one(models.Document, item.id), "# Notes\n\nLeek.\n", run.id
        )
    return run, items


def _after(
    container: ServiceContainer,
    starts: SessionStartService,
    project: Project,
    run: models.Session,
) -> models.Session | None:
    """The job after the run's turn placed; its Session, None when none is."""
    work = _jobs(container, starts).worker_turn_ended(project, run.id)
    return (
        None
        if work is None
        else container.db_session().get_one(models.Session, work.id)
    )


QUESTION = """---
title: When to taste
---

```question id=Q1
```
"""


def _pilots(
    db: DbSession, container: ServiceContainer, project: Project
) -> models.Document:
    """A question the project's chat added, a session of Pilot's own."""
    chat = models.Session(
        project_id=project.id,
        kind_code="chat",
        cwd=STORE_REPO,
        token_hash=uuid.uuid4().hex,
        state_code=SessionState.RUNNING,
    )
    db.add(chat)
    db.flush()
    item = container.document_service().bear_item(
        project, "question", "When to taste", chat, QUESTION
    )
    return db.get_one(models.Document, item.id)


def _item_done(
    db: DbSession, container: ServiceContainer, project: Project, person: User
) -> models.Session:
    """The job after the person's close of a question of Pilot's own,
    placed now (`placing`): one of no setup, which the pause holds."""
    return _closed(container, _pilots(db, container, project), person)


def _closed(
    container: ServiceContainer, document: models.Document, person: User
) -> models.Session:
    """The person's answer to the question, its close, in the app; the job
    it placed."""
    container.record_service().answer(document, "Q1", person, "Now")
    db = container.db_session()
    work = db.scalars(
        select(Work)
        .join(Item, Item.id == Work.id)
        .where(Work.trigger_item_id == document.id)
        .order_by(Item.seq.desc())
        .limit(1)
    ).one()
    return db.get_one(models.Session, work.id)


def _ended(
    db: DbSession,
    container: ServiceContainer,
    job: models.Session,
    state: SessionState = SessionState.FAILED,
    stopped_by: User | None = None,
) -> models.Session:
    """The job's turn ended under it, `failed` or `stopped`, by `stopped_by`
    or no one, its work item left open."""
    ended = datetime.now(UTC)
    _brief(container, job).ended_at = ended
    job.turn_ended_at = ended
    job.state_code = state
    if state is SessionState.STOPPED:
        job.stopped_at = ended
        job.stopped_by_user_id = None if stopped_by is None else stopped_by.id
    else:
        job.error = "API error"
    db.flush()
    return job


def _retry(
    container: ServiceContainer, starts: SessionStartService, job: models.Session
) -> models.Session:
    """A person's Retry of the job; the new job's Session."""
    work = _jobs(container, starts).retry(job.id, _ada(container.db_session()))
    return container.db_session().get_one(models.Session, work.id)
