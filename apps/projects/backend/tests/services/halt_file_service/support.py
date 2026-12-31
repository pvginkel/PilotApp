"""The helpers the halt file's tests share."""

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy.orm import Session as DbSession

from app import models
from app.app_config import HaltSetting
from app.models import Environment, Project, UsageReading, User, WindowShare
from app.models.reference import ProjectState, SessionState, UsageWindow
from app.services.container import ServiceContainer
from app.services.halt_file_service import HALT_FILE, HALT_FILE_JOB, HaltFileService
from app.services.start_gate import WorkSlots
from app.services.supervisor import LoopHandle
from tests.support.environments import add_environment
from tests.support.fake_controller import ServedFakeController
from tests.support.supervisor import Supervise

ENV = "env-a"


COOPERATIVE = HaltSetting.COOPERATIVE_STOP


HALT_LOGGER = "app.services.halt_file_service"


def _service(
    container: ServiceContainer,
    supervise: Supervise,
    *,
    week: HaltSetting = COOPERATIVE,
    five_hour: HaltSetting = COOPERATIVE,
    slots: WorkSlots | None = None,
    tick: float = 0.05,
) -> tuple[HaltFileService, Supervise]:
    """The halt files on a supervisor of their own and a slot of their own,
    so that the session app's slot keeps no listener of a test's."""
    supervisor, coordinator = supervise(container, tick=tick)
    service = HaltFileService(
        container=container,
        supervisor=supervisor,
        usage_halts=container.usage_halts(),
        work_slots=WorkSlots(work_max=3, project_max=3) if slots is None else slots,
        week_halt=week,
        five_hour_halt=five_hour,
    )
    return service, coordinator


def _environment(
    db: DbSession,
    fake: ServedFakeController,
    env_id: str = ENV,
    *,
    requested: bool = False,
) -> Environment:
    """An environment the fake runs, its row with it; with `requested`, the
    halt file written there."""
    fake.add_environment(env_id, status="running")
    row = add_environment(db, env_id, env_id, last_state="running")
    if requested:
        fake.put_file(env_id, HALT_FILE, b"")
        row.halt_requested_at = datetime.now(UTC)
    db.add(row)
    db.flush()
    return row


def _project(db: DbSession, person: User, *, paused: bool = False) -> Project:
    project = Project(
        created_by_user_id=person.id,
        state_code=ProjectState.OPEN,
        slug=f"camp-{uuid.uuid4().hex[:8]}",
        paused=paused,
    )
    db.add(project)
    db.flush()
    return project


def _run(
    db: DbSession,
    project: Project,
    env_id: str = ENV,
    *,
    kind: str = "work",
    state: SessionState = SessionState.RUNNING,
) -> models.Session:
    """A Session of `kind` of the project in the environment, `state`."""
    run = models.Session(
        project_id=project.id,
        environment_id=env_id,
        kind_code=kind,
        cwd="/work/Example",
        token_hash=uuid.uuid4().hex,
        state_code=state,
    )
    db.add(run)
    db.flush()
    return run


def _usage(db: DbSession, *, week: float, five_hour: float = 0.1) -> None:
    """A fresh Usage Reading recorded now with these shares."""
    now = datetime.now(UTC)
    reading = UsageReading(taken_at=now, received_at=now, stale=False)
    db.add(reading)
    db.flush()
    db.add_all(
        WindowShare(
            reading_id=reading.id,
            window_code=window,
            share=share,
            resets_at=now + timedelta(hours=4),
        )
        for window, share in (
            (UsageWindow.SEVEN_DAY, week),
            (UsageWindow.FIVE_HOUR, five_hour),
        )
    )
    db.flush()


def _settle(halt_files: HaltFileService, env_id: str = ENV) -> None:
    """The environment's run, as its loop calls it."""
    halt_files.settle(env_id, LoopHandle(f"{HALT_FILE_JOB}:{env_id}"))


def _file(fake: ServedFakeController, env_id: str = ENV) -> bytes | None:
    return fake.environment(env_id).files.get(HALT_FILE)


def _requested(db: DbSession, env_id: str = ENV) -> datetime | None:
    return db.get_one(Environment, env_id, populate_existing=True).halt_requested_at
