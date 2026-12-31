"""The helpers the turn-end read's tests share."""

import uuid
from datetime import UTC, datetime

from dependency_injector import providers
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.models import Document, Environment, Item, Project, Turn, Work
from app.models.reference import RecordKind, SessionState, TurnCause, WorkTrigger
from app.services.container import ServiceContainer
from app.services.session_record_service import SessionRecordService, read_records
from app.services.supervisor import LoopHandle
from app.services.turn_end_read_service import READ_FAILED, READ_JOB, TurnEndReadService
from app.utils.lifecycle_coordinator import LifecycleCoordinator
from tests.support.environments import environment_rows
from tests.support.fake_controller import ServedFakeController
from tests.support.starts import configured_starts
from tests.support.supervisor import Supervise

ENV = "env-a"


PATH = "/work/Example/docs/refinement.md"


OTHER = "/work/Example/docs/survey.md"


TEXT = "# Two sites for the camp\n\nThe lake or the hill.\n\n```question id=Q1\n```\n"


SURVEY = "# The survey\n\nNine of ten want the lake.\n"


LAST_WORDS = "Registered the refinement; ending the turn."


WAIT = 0.2


"""The tests' wait on a read the controller refuses for a reason of its own."""


def _service(
    container: ServiceContainer, supervise: Supervise, *, wait: float = WAIT
) -> tuple[TurnEndReadService, LifecycleCoordinator]:
    """The reads on a supervisor of their own, the container's start the
    one the job after a run's turn starts through, its loops never run; a
    read the controller refuses for a reason of its own made again for
    `wait`."""
    supervisor, coordinator = supervise(container)
    container.session_start_service.override(
        providers.Object(configured_starts(container, supervise))
    )
    reads = TurnEndReadService(
        container=container,
        supervisor=supervisor,
        session_streams=container.session_stream_service(),
        refusal_wait_seconds=wait,
        refusal_retry_seconds=0.01,
    )
    return reads, coordinator


def _run(
    db: DbSession, container: ServiceContainer, project: Project
) -> models.Session:
    """A work item's Session running in the environment, as its start leaves
    it, its environment's row with it."""
    if db.get(Environment, ENV) is None:
        db.add_all(environment_rows(ENV, "Env-A", last_state="running"))
    run = models.Session(
        project_id=project.id,
        environment_id=ENV,
        kind_code="work",
        cwd="/work/Example",
        token_hash=uuid.uuid4().hex,
        state_code=SessionState.RUNNING,
    )
    db.add(run)
    db.flush()
    container.record_service().place_work(
        project, run, "Refining the camp", repo="example/Example"
    )
    return run


def _register(
    container: ServiceContainer,
    project: Project,
    run: models.Session,
    path: str = PATH,
) -> Item:
    return container.document_service().register(project, run, path).item


def _end(db: DbSession, container: ServiceContainer, run: models.Session) -> None:
    """The run's turn ended well, as the relay ends it: its `result` record,
    the Session idle, its work item done (decision 44)."""
    now = datetime.now(UTC)
    turn = Turn(
        session_id=run.id,
        seq=1,
        message="Refine the camp.",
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
        payload={"type": "result", "subtype": "success", "result": LAST_WORDS},
        turn_id=turn.id,
        raw_offset=1,
        controller_session="camp-1",
    )
    run.state_code = SessionState.IDLE
    container.record_service().work_done(run.id, now)
    db.flush()


def _read(reads: TurnEndReadService, run_id: uuid.UUID) -> None:
    """The read's run, as its loop calls it."""
    reads.read(run_id, LoopHandle(f"{READ_JOB}:{run_id}"))


def _document(db: DbSession, item: Item) -> Document:
    return db.get_one(Document, item.id, populate_existing=True)


def _servers(db: DbSession, run_id: uuid.UUID) -> list[tuple[int | None, object]]:
    """The Session's `server` records: each one's Turn and payload."""
    return [
        (stored.turn, stored.record.payload)
        for stored in read_records(db, run_id, kind=RecordKind.SERVER, limit=100)
    ]


def _jobs_after(db: DbSession, run: models.Session) -> list[str]:
    """The titles of the jobs placed after the run's turn (design 3 D2)."""
    return list(
        db.scalars(
            select(Item.title)
            .join(Work, Work.id == Item.id)
            .where(
                Work.trigger_code == WorkTrigger.WORKER_TURN_ENDED,
                Work.trigger_item_id == run.id,
            )
        )
    )


def _pass_ends(db: DbSession, container: ServiceContainer, job: Item) -> None:
    """The job `job`, the pass after a run's turn, ended well: its work item
    done and its end's hook run."""
    container.record_service().work_done(job.id, datetime.now(UTC))
    container.clarification_service().pass_ended(db.get_one(models.Session, job.id))


def _job_after(db: DbSession, run: models.Session) -> Item:
    """The job placed after the run's turn."""
    return db.scalars(
        select(Item)
        .join(Work, Work.id == Item.id)
        .where(
            Work.trigger_code == WorkTrigger.WORKER_TURN_ENDED,
            Work.trigger_item_id == run.id,
        )
    ).one()


def _place(item: Item, path: str) -> str:
    """A registered document's place, as a title names it (DB Item sample)."""
    return f"{path.rsplit('/', 1)[0]}/{item.seq}"


def _file_reads(fake: ServedFakeController) -> list[str]:
    return [
        call for call in fake.calls if call.startswith(f"GET /environments/{ENV}/file")
    ]


def _failed(item: Item, path: str, reason: str) -> dict[str, str]:
    return {"type": READ_FAILED, "item": str(item.id), "path": path, "reason": reason}
