"""The helpers the session start's tests share: those of a run's stop, Resume, nudge, continuation, pass and Holds."""

import json
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.app_config import HaltSetting
from app.models import (
    Block,
    ClarificationRun,
    Document,
    Environment,
    Hold,
    Item,
    PlanTask,
    Project,
    ProjectTransition,
    Turn,
    User,
    Work,
    WriterQuestion,
)
from app.models.reference import (
    EnvironmentUse,
    HoldKind,
    RecordKind,
    SessionState,
    TaskStatus,
    TransitionKind,
    TurnCause,
    UserKind,
    WorkTrigger,
)
from app.schemas.timeline_work import HeldReason
from app.services.container import ServiceContainer
from app.services.controller_shapes import EnvironmentStatus
from app.services.fake_controller_state import FinishOutcome
from app.services.session_start_held import START_JOB
from app.services.session_start_resume import NUDGE_KEY
from app.services.session_start_service import SessionStartService
from app.services.session_start_stops import HARD_STOP_KEY
from app.services.supervisor import LoopHandle
from app.services.timeline_status import work_status
from app.services.usage_halts import UsageHalts
from app.utils import after_commit as after_commit_module
from app.utils.after_commit import clear_after_commit_callbacks
from tests.services.session_start.support import (
    BRIEF,
    CWD,
    REPO,
    SLUG,
    _chat,
    _read,
    _Recording,
    _run,
    _start,
    _turns,
    _usage,
)
from tests.support.chats import ChatWriter, open_chat
from tests.support.estimates import ESTIMATES
from tests.support.fake_controller import raw_turn
from tests.support.fake_sidecar import STORE_ENVIRONMENT_ID


def _running(
    starts: SessionStartService, db: DbSession, project: Project
) -> models.Session:
    """A work item whose start ran to its brief's send: `running`."""
    run = _start(starts, db, project)
    _run(starts, run)
    clear_after_commit_callbacks()
    run = _read(db, run.id)
    assert run.state_code == SessionState.RUNNING
    return run


def _callbacks() -> set[str]:
    """The kinds of the callbacks waiting on the transaction's commit."""
    return {
        type(callback).__name__ for callback in after_commit_module._callbacks.get()
    }


def _naming(conversation: str) -> list[str]:
    """`claude`'s first line of a turn, naming the conversation it carries on."""
    return [
        json.dumps({"type": "system", "subtype": "init", "session_id": conversation})
    ]


def _named(fake: _Recording, run: models.Session, conversation: str = "conv-1") -> None:
    """The run's turn in flight named its conversation: `claude`'s first line,
    which binds its headless session to it, and the Session, as its relay
    takes it from that line."""
    assert run.environment_id is not None and run.controller_session is not None
    fake.play(run.environment_id, run.controller_session, _naming(conversation))
    run.conversation_id = conversation


HALTED = "Two of the four badges are renamed.\n\nhalted: before the third badge"


"""A last message on whose `halted:` line a turn ended."""


def _turn_ends(
    starts: SessionStartService,
    fake: _Recording,
    run: models.Session,
    outcome: FinishOutcome,
    result: str = "The tests failed.",
) -> None:
    """The controller's turn ends as `outcome` says, its last message
    `result`, and the relay records it to its `result`, as its loop does."""
    assert run.environment_id is not None and run.controller_session is not None
    fake.finish(run.environment_id, run.controller_session, outcome, result)
    starts._relays.relay(run.id, LoopHandle(f"relay:{run.id}"))


def _chat_in_flight(
    container: ServiceContainer,
    db: DbSession,
    project: Project,
    person: User,
    state: SessionState,
) -> models.Session:
    """A chat of `project` in `state`, a message of `person`'s its Turn."""
    run = open_chat(db, project)
    ChatWriter(db, container.session_record_service(), run).message(person, "Hi")
    run.state_code = state
    db.flush()
    clear_after_commit_callbacks()
    return run


def _stopped_item(
    starts: SessionStartService,
    fake: _Recording,
    db: DbSession,
    project: Project,
    person: User,
) -> models.Session:
    """A work item stopped under its turn, its relay having recorded the
    interrupt's `result`, with its conversation."""
    run = _running(starts, db, project)
    _named(fake, run)
    starts.stop(db, run.id, person)
    clear_after_commit_callbacks()
    _turn_ends(starts, fake, run, "interrupted")
    run = _read(db, run.id)
    assert run.state_code == SessionState.STOPPED
    assert run.turn_ended_at is not None
    return run


def _failed_before_its_first_line(
    starts: SessionStartService,
    fake: _Recording,
    db: DbSession,
    project: Project,
) -> models.Session:
    """A work item whose start failed before its first line, its brief's send
    refused, in the environment its start created, running, with no
    conversation to continue."""
    fake.refuse_sends = True
    run = _start(starts, db, project)
    _run(starts, run)
    fake.refuse_sends = False
    run = _read(db, run.id)
    assert run.state_code == SessionState.FAILED
    assert run.conversation_id is None and run.controller_session is not None
    return run


def _claim(row: Environment) -> tuple[Any, Any, Any]:
    return (row.server_started_at, row.started_pod_at, row.stop_due_at)


REASON = "Replaced by the filing that takes the badge's colour in"


def _done(db: DbSession, run_id: uuid.UUID) -> tuple[Any, Any, Any, Any]:
    """How the work item stands done: whether, its cause, by whom and its
    Work's note."""
    item = db.get_one(Item, run_id, populate_existing=True)
    work = db.get_one(Work, run_id, populate_existing=True)
    return (
        item.done_at is not None,
        item.done_cause_code,
        item.done_by_user_id,
        work.done_note,
    )


HARD_HALTS = UsageHalts(
    week_limit=0.9,
    week_allowance=0.05,
    week_second_limit=0.98,
    five_hour_limit=0.75,
    week_halt=HaltSetting.HARD_STOP,
    five_hour_halt=HaltSetting.COOPERATIVE_STOP,
)


"""The halts at the default limits, the week's the hard stop."""


def _hard_stop(starts: SessionStartService) -> None:
    """The hard stop's loop's run, as its loop calls it."""
    starts.stop_halted(LoopHandle(f"{START_JOB}:{HARD_STOP_KEY}"))


def _pilot_id(db: DbSession) -> uuid.UUID:
    return db.scalars(select(User.id).where(User.kind_code == UserKind.AGENT)).one()


def _halted_end(
    starts: SessionStartService,
    fake: _Recording,
    db: DbSession,
    project: Project,
    *,
    week: float = 0.95,
) -> models.Session:
    """A work item whose turn ended on a `halted:` line while the week's halt
    held at `week`: open, `idle`, its nudge owed, on its conversation (DB
    232)."""
    run = _running(starts, db, project)
    _named(fake, run)
    _usage(db, week=week, five_hour=0.1)
    _turn_ends(starts, fake, run, "success", HALTED)
    run = _read(db, run.id)
    assert run.state_code == SessionState.IDLE
    assert run.nudge_owed_at is not None
    return run


def _nudge(starts: SessionStartService) -> None:
    """The nudges' loop's run, as its loop calls it."""
    starts.nudge(LoopHandle(f"{START_JOB}:{NUDGE_KEY}"))


def _transition(
    db: DbSession, project: Project, person: User, kind: TransitionKind
) -> None:
    """The project paused or resumed by `person`, as its switch writes it."""
    db.add(
        ProjectTransition(
            project_id=project.id,
            kind_code=kind,
            at=datetime.now(UTC),
            by_user_id=person.id,
        )
    )
    project.paused = kind is TransitionKind.PAUSED
    db.flush()


def _jobs_after(db: DbSession, run_id: uuid.UUID) -> list[uuid.UUID]:
    """The jobs placed after the run's turn (design 3 D2)."""
    return list(db.scalars(select(Work.id).where(Work.trigger_item_id == run_id)))


def _nudges_asked(
    starts: SessionStartService, monkeypatch: pytest.MonkeyPatch
) -> list[str]:
    """The nudges' loop each time its supervisor is asked for it from now
    on."""
    asked: list[str] = []
    supervisor = starts._supervisor
    start_loop = supervisor.start_loop

    def recording(
        job: str, run: Any, key: str | int | None = None, *, again: bool = False
    ) -> bool:
        if (job, key) == (START_JOB, NUDGE_KEY):
            asked.append(f"{job}:{key}")
        return start_loop(job, run, key, again=again)

    monkeypatch.setattr(supervisor, "start_loop", recording)
    return asked


def _walled_end(
    starts: SessionStartService,
    fake: _Recording,
    db: DbSession,
    project: Project,
    *,
    week: float,
    five_hour: float = 0.1,
) -> models.Session:
    """A work item whose turn died at the quota wall, a reading at `week`
    and `five_hour` the one at its end: `failed`, its nudge owed from its
    turn's end, on its conversation (the ruling on the wall)."""
    run = _running(starts, db, project)
    _named(fake, run)
    _usage(db, week=week, five_hour=five_hour)
    assert run.environment_id is not None and run.controller_session is not None
    fake.play(run.environment_id, run.controller_session, raw_turn("turn_wall"))
    _turn_ends(starts, fake, run, "error")
    run = _read(db, run.id)
    assert run.state_code == SessionState.FAILED
    assert run.nudge_owed_at == _turns(db, run.id)[-1].ended_at is not None
    clear_after_commit_callbacks()
    return run


def _streamed_wall(
    container: ServiceContainer, db: DbSession, run: models.Session, name: str
) -> None:
    """The invented turn at the wall recorded as the Session's last Turn's
    stream on its controller session `name`, as the relay records one."""
    run.controller_session = name
    turn = _turns(db, run.id)[-1]
    offset = 0
    for line in raw_turn("turn_wall"):
        offset += len(line) + 1
        payload = json.loads(line)
        if payload["type"] != "stream_event":
            container.session_record_service().append(
                run.id,
                RecordKind.CLAUDE,
                payload=payload,
                turn_id=turn.id,
                raw_offset=offset,
                controller_session=name,
            )


def _walled_job(
    container: ServiceContainer,
    db: DbSession,
    project: Project,
    environment: Environment,
    *,
    week: float,
    five_hour: float = 0.1,
    trigger: WorkTrigger = WorkTrigger.SETUP,
) -> models.Session:
    """A job of `trigger` in the store whose turn died at the quota wall, a
    reading at `week` and `five_hour` the one at its end: `failed` on its
    conversation, its nudge owed from its turn's end."""
    _usage(db, week=week, five_hour=five_hour)
    job = _chat(db, project, environment, SessionState.FAILED)
    job.kind_code = "job"
    job.conversation_id = "conv-job"
    db.flush()
    container.record_service().place_work(
        project, job, "Setting up the project", trigger=trigger
    )
    _streamed_wall(container, db, job, "pilot-job")
    ended = datetime.now(UTC)
    _turns(db, job.id)[0].ended_at = ended
    job.turn_ended_at = job.nudge_owed_at = ended
    db.flush()
    clear_after_commit_callbacks()
    return job


def _occupying(
    db: DbSession,
    project: Project,
    count: int,
    state: SessionState = SessionState.RUNNING,
    *,
    kind_code: str = "work",
) -> None:
    """`count` Sessions of the project's in `state`, as their rows have them:
    work items' take their slots running or starting."""
    db.add_all(
        models.Session(
            project_id=project.id,
            kind_code=kind_code,
            cwd=CWD,
            token_hash=uuid.uuid4().hex,
            state_code=state,
        )
        for _ in range(count)
    )
    db.flush()


def _held_for(
    starts: SessionStartService, db: DbSession, work_id: uuid.UUID
) -> tuple[HeldReason | None, int | None]:
    status = work_status(
        db,
        [work_id],
        unreachable=False,
        halts=starts._halts,
        slots=starts._slots,
        estimates=ESTIMATES,
        uses=starts._uses(),
    )[work_id]
    return status.held_reason, status.held_running


RUN_ENV = "camp-run"


CONVERSATION = "conv-run"


REFINEMENT = "/work/Example/docs/refinement.md"


SURVEY = "/work/Example/docs/survey.md"


REFINEMENT_TEXT = """# Two sites for the camp

```decision id=D1
options:
  - The lake
  - The hill
```
"""


SURVEY_TEXT = "# The survey\n\nNine of ten want the lake.\n"


CONTINUED = (
    "Your documents were answered and written back in place:"
    f" {REFINEMENT}, {SURVEY}. Read the answers and continue."
)


def _ended_run(
    db: DbSession,
    container: ServiceContainer,
    fake: _Recording,
    project: Project,
    plan_task_id: str | None = None,
    *,
    ended_at: datetime | None = None,
) -> models.Session:
    """A work item's run in an environment of Pilot's own, on the plan's task
    `plan_task_id` when given, stopped by its timer, its claim ended, its turn
    ended on its conversation, at `ended_at` when given, else now, and its
    work item done (decision 44)."""
    fake.add_environment(RUN_ENV, name=SLUG, repo=REPO, status="stopped")
    db.add(
        Environment(
            id=RUN_ENV,
            name=SLUG,
            exempt=False,
            last_state="stopped",
            last_seen_at=datetime.now(UTC) - timedelta(days=1),
            use_code=EnvironmentUse.POOL,
            server_created_at=datetime.now(UTC) - timedelta(days=1),
            repo=REPO,
        )
    )
    db.flush()
    run = models.Session(
        project_id=project.id,
        environment_id=RUN_ENV,
        kind_code="work",
        controller_session="pilot-run",
        conversation_id=CONVERSATION,
        cwd=CWD,
        agent="writer",
        model="opus",
        reasoning_effort="high",
        token_hash=uuid.uuid4().hex,
        state_code=SessionState.IDLE,
        turns=1,
    )
    db.add(run)
    db.flush()
    records = container.record_service()
    records.place_work(project, run, "Refining the camp", plan_task_id, repo=REPO)
    records.work_done(run.id, ended_at or datetime.now(UTC))
    return run


def _read_at_its_end(
    db: DbSession,
    container: ServiceContainer,
    fake: _Recording,
    project: Project,
    run: models.Session,
    path: str,
    text: str,
) -> Item:
    """A document the run wrote and registered, read at its end as written."""
    fake.put_file(RUN_ENV, path, text.encode())
    documents = container.document_service()
    item = documents.register(project, run, path).item
    documents.publish_read(db.get_one(Document, item.id), text, run.id)
    return item


def _answered_and_reviewed(
    db: DbSession,
    container: ServiceContainer,
    fake: _Recording,
    project: Project,
    person: User,
    plan_task_id: str | None = None,
) -> tuple[models.Session, Item, Item]:
    """A run's two documents closed, its decision answered and its survey
    reviewed last: the run, on the plan's task `plan_task_id` when given, and
    its documents."""
    run = _ended_run(db, container, fake, project, plan_task_id)
    refinement = _read_at_its_end(
        db, container, fake, project, run, REFINEMENT, REFINEMENT_TEXT
    )
    survey = _read_at_its_end(db, container, fake, project, run, SURVEY, SURVEY_TEXT)
    records = container.record_service()
    records.answer(db.get_one(Document, refinement.id), "D1", person, "The lake")
    records.reviewed(survey, person)
    clear_after_commit_callbacks()
    return run, refinement, survey


def _continuation(db: DbSession, run: models.Session) -> models.Session:
    """The Session of the work item that continues the run."""
    work = db.scalars(
        select(Work)
        .join(Item, Item.id == Work.trigger_item_id)
        .where(Item.created_by_session_id == run.id)
    ).one()
    return _read(db, work.id)


def _plan_task(project: Project, task_id: str) -> PlanTask:
    return PlanTask(
        project_id=project.id,
        task_id=task_id,
        position=1,
        title="The camp",
        status_code=TaskStatus.PENDING,
    )


def _document(db: DbSession, item: Item) -> Document:
    return db.get_one(Document, item.id, populate_existing=True)


STORE_REPO = "/work/PilotProjects"


CAMP_FOLDER = "/work/Projects/camp"


CHATTING = "start the chat"


OTHER_STORE = "example-store-2"


"""A store `STORE_ENVIRONMENT_ID` names, the record naming none."""


def _store(fake: _Recording, status: EnvironmentStatus = "running") -> None:
    """The store's environment in the fleet, exempt, with no tree."""
    fake.add_environment(
        STORE_ENVIRONMENT_ID, name="PilotProjects", status=status, exempt=True
    )


def _store_tree(fake: _Recording, *, folder: bool = True) -> None:
    """The store repo's root on the store's tree, and the project's folder
    unless `folder` is false."""
    fake.put_file(STORE_ENVIRONMENT_ID, f"{STORE_REPO}/CLAUDE.md", b"# Pilot\n")
    if folder:
        fake.put_file(STORE_ENVIRONMENT_ID, f"{CAMP_FOLDER}/plan.json", b"{}")


def _brain(
    starts: SessionStartService, db: DbSession, project: Project
) -> models.Session:
    """A chat's rows as its caller writes them, its first Turn the brief, and
    its start through the gate."""
    run = models.Session(
        project_id=project.id,
        kind_code="chat",
        cwd=STORE_REPO,
        model="opus",
        reasoning_effort="xhigh",
        token_hash=uuid.uuid4().hex,
        state_code=SessionState.STARTING,
        turns=1,
        turn_started_at=datetime.now(UTC),
    )
    db.add(run)
    db.flush()
    db.add(
        models.Chat(
            id=run.id,
            project_id=project.id,
            session_kind_code="chat",
            kind_code="project",
        )
    )
    db.add(
        Turn(
            session_id=run.id,
            seq=1,
            message=BRIEF,
            started_at=datetime.now(UTC),
            cause_code=TurnCause.BRIEF,
        )
    )
    db.flush()
    starts.start_brain(db, run, CHATTING)
    return _read(db, run.id)


def _pass(
    db: DbSession,
    container: ServiceContainer,
    project: Project,
    run: models.Session,
    *questions: tuple[Item, str, str],
) -> models.Session:
    """The job after the run's turn, the pre-ruling pass, its turn in flight
    having asked the writer `questions`: a document, its block's local id and
    the question each."""
    now = datetime.now(UTC)
    job = models.Session(
        project_id=project.id,
        kind_code="job",
        cwd="/work/PilotProjects",
        token_hash=uuid.uuid4().hex,
        state_code=SessionState.RUNNING,
        turns=1,
        turn_started_at=now,
    )
    db.add(job)
    db.flush()
    turn = Turn(
        session_id=job.id,
        seq=1,
        message="/pre-rule",
        started_at=now,
        cause_code=TurnCause.BRIEF,
    )
    db.add(turn)
    container.record_service().place_work(
        project,
        job,
        "Pre-ruling docs/2",
        trigger=WorkTrigger.WORKER_TURN_ENDED,
        trigger_item_id=run.id,
    )
    for document, local_id, question in questions:
        block = db.scalars(
            select(Block).where(
                Block.document_id == document.id, Block.local_id == local_id
            )
        ).one()
        db.add(WriterQuestion(turn_id=turn.id, block_id=block.id, question=question))
    db.flush()
    clear_after_commit_callbacks()
    return job


def _debrief_notices(db: DbSession, project: Project) -> list[Item]:
    """The project's debrief's notices."""
    db.expire_all()
    return list(
        db.scalars(
            select(Item).where(
                Item.project_id == project.id, Item.kind_code == "debrief_notice"
            )
        )
    )


def _clarifying(db: DbSession, asking: models.Session) -> models.Session:
    """The Session of the clarification run of the pass `asking`."""
    run_id = db.scalars(
        select(ClarificationRun.id).where(ClarificationRun.pass_id == asking.id)
    ).one()
    return _read(db, run_id)


def _released(db: DbSession, closed: Item) -> models.Session:
    """The Session of the work item whose run the close of `closed`
    continued."""
    return _read(
        db, db.scalars(select(Work.id).where(Work.trigger_item_id == closed.id)).one()
    )


def _held_reason(
    db: DbSession, starts: SessionStartService, run: models.Session
) -> HeldReason | None:
    """Why the held Session's line says the gate holds it."""
    return work_status(
        db,
        [run.id],
        unreachable=False,
        halts=starts._halts,
        slots=starts._slots,
        estimates=ESTIMATES,
        uses=starts._uses(),
    )[run.id].held_reason


def _fired_job(
    container: ServiceContainer,
    db: DbSession,
    project: Project,
    environment: Environment,
) -> models.Session:
    """A job a wait's firing placed, held at the gate in the store, its
    brief written: no setup, so the pause holds it."""
    job = _chat(db, project, environment, SessionState.HELD)
    job.kind_code = "job"
    db.flush()
    container.record_service().place_work(
        project, job, "Checking the forecast", trigger=WorkTrigger.WAIT_FIRED
    )
    return job


def _holds(db: DbSession, run_id: uuid.UUID) -> list[Hold]:
    """The Session's Holds, in the order written."""
    return list(
        db.scalars(select(Hold).where(Hold.session_id == run_id).order_by(Hold.id))
    )


def _kinds(db: DbSession, run_id: uuid.UUID) -> list[tuple[HoldKind, bool]]:
    """The kind of each of the Session's Holds, in the order written, and
    whether it is open."""
    return [(hold.kind_code, hold.ended_at is None) for hold in _holds(db, run_id)]


def _queued_job(
    container: ServiceContainer, db: DbSession, project: Project
) -> models.Session:
    """A job held before its brief, as its placement writes one: its rows
    alone, the gate not yet read for it."""
    job = models.Session(
        project_id=project.id,
        kind_code="job",
        cwd=STORE_REPO,
        token_hash=uuid.uuid4().hex,
        state_code=SessionState.HELD,
    )
    db.add(job)
    db.flush()
    container.record_service().place_work(
        project, job, "Deciding what is next", trigger=WorkTrigger.ITEM_DONE
    )
    return job


def _paused_end(
    starts: SessionStartService,
    fake: _Recording,
    db: DbSession,
    project: Project,
    person: User,
) -> models.Session:
    """A work item whose turn ended on a `halted:` line while its project was
    paused: open, `idle`, its nudge owed, on its conversation (DB 232)."""
    run = _running(starts, db, project)
    _named(fake, run)
    _transition(db, project, person, TransitionKind.PAUSED)
    _turn_ends(starts, fake, run, "success", HALTED)
    clear_after_commit_callbacks()
    run = _read(db, run.id)
    assert run.state_code == SessionState.IDLE
    assert run.nudge_owed_at is not None
    return run


def _handed_at(db: DbSession, block: Block) -> datetime | None:
    db.expire_all()
    return db.get_one(Block, block.id).handed_at
