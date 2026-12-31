"""The helpers the pilot-work service's tests share."""

import uuid
from datetime import UTC, datetime
from typing import Any

from flask import Flask
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.database import scoped_session
from app.models import (
    Effect,
    Environment,
    ProgressStep,
    Project,
    StepKind,
    StepTiming,
    Turn,
    User,
)
from app.models.reference import (
    EffectKind,
    ProgressState,
    SessionState,
    TurnCause,
    UserKind,
)
from app.schemas.pilot_work import ProgressStepRequestSchema
from app.services.container import ServiceContainer
from app.services.pilot_server import token_hash
from app.services.pilot_work_service import Worker
from app.services.session_record_service import read_records
from tests.support.environments import environment_rows

TOKEN = "worker-token"


PATH = "/work/Example/docs/refinement.md"


TEXT = "Two options for the camp.\n\n```question id=Q1\n```\n"


ENVIRONMENT_ID = "example-env-1"


"""The environment of a committed run (`_committed_run`)."""


def _session(
    session: DbSession,
    container: ServiceContainer,
    project: Project,
    environment: Environment,
    kind: str = "work",
    token: str = TOKEN,
    state: SessionState = SessionState.RUNNING,
) -> models.Session:
    """A Session of `kind` whose bearer is `token`, running unless `state`
    says otherwise; a work one with its Work."""
    run = models.Session(
        project_id=project.id,
        environment_id=environment.id,
        kind_code=kind,
        cwd="/work/Example",
        token_hash=token_hash(token),
        state_code=state,
    )
    session.add(run)
    session.flush()
    if kind == "work":
        container.record_service().place_work(
            project, run, "Refining the camp", repo="example/Example"
        )
    return run


def _worker(run: models.Session) -> Worker:
    assert run.environment_id is not None
    return Worker(run.id, run.project_id, run.environment_id, run.id)


def _committed_run(app: Flask) -> tuple[uuid.UUID, uuid.UUID]:
    """A draft project and a running work Session of it in `ENVIRONMENT_ID`,
    committed: their ids."""
    with scoped_session(app.container) as db_session:
        person = User(
            kind_code=UserKind.PERSON,
            subject="subject-ada",
            handle="ada",
            name="Ada Example",
            avatar_slot=1,
        )
        db_session.add(person)
        db_session.flush()
        project = Project(created_by_user_id=person.id)
        db_session.add(project)
        db_session.add_all(environment_rows(ENVIRONMENT_ID, "Example-1"))
        db_session.flush()
        run = models.Session(
            project_id=project.id,
            environment_id=ENVIRONMENT_ID,
            kind_code="work",
            cwd="/work/Example",
            token_hash=token_hash(TOKEN),
            state_code=SessionState.RUNNING,
        )
        db_session.add(run)
        db_session.flush()
        return project.id, run.id


def _turn_in_flight(session: DbSession, run: models.Session) -> Turn:
    """The worker's turn, its brief sent and not ended."""
    turn = Turn(
        session_id=run.id,
        seq=1,
        message="Refine the camp.",
        started_at=datetime.now(UTC),
        cause_code=TurnCause.BRIEF,
    )
    session.add(turn)
    session.flush()
    return turn


def _effect_records(session: DbSession, run: models.Session) -> list[Any]:
    """The payloads of the Session's records, every one an effect's here."""
    return [
        stored.record.payload for stored in read_records(session, run.id, limit=100)
    ]


def _effects(session: DbSession) -> list[tuple[int, int, EffectKind, uuid.UUID | None]]:
    return [
        (effect.turn_id, effect.record_id, effect.kind_code, effect.item_id)
        for effect in session.scalars(select(Effect).order_by(Effect.id))
    ]


PENDING, ACTIVE, DONE = ProgressState.PENDING, ProgressState.ACTIVE, ProgressState.DONE


EARLIER = datetime(2026, 11, 1, 9, 30, tzinfo=UTC)


"""A stamp a test writes before its call, which the call keeps or replaces."""


WHY = "The reviewer found the migration's downgrade left the column"


def _step(
    code: str,
    label: str | None = None,
    state: ProgressState | None = None,
    why: str | None = None,
    *,
    kind: str | None = None,
    duration: int | None = None,
    marked: bool | None = None,
    conversations: list[str] | None = None,
) -> ProgressStepRequestSchema:
    return ProgressStepRequestSchema(
        code=code,
        label=label or code,
        state=state,
        why=why,
        kind=kind,
        duration=duration,
        marked=marked,
        conversations=conversations,
    )


def _listed(steps: list[ProgressStep]) -> list[tuple[str, str, int, ProgressState]]:
    return [(step.code, step.label, step.position, step.state_code) for step in steps]


def _stored(session: DbSession, run: models.Session) -> list[ProgressStep]:
    return list(
        session.scalars(
            select(ProgressStep)
            .where(ProgressStep.work_id == run.id)
            .order_by(ProgressStep.position)
        )
    )


class _Clock:
    """The server's clock around a call: a stamp it wrote lies between."""

    def __enter__(self) -> "_Clock":
        self.before = datetime.now(UTC)
        return self

    def __exit__(self, *_: object) -> None:
        self.after = datetime.now(UTC)

    def stamped(self, at: datetime | None) -> bool:
        return at is not None and self.before <= at <= self.after


CODE_WRITER, REVIEW = "code-writer", "review"


"""Two kinds a run gives its steps, invented."""


THREAD, OTHER_THREAD, THIRD_THREAD = (
    "6f1d2c9e-0b7a-4e58-9a31-5c8e2f4d7b06",
    "b2a47c10-93de-4f6b-8c05-1e7d9a3f6c42",
    "0d5e8b73-41fa-4c29-b6e8-7a2c9f105d3b",
)


"""Claude Code session ids of three conversations, invented."""


def _kinds(session: DbSession) -> list[tuple[str, str]]:
    return [
        (kind.code, kind.name)
        for kind in session.scalars(select(StepKind).order_by(StepKind.code))
    ]


def _timings(session: DbSession, run: models.Session) -> list[StepTiming]:
    return list(
        session.scalars(
            select(StepTiming)
            .where(StepTiming.work_id == run.id)
            .order_by(StepTiming.id)
            .execution_options(populate_existing=True)
        )
    )


def _committed_work(app: Flask) -> Worker:
    """A running work Session of a draft project and its Work, committed: its
    worker."""
    project_id, run_id = _committed_run(app)
    with scoped_session(app.container) as db_session:
        app.container.record_service().place_work(
            db_session.get_one(Project, project_id),
            db_session.get_one(models.Session, run_id),
            "Refining the camp",
            repo="example/Example",
        )
    return Worker(run_id, project_id, ENVIRONMENT_ID, run_id)
