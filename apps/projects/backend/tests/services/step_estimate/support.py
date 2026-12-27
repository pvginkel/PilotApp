"""The helpers the step estimate's tests share."""

import itertools
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy.orm import Session as DbSession

from app import models
from app.models import (
    Environment,
    Item,
    ProgressStep,
    Project,
    StepKind,
    StepTiming,
    Turn,
    Work,
)
from app.models.reference import ProgressState, SessionState, TurnCause
from app.services.step_estimate import WorkEstimate, work_estimates

NOW = datetime(2026, 11, 19, 12, 0, tzinfo=UTC)


REPO = "example/Example"


OTHER_REPO = "example/Other"


MINUTE = 60


_numbers = itertools.count(1)


def _ago(minutes: float) -> datetime:
    return NOW - timedelta(minutes=minutes)


def _run(
    db: DbSession,
    project: Project,
    creator: models.Session,
    *,
    repo: str | None = REPO,
    environment: Environment | None = None,
    state: SessionState = SessionState.RUNNING,
    began: float = 240,
    turn: float = 240,
    conversation: str | None = None,
) -> uuid.UUID:
    """A worker's run of `project`, placed in `repo`, on `conversation`,
    whose Session and its first turn began `began` minutes ago and its
    running turn `turn` minutes ago; its id."""
    work_id = uuid.uuid4()
    db.add_all(
        [
            Item(
                id=work_id,
                project_id=project.id,
                seq=1000 + next(_numbers),
                kind_code="work",
                title="Fixing the client for v4",
                created_by_session_id=creator.id,
            ),
            models.Session(
                id=work_id,
                project_id=project.id,
                environment_id=environment.id if environment else None,
                kind_code="work",
                cwd="/work/Example",
                token_hash=uuid.uuid4().hex * 2,
                state_code=state,
                conversation_id=conversation,
                started_at=_ago(began),
                turn_started_at=_ago(turn),
            ),
        ]
    )
    db.flush()
    db.add(
        Turn(
            session_id=work_id,
            seq=1,
            message="Fix the client for v4.",
            started_at=_ago(began),
            cause_code=TurnCause.BRIEF,
        )
    )
    db.add(
        Work(
            id=work_id,
            project_id=project.id,
            session_kind_code="work",
            autopilot=False,
            repo=repo,
        )
    )
    db.flush()
    return work_id


@dataclass(frozen=True)
class _Step:
    """A step of a list: `began` and `ended` in minutes before now."""

    kind: str | None
    state: ProgressState
    listed: bool | None = None
    began: float | None = None
    ended: float | None = None
    marked: bool | None = None


def _pending(kind: str | None) -> _Step:
    return _Step(kind, ProgressState.PENDING)


def _active(
    kind: str | None,
    ran: float,
    *,
    listed: bool | None = True,
    marked: bool | None = None,
) -> _Step:
    return _Step(kind, ProgressState.ACTIVE, listed, ran, marked=marked)


def _done(
    kind: str | None,
    began: float,
    *,
    listed: bool | None = True,
    marked: bool | None = None,
) -> _Step:
    return _Step(kind, ProgressState.DONE, listed, began, began - 1, marked)


def _kinds(db: DbSession, kinds: set[str]) -> None:
    for kind in kinds:
        if db.get(StepKind, kind) is None:
            db.add(StepKind(code=kind, name=kind))
    db.flush()


def _list(db: DbSession, work_id: uuid.UUID, steps: Sequence[_Step]) -> None:
    """`steps` as the Work's list, in order."""
    _kinds(db, {step.kind for step in steps if step.kind is not None})
    db.add_all(
        ProgressStep(
            work_id=work_id,
            code=f"step-{position}",
            label=f"Step {position}",
            position=position,
            state_code=step.state,
            started_at=None if step.began is None else _ago(step.began),
            ended_at=None if step.ended is None else _ago(step.ended),
            kind_code=step.kind,
            listed_ahead=step.listed,
            marked=step.marked,
        )
        for position, step in enumerate(steps, start=1)
    )
    db.flush()


def _timed(
    db: DbSession,
    work_id: uuid.UUID,
    kind: str,
    minutes: Sequence[float],
    *,
    listed: bool | None = True,
    repo: str | None = REPO,
    age: float = 1,
) -> None:
    """Timings of `kind` on the Work, one per figure of `minutes`: the first
    ended `age` days ago and each next a day before the one before it."""
    _kinds(db, {kind})
    db.add_all(
        StepTiming(
            work_id=work_id,
            kind_code=kind,
            ended_at=NOW - timedelta(days=age + older),
            duration=round(each * MINUTE),
            listed_ahead=listed,
            code=f"timed-{next(_numbers)}",
            repo=repo,
        )
        for older, each in enumerate(minutes)
    )
    db.flush()


def _timed_at(
    db: DbSession,
    work_id: uuid.UUID,
    kind: str,
    minutes: Sequence[float],
    *,
    ended: float,
    listed: bool | None = True,
    repo: str | None = REPO,
) -> None:
    """Timings of `kind` on the Work, one per figure of `minutes`, every one
    ended `ended` minutes ago."""
    _kinds(db, {kind})
    db.add_all(
        StepTiming(
            work_id=work_id,
            kind_code=kind,
            ended_at=_ago(ended),
            duration=round(each * MINUTE),
            listed_ahead=listed,
            code=f"timed-{next(_numbers)}",
            repo=repo,
        )
        for each in minutes
    )
    db.flush()


def _estimates(
    db: DbSession,
    work_ids: Sequence[uuid.UUID],
    *,
    window: int = 20,
    running: int = 60,
    slow_factor: float = 1.6,
) -> dict[uuid.UUID, WorkEstimate]:
    return work_estimates(
        db,
        work_ids,
        now=NOW,
        window=window,
        running=running,
        slow_factor=slow_factor,
    )


def _minutes(estimate: WorkEstimate) -> float:
    assert estimate.seconds is not None
    return estimate.seconds / MINUTE


def _list_again(db: DbSession, work_id: uuid.UUID, steps: Sequence[_Step]) -> None:
    """`steps` in place of the Work's list."""
    for step in db.query(ProgressStep).filter_by(work_id=work_id):
        db.delete(step)
    db.flush()
    _list(db, work_id, steps)
