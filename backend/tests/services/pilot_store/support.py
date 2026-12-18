"""The helpers the pilot-store's tests share."""

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.models import (
    Block,
    Chat,
    ClaimAssignment,
    Document,
    Effect,
    Environment,
    Item,
    PlanTask,
    Project,
    ResearchAssignment,
    Turn,
    User,
    Work,
)
from app.models.reference import (
    ChatKind,
    ProjectState,
    RecordKind,
    SessionState,
    TaskStatus,
    TurnCause,
    UserKind,
    WorkTrigger,
)
from app.schemas.pilot_store import AddItemRequestSchema
from app.services.container import ServiceContainer
from app.services.pilot_server import token_hash
from app.services.pilot_store_brain import Brain
from app.services.pilot_store_service import PilotStoreService
from app.services.session_record_service import read_records
from app.services.session_start_service import SessionStartService

TOKEN = "brain-token"


TOOL_USE_ID = "toolu_01"


DECISION = """---
title: Which tent?
---

```decision id=D1
options:
  - Dome
  - Tunnel
recommend: Dome
```
"""


CAMP_PLAN = """---
title: Camp plan
---

```decision id=D1
options:
  - Dome
  - Tunnel
recommend: Dome
```

```question id=Q1
default: The lake
```
"""


SETTLED_PLAN = """---
title: Camp plan
---

```decision id=D1
options:
  - Dome
  - Tunnel
answer: Dome
by: agent
at: 2026-10-12T09:30:00Z
```

```question id=Q1
answer: The lake
by: agent
at: 2026-10-12T09:30:00Z
```
"""


NOTICE = "# The lake is open\n"


REGISTERED = "/work/Example/docs/survey.md"


CUT_OVER = """Two actions for the cut-over.

```action id=A1
answer: Pilot does it
by: agent
at: 2026-10-12T09:30:00Z
note: Rotating the CI token, its own work item
```

```action id=A2
```

```decision id=D1
options:
  - Dome
  - Tunnel
```
"""


REGISTERED_TEXT = """Two asks about the camp.

```question id=Q1
```

```question id=Q2
```

```decision id=D1
options:
  - Dome
  - Tunnel
```
"""


def _brain(
    db: DbSession,
    project: Project,
    environment: Environment,
    kind: str = "chat",
    *,
    state: SessionState = SessionState.RUNNING,
    token: str = TOKEN,
) -> models.Session:
    """A Session of `kind` whose bearer is `token`, its one Turn in flight."""
    now = datetime.now(UTC)
    run = models.Session(
        project_id=project.id,
        environment_id=environment.id,
        kind_code=kind,
        cwd="/work/PilotProjects",
        token_hash=token_hash(token),
        state_code=state,
        turns=1,
        turn_started_at=now,
    )
    db.add(run)
    db.flush()
    db.add(
        Turn(
            session_id=run.id,
            seq=1,
            message="Go on.",
            started_at=now,
            cause_code=TurnCause.BRIEF,
        )
    )
    db.flush()
    return run


def _admitted(run: models.Session) -> Brain:
    return Brain(run.id, run.project_id, run.kind_code)


def _chat(
    db: DbSession, run: models.Session, kind: ChatKind = ChatKind.DEFINITION
) -> models.Session:
    """`run` a chat of its project, its draft's definition chat by default."""
    db.add(
        Chat(
            id=run.id,
            project_id=run.project_id,
            session_kind_code="chat",
            kind_code=kind,
        )
    )
    db.flush()
    return run


def _service(container: ServiceContainer) -> PilotStoreService:
    service: PilotStoreService = container.pilot_store_service()
    return service


def _bear(
    container: ServiceContainer,
    project: Project,
    run: models.Session,
    kind: str,
    title: str,
    text: str,
) -> Item:
    return container.document_service().bear_item(project, kind, title, run, text)


def _block(db: DbSession, item: Item, local_id: str) -> Block:
    return db.scalars(
        select(Block).where(Block.document_id == item.id, Block.local_id == local_id)
    ).one()


def _registered(
    db: DbSession,
    container: ServiceContainer,
    project: Project,
    environment: Environment,
    text: str = REGISTERED_TEXT,
) -> Item:
    """A document a worker registered, read at its run's end."""
    worker = models.Session(
        project_id=project.id,
        environment_id=environment.id,
        kind_code="work",
        cwd="/work/Example",
        token_hash=token_hash("worker-token"),
        state_code=SessionState.IDLE,
    )
    db.add(worker)
    db.flush()
    documents = container.document_service()
    item = documents.register(project, worker, REGISTERED).item
    documents.publish_read(db.get_one(Document, item.id), text, worker.id)
    return item


def _work(
    db: DbSession,
    container: ServiceContainer,
    project: Project,
    state: SessionState = SessionState.RUNNING,
) -> models.Session:
    """A work item's Session in `state`, its brief its Turn."""
    now = datetime.now(UTC)
    run = models.Session(
        project_id=project.id,
        kind_code="work",
        cwd="/work/Example",
        token_hash=token_hash(f"work-{uuid.uuid4()}"),
        state_code=state,
        turns=1,
        turn_started_at=now,
    )
    db.add(run)
    db.flush()
    db.add(
        Turn(
            session_id=run.id,
            seq=1,
            message="Pitch it.",
            started_at=now,
            cause_code=TurnCause.BRIEF,
        )
    )
    container.record_service().place_work(project, run, "Pitching the tent")
    return run


def _pass(
    db: DbSession,
    container: ServiceContainer,
    project: Project,
    environment: Environment,
    run: models.Session,
    *,
    token: str = TOKEN,
) -> models.Session:
    """The job after the turn of the worker's run `run`, the pre-ruling pass,
    its turn in flight, its bearer `token`."""
    job = _brain(db, project, environment, "job", token=token)
    container.record_service().place_work(
        project,
        job,
        "Pre-ruling camp/2",
        trigger=WorkTrigger.WORKER_TURN_ENDED,
        trigger_item_id=run.id,
    )
    return job


def _plan_task(project: Project, task_id: str) -> PlanTask:
    return PlanTask(
        project_id=project.id,
        task_id=task_id,
        position=1,
        title="The camp",
        status_code=TaskStatus.PENDING,
    )


def _other_project(db: DbSession, person: User) -> Project:
    other = Project(created_by_user_id=person.id)
    db.add(other)
    db.flush()
    return other


def _opened(db: DbSession, project: Project) -> Project:
    project.state_code = ProjectState.OPEN
    project.slug = "camp"
    project.name = "Camp"
    db.flush()
    return project


def _pilot(db: DbSession) -> User:
    return db.scalars(select(User).where(User.kind_code == UserKind.AGENT)).one()


def _effects(db: DbSession) -> list[Effect]:
    return list(db.scalars(select(Effect).order_by(Effect.id)))


def _effect_record(db: DbSession, run: models.Session) -> Any:
    """The payload of the Session's one record, its call's effect."""
    [stored] = read_records(db, run.id, limit=10)
    assert (stored.record.kind_code, stored.turn) == (RecordKind.SERVER, 1)
    return stored.record.payload


CLOSE_REASON = "Replaced by the pitching that takes the groundsheet in"


NOTED = """---
title: Camp
---

```decision id=D1
options:
  - Dome
  - Tunnel
recommend: Dome
```

```action id=A1
```

```action id=A2
options:
  - Restart
  - Leave it
```

```question id=Q1
answer: The lake
by: agent
at: 2026-10-12T09:30:00Z
```

```action id=A3
answer: Pilot does it
by: agent
at: 2026-10-12T09:30:00Z
done: 2026-10-12T10:00:00Z
```

```action id=A4
answer: Pilot does it
by: agent
at: 2026-10-12T09:30:00Z
```
"""


"""Asks a note meets: a decision with a recommendation, an action with no
options, one with options, a question Pilot answered, a claimed action Pilot
did and one it has not done yet."""


def _noted(
    session: DbSession,
    container: ServiceContainer,
    project: Project,
    run: models.Session,
) -> Item:
    return _bear(container, project, run, "document", "Camp", NOTED)


def _note(
    container: ServiceContainer,
    run: models.Session,
    item: Item,
    local_id: str | None = None,
    **fields: str,
) -> str:
    """`note` as the brain calls it, the four absent but those given."""
    return _service(container).note(
        _admitted(run),
        item.id,
        None if local_id is None else f"{item.id}/{local_id}",
        text=fields.get("text"),
        suggested_answer=fields.get("suggested_answer"),
        suggested_note=fields.get("suggested_note"),
        offer=fields.get("offer"),
    )


ELSEWHERE = "example-elsewhere"


"""An environment of the fleet Pilot has not touched."""


REPO = "example/Example"


BRIEF = "Rename the badge."


LINK = "The project's link: http://localhost:3500/projects/camp/"


"""The trailer's line with the project's link, `_opened`'s on the suite's
stage."""


DUE = "2099-10-25T18:30:00Z"


CARD_WAIT = {
    "kind": "card_wait",
    "title": "The night shift takes SR-1 and SR-4",
    "cards": ["SR-1", "SR-4"],
    "states": ["Done", "Won't fix"],
}


TIMED_WAIT = {"kind": "timed_wait", "title": "ESO refreshes", "due_at": DUE}


def _added(**fields: Any) -> AddItemRequestSchema:
    return AddItemRequestSchema.model_validate(fields)


def _jobs_after(db: DbSession, item: Item) -> list[WorkTrigger | None]:
    """The triggers of the jobs placed after the item's close."""
    return list(
        db.scalars(select(Work.trigger_code).where(Work.trigger_item_id == item.id))
    )


def _starting(
    container: ServiceContainer, starts: SessionStartService
) -> PilotStoreService:
    """The service on `starts`, its work items' start written and never run."""
    service: PilotStoreService = container.pilot_store_service(
        session_start_service=starts
    )
    return service


def _researches(db: DbSession) -> list[tuple[uuid.UUID, int]]:
    """Every Research Assignment, its Work's and its Block's ids."""
    return [
        (research.work_id, research.block_id)
        for research in db.scalars(
            select(ResearchAssignment).order_by(
                ResearchAssignment.work_id, ResearchAssignment.block_id
            )
        )
    ]


def _claims(db: DbSession) -> list[tuple[uuid.UUID, int]]:
    """Every Claim Assignment, its Work's and its Block's ids."""
    return [
        (claim.work_id, claim.block_id)
        for claim in db.scalars(
            select(ClaimAssignment).order_by(
                ClaimAssignment.work_id, ClaimAssignment.block_id
            )
        )
    ]
