"""The helpers the brief's tests share."""

import hashlib
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session as DbSession

from app import models
from app.models import (
    Attachment,
    Chat,
    Item,
    PlanNote,
    PlanTask,
    Project,
    ProjectTransition,
    Turn,
    User,
    WaitFiring,
    Work,
)
from app.models.reference import (
    AttachmentSource,
    ChatKind,
    CloseCause,
    FiringCause,
    RecordKind,
    SessionState,
    TaskStatus,
    TransitionKind,
    TurnCause,
    WorkTrigger,
)
from app.services.container import ServiceContainer
from app.services.session_record_service import SessionRecordService
from app.services.wait_service import ReportedTransition
from tests.support.chats import ChatWriter, close_chat, open_chat
from tests.support.environments import environment_rows

AT = datetime(2026, 10, 26, 9, 30, 15, tzinfo=UTC)


LINK = "The project's link: http://localhost:3500/projects/soup-club/"


"""The line with the project's link of a brief of `opened`, on the suite's
stage."""


HEAD = (
    "/chat\n\n"
    "Pilot's brief · the project's chat · project \"Soup club\" ·"
    " /work/Projects/soup-club · 2026-10-26T09:30:15Z\n"
    f"{LINK}"
)


TASKS = (
    "The plan's tasks not done, in its order, as `pilot.py plan task list` prints them:"
)


ITEMS = "The open items, as `pilot.py items list --open` prints them:"


NOTES = "The open plan notes, whole, as `pilot.py plan note list` prints them:"


HANDBOOK = "The project's handbook, handbook.md, whole:"


DEBRIEFED = "The stage session's debrief, as given:"


ENTRIES = (
    "The debrief's entries, each whole and as given, in the order given, under its"
    " section, round, role and time:"
)


STAGE_TIMES = (
    "The work items the debrief's notice carries, each with the time its stage"
    " took, its turns summed:"
)


JOURNAL = "The project's journal, journal.md, whole:"


JOURNAL_EMPTY = "The project's journal: journal.md, empty."


HOMELESS = (
    "Deferrals without a home (a note names none of these blocks — write one,"
    " or answer the block anew in a new item):"
)


CHANGED = (
    "What changed in the record since the chat message before this one, oldest first:"
)


QUOTED = "The item the message quotes, as it stands now:"


PLAN = {
    "ticket": None,
    "repo": None,
    "tasks": [
        {
            "id": "fix",
            "title": "Fix the stock",
            "status": "in_progress",
            "notes": [{"id": "n1", "summary": "Ask about salt", "content": "Ask."}],
        },
        {
            "id": "taste",
            "title": "Taste it",
            "status": "pending",
            "notes": [{"id": "n3", "summary": "Two spoons", "content": "Two."}],
        },
        {"id": "serve", "title": "Serve it", "status": "done", "notes": []},
    ],
    "notes": [{"id": "n2", "summary": "Add a sweep task", "content": "Later."}],
}


PLANNED = (
    f"{TASKS}\n"
    "fix · in_progress · Fix the stock · notes n1\n"
    "taste · pending · Taste it · notes n3"
)


"""`PLAN`'s tasks in a brief: its done task left out."""


PLAN_NOTES = (
    f"{NOTES}\n"
    "n1 · fix · Ask about salt\n"
    "    Ask.\n"
    "n3 · taste · Two spoons\n"
    "    Two.\n"
    "n2 · plan · Add a sweep task\n"
    "    Later."
)


"""`PLAN`'s notes in a brief, whole."""


DEFERRED = """# Soup chores

```decision id=D1
options:
  - Leek
  - Onion
answer: deferred
by: agent
at: 2026-10-12T09:30:00Z
to: fix
```

```question id=Q1
answer: deferred
by: agent
at: 2026-10-12T09:30:00Z
to: plan
```
"""


def _transition(
    db: DbSession, project: Project, person: User, kind: TransitionKind, at: datetime
) -> None:
    db.add(
        ProjectTransition(
            project_id=project.id, kind_code=kind, at=at, by_user_id=person.id
        )
    )
    db.flush()


def _closed_chat(db: DbSession, project: Project, closed_at: datetime) -> None:
    run = models.Session(
        project_id=project.id,
        kind_code="chat",
        cwd="/work/PilotProjects",
        token_hash=closed_at.isoformat(),
        state_code="ended",
    )
    db.add(run)
    db.flush()
    db.add(
        Chat(
            id=run.id,
            project_id=project.id,
            session_kind_code="chat",
            kind_code=ChatKind.PROJECT,
            closed_at=closed_at,
            close_cause_code=CloseCause.TIMEOUT,
        )
    )
    db.flush()


def _talked(
    db: DbSession,
    container: ServiceContainer,
    project: Project,
    person: User,
    at: datetime,
    closed_at: datetime,
    kind: ChatKind = ChatKind.PROJECT,
) -> None:
    """A chat of the project with one message, `person`'s, sent at `at`, which
    reached the brain, closed at `closed_at`."""
    run = open_chat(db, project, kind=kind, opened_at=at)
    ChatWriter(db, _records(db, container), run).reached(person, "How far?", at)
    close_chat(db, run, closed_at, CloseCause.TIMEOUT)


def _dated(db: DbSession, project: Project, moment: datetime) -> None:
    """The project's items and plan notes dated `moment`: each added then,
    and each closed or struck then."""
    for table, made, ended in (
        (Item, Item.created_at, Item.done_at),
        (PlanNote, PlanNote.created_at, PlanNote.deleted_at),
    ):
        db.execute(
            update(table).where(table.project_id == project.id).values({made: moment})
        )
        db.execute(
            update(table)
            .where(table.project_id == project.id, ended.is_not(None))
            .values({ended: moment})
        )
    db.expire_all()


def _seq(db: DbSession, work: Work) -> int:
    """The job's own seq, its Item's."""
    return db.get_one(Item, work.id).seq


def _job(
    db: DbSession,
    container: ServiceContainer,
    project: Project,
    trigger: WorkTrigger,
    title: str,
    *,
    trigger_item_id: uuid.UUID | None = None,
    trigger_note_id: int | None = None,
) -> Work:
    """A job of `trigger`, placed as the server places one: its own Item of
    kind `work` at the project's next seq, open."""
    job = models.Session(
        project_id=project.id,
        kind_code="job",
        cwd="/work/PilotProjects",
        token_hash=uuid.uuid4().hex,
        state_code=SessionState.STARTING,
    )
    db.add(job)
    db.flush()
    return container.record_service().place_work(
        project,
        job,
        title,
        trigger=trigger,
        trigger_item_id=trigger_item_id,
        trigger_note_id=trigger_note_id,
    )


CONVERSATION_HEAD = (
    "/chat\n\n"
    "Pilot's brief · a conversation with a session in RecipeBox-2"
    " (example-recipebox-1a2b3c, session ui-sweep-triage) ·"
    ' project "Soup club" · /work/Projects/soup-club · 2026-10-26T09:30:15Z\n'
    f"{LINK}"
)


def _attached(
    db: DbSession, project: Project, run: models.Session, filename: str
) -> None:
    content = f"# {filename}\n".encode()
    db.add(
        Attachment(
            project_id=project.id,
            batch=1,
            title=filename,
            filename=filename,
            content_type="text/markdown",
            size=len(content),
            sha256=hashlib.sha256(content).hexdigest(),
            content=content,
            source_code=AttachmentSource.FILE,
            source_environment_id=run.environment_id,
            source_path=f"/work/Notes/{filename}",
            copied_at=AT,
            created_by_session_id=run.id,
        )
    )
    db.flush()


def _setup(db: DbSession, container: ServiceContainer, project: Project) -> Work:
    """The setup, placed at Create project."""
    return _job(db, container, project, WorkTrigger.SETUP, "Setting up the project")


LATER = datetime(2026, 10, 26, 11, 5, 40, tzinfo=UTC)


"""When a job held since `AT` leaves the queue or the pause."""


WORKER_ENV = "example-soup-3f2a1c"


ENDED = datetime(2026, 10, 26, 9, 29, 50, tzinfo=UTC)


LAST_WORDS = "Fixed the stock.\n\n  Registered the notes; ending the turn.\n"


DEBRIEF = "It went well, if slowly.\n  The second review was worth it.\n"


"""A stage session's debrief, invented, its words as given: the brief keeps
its indent and leaves off its end."""


ENTRY_WORDS = "The tests held; one flake, not mine."


"""A role's account in the debrief."""


STOCK = "# The stock\n\nLeek, not onion.\n"


CUT_OVER = """# The cut-over

```action id=A1
answer: Pilot does it
by: agent
at: 2026-10-26T09:00:00Z
```

```action id=A2
done: 2026-10-26T09:10:00Z
by: ada
note: Salted it myself
```

```action id=A3
answer: Pilot does it
by: agent
at: 2026-10-26T09:00:00Z
```

```action id=A4
```
"""


HOSTS = """# Plan review for 060

```decision id=D1
options:
  - Rotate now
  - Wait for the window
```

```question id=Q1
answer: Two hosts
by: ada
at: 2026-10-26T09:10:00Z
```

```question id=Q2
```

```action id=A1
answer: Pilot does it
by: agent
at: 2026-10-26T09:00:00Z
```
"""


def _worker_run(
    db: DbSession, container: ServiceContainer, project: Project, task: str | None
) -> models.Session:
    """A worker's run in an environment of Pilot's, placed on `task`."""
    db.add_all(environment_rows(WORKER_ENV, "Soup-1"))
    run = models.Session(
        project_id=project.id,
        environment_id=WORKER_ENV,
        kind_code="work",
        cwd="/work/Soup",
        controller_session="claude-7",
        token_hash="7" * 64,
        state_code=SessionState.RUNNING,
    )
    db.add(run)
    db.flush()
    container.record_service().place_work(
        project, run, "Fixing the stock", task, repo="example/Soup"
    )
    return run


def _turn_ended(
    db: DbSession, container: ServiceContainer, run: models.Session, words: str
) -> None:
    """The run's turn ended well at `ENDED` with `words`, as the relay ends
    it: its `result` record, the Session idle, its work item done."""
    turn = Turn(
        session_id=run.id,
        seq=1,
        message="Fix the stock.",
        started_at=ENDED,
        cause_code=TurnCause.BRIEF,
    )
    turn.ended_at = ENDED
    db.add(turn)
    db.flush()
    _records(db, container).append(
        run.id,
        RecordKind.RESULT,
        payload={"type": "result", "subtype": "success", "result": words},
        turn_id=turn.id,
        raw_offset=1,
        controller_session="claude-7",
    )
    run.state_code = SessionState.IDLE
    container.record_service().work_done(run.id, ENDED)


def _records(db: DbSession, container: ServiceContainer) -> SessionRecordService:
    return SessionRecordService(
        db,
        container.session_stream_service(),
        container.session_uses(),
    )


SEQS = "\n\nThis job is seq "


"""Where the project's state begins in a job's brief, after its own lines."""


def _took(db: DbSession, run: models.Session, *, minutes: int) -> None:
    """The run's one Turn started `minutes` before it ended."""
    turn = db.scalars(select(Turn).where(Turn.session_id == run.id)).one()
    assert turn.ended_at is not None
    turn.started_at = turn.ended_at - timedelta(minutes=minutes)
    db.flush()


def _after(db: DbSession, container: ServiceContainer, run: models.Session) -> Work:
    """The job after the run's turn, placed at its end."""
    return _job(
        db,
        container,
        db.get_one(Project, run.project_id),
        WorkTrigger.WORKER_TURN_ENDED,
        "Deciding what is next",
        trigger_item_id=run.id,
    )


PAUSED_AT = datetime(2026, 10, 26, 9, 0, 0, tzinfo=UTC)


RESUMED_AT = datetime(2026, 10, 26, 11, 5, 0, tzinfo=UTC)


PAUSE_LINE = (
    "Paused 2026-10-26T09:00:00Z to 2026-10-26T11:05:00Z: this job's trigger"
    " happened while the project was paused; the record moved on meanwhile."
)


ASK = """---
title: When to taste
---

```question id=Q1
```
"""


CHORE = """---
title: Stir the pot
---

```action id=A1
```
"""


def _closing(db: DbSession, container: ServiceContainer, item: Item) -> Work:
    """The job after the item's close, placed at it."""
    return _job(
        db,
        container,
        db.get_one(Project, item.project_id),
        WorkTrigger.ITEM_DONE,
        "Deciding what is next",
        trigger_item_id=item.id,
    )


def _z(moment: datetime | None) -> str:
    assert moment is not None
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


FINISH = (
    "This project is finished (2026-10-25T18:00:00Z): you read only — no"
    " `pilot-store`, nothing under `/work` you can write. Answer from the tree,"
    " the records and the fleet tools; what you would change, say so and name"
    " who can."
)


def _task(db: DbSession, project: Project) -> PlanTask:
    task = PlanTask(
        project_id=project.id,
        task_id="t3",
        position=1,
        title="Plan slice 003",
        status_code=TaskStatus.PENDING,
    )
    db.add(task)
    db.flush()
    return task


TRANSITION = ReportedTransition(
    card="ANS-312", from_state="In Progress", to_state="Done", at=AT, by="pieter"
)


def _wait_run(
    db: DbSession, container: ServiceContainer, project: Project, wait: Item
) -> Work:
    """A run of `wait`, as the batcher places it, having taken its wait's
    pending firings at its brief."""
    work = _job(
        db,
        container,
        project,
        WorkTrigger.WAIT_FIRED,
        "Checking the wait",
        trigger_item_id=wait.id,
    )
    container.wait_service().take(project, work)
    return work


def _requested(db: DbSession, wait: Item, person: User) -> None:
    """A person's request on the wait, its next firing."""
    last = db.scalar(
        select(func.max(WaitFiring.seq)).where(WaitFiring.wait_id == wait.id)
    )
    db.add(
        WaitFiring(
            wait_id=wait.id,
            wait_kind_code=wait.kind_code,
            seq=(last or 0) + 1,
            cause_code=FiringCause.REQUESTED,
            requested_by_user_id=person.id,
            fired_at=datetime.now(UTC),
        )
    )
    db.flush()
