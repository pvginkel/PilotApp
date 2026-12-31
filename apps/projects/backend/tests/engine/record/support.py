"""The helpers the record's tests share."""

import uuid
from datetime import UTC, datetime

import pilot_dsl
import pytest
from flask import Flask
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.database import scoped_session
from app.engine.bus import EngineEvent, WriteBackOwed
from app.models import (
    Block,
    Document,
    DocumentVersion,
    Environment,
    Item,
    PlanTask,
    Project,
    Turn,
    User,
    Work,
)
from app.models.reference import (
    SessionState,
    TaskStatus,
    UserKind,
    VersionCause,
    WorkTrigger,
)
from app.services.container import ServiceContainer
from app.services.session_scope import STORE_REPO
from app.services.timeline_status import waiting_on
from app.services.working_on_reading import Reading
from tests.support.debriefs import pass_after
from tests.support.environments import environment_rows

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


ACTION = """---
title: Put the key into OpenBao
---

```action id=A1
```
"""


QUESTION_DRAFT = """---
title: Badges
---

```question id=Q1
default: Blue
```
"""


TWO_ASKS = """---
title: Camp plan
---

```decision id=D1
options:
  - Dome
  - Tunnel
```

```question id=Q1
default: The lake
```
"""


RECOMMENDED = """---
title: Camp plan
---

```decision id=D1
options:
  - Dome
  - Tunnel
recommend: Dome
```

```decision id=D2
proposal: Cook on the fire.
```

```decision id=C1
type: confirmation
because: rider
proposal: Book the site.
```

```question id=Q1
default: The lake
```

```action id=A1
done: 2026-10-12T11:00:00Z
by: ada
```
"""


UNREADY = """---
title: Camp chores
---

```question id=Q1
```

```action id=A1
```

```question id=Q2
default: The lake
```
"""


SETTLED = """---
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
answer: deferred
by: agent
at: 2026-10-12T09:30:00Z
to: plan
```
"""


NOTICE = "---\ntitle: The palette\n---\n\nBlue and green.\n"


CLAIMED = """---
title: Cut-over plan
---

```decision id=D1
options:
  - Dome
  - Tunnel
answer: Dome
by: agent
at: 2026-10-12T09:30:00Z
```

```action id=A1
answer: Pilot does it
by: agent
at: 2026-10-12T09:30:00Z
note: Rotating the CI token
```
"""


CLAIMED_ACTION = """---
title: Rotate the CI token
---

```action id=A1
answer: Pilot does it
by: agent
at: 2026-10-12T09:30:00Z
```
"""


SETTLED_ONE_BLOCK = {
    "answered": """---
title: Which tent?
---

```decision id=D1
options:
  - Dome
  - Tunnel
answer: Dome
by: agent
at: 2026-10-12T09:30:00Z
```
""",
    "deferred": """---
title: Where to camp?
---

```question id=Q1
answer: deferred
by: agent
at: 2026-10-12T09:30:00Z
to: plan
```
""",
    "claimed-and-done": """---
title: Rotate the CI token
---

```action id=A1
done: 2026-10-12T10:30:00Z
by: agent
note: Rotated; the runners took the new token
```
""",
}


def _z(moment: datetime | None) -> str:
    assert moment is not None
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _bear(
    session: DbSession,
    container: ServiceContainer,
    project: Project,
    project_session: models.Session,
    kind: str,
    title: str,
    text: str,
) -> tuple[Item, Document]:
    item = container.document_service().bear_item(
        project, kind, title, project_session, text
    )
    return item, session.get_one(Document, item.id)


def _block(session: DbSession, document: Document, local_id: str) -> Block:
    return session.scalars(
        select(Block).where(
            Block.document_id == document.id, Block.local_id == local_id
        )
    ).one()


def _versions(
    session: DbSession, document: Document
) -> list[tuple[int, VersionCause, str]]:
    return [
        (version.number, version.cause_code, version.text)
        for version in session.scalars(
            select(DocumentVersion)
            .where(DocumentVersion.document_id == document.id)
            .order_by(DocumentVersion.number)
        )
    ]


def _agent(session: DbSession) -> User:
    return session.scalars(select(User).where(User.handle == "agent")).one()


def _task(
    session: DbSession, project: Project, task_id: str, *, removed: bool = False
) -> PlanTask:
    task = PlanTask(
        project_id=project.id,
        task_id=task_id,
        position=None if removed else 1,
        title=f"Task {task_id}",
        status_code=TaskStatus.PENDING,
        removed_at=datetime.now(UTC) if removed else None,
    )
    session.add(task)
    session.flush()
    return task


def _writer_without_the_block(
    monkeypatch: pytest.MonkeyPatch, writer: str, local_id: str
) -> None:
    """The DSL's `writer` handed the text with block `local_id` gone, which
    the engine's own look-up of the block keeps from it: its real refusal."""
    real = getattr(pilot_dsl, writer)
    monkeypatch.setattr(
        pilot_dsl,
        writer,
        lambda text, *args, **kwargs: real(
            text.replace(f"id={local_id}", "id=Z9"), *args, **kwargs
        ),
    )


def _done(item: Item) -> tuple[datetime | None, str | None, uuid.UUID | None]:
    return item.done_at, item.done_cause_code, item.done_by_user_id


def _textless(
    session: DbSession,
    project: Project,
    project_session: models.Session,
    kind: str,
    seq: int = 1,
) -> Item:
    """An open item of `kind`, a work or wait item, which has no Document."""
    item = Item(
        project_id=project.id,
        seq=seq,
        kind_code=kind,
        title="Build the camp",
        created_by_session_id=project_session.id,
    )
    session.add(item)
    session.flush()
    return item


FINISH = datetime(2026, 10, 19, 15, 0, 1, 250000, tzinfo=UTC)


"""Finish's instant, kept whole by the close."""


REGISTERED_PATH = "/work/Example/refinement.md"


def _registered(
    session: DbSession,
    container: ServiceContainer,
    project: Project,
    project_session: models.Session,
    text: str,
    path: str = REGISTERED_PATH,
) -> tuple[Item, Document]:
    """A document `project_session` registered, read at the end of its run."""
    documents = container.document_service()
    item = documents.register(project, project_session, path).item
    document = session.get_one(Document, item.id)
    documents.publish_read(document, text, project_session.id)
    return item, document


def _owed_events(events: list[EngineEvent]) -> list[EngineEvent]:
    return [event for event in events if isinstance(event, WriteBackOwed)]


SURVEY_PATH = "/work/Example/survey.md"


CONTINUED = (
    "Your documents were answered and written back in place: {paths}."
    " Read the answers and continue."
)


def _ended_run(
    container: ServiceContainer,
    project: Project,
    run: models.Session,
    at: datetime | None = None,
) -> models.Session:
    """`run` placed as a work item whose run ended on its conversation, its
    work item done at its turn's end (decision 44), `at` when given, else
    now."""
    run.conversation_id = "conv-1"
    run.state_code = SessionState.IDLE
    records = container.record_service()
    records.place_work(project, run, "Refining the camp", repo="example/Example")
    records.work_done(run.id, at or datetime.now(UTC))
    return run


def _continuations(session: DbSession, project: Project) -> list[Work]:
    """The project's work items that continue a run (decision 44)."""
    return list(
        session.scalars(
            select(Work)
            .where(Work.project_id == project.id, Work.trigger_item_id.is_not(None))
            .execution_options(populate_existing=True)
        )
    )


def _first_message(session: DbSession, work: Work) -> str:
    (turn,) = session.scalars(select(Turn).where(Turn.session_id == work.id))
    return turn.message


ENVIRONMENT_ID = "example-env-1"


def _committed_items(app: Flask) -> tuple[uuid.UUID, uuid.UUID, uuid.UUID]:
    """A draft project with a decision and a notice, committed: the
    person's id and the two items'."""
    container = app.container
    with scoped_session(container) as session:
        person = User(
            kind_code=UserKind.PERSON,
            subject="subject-ada",
            handle="ada",
            name="Ada Example",
            avatar_slot=1,
        )
        session.add(person)
        session.flush()
        project = Project(created_by_user_id=person.id)
        session.add(project)
        session.add_all(environment_rows(ENVIRONMENT_ID, "Example-1"))
        session.flush()
        run = models.Session(
            project_id=project.id,
            environment_id=ENVIRONMENT_ID,
            kind_code="work",
            cwd="/work/Example",
            token_hash="1" * 64,
            state_code=SessionState.RUNNING,
        )
        session.add(run)
        session.flush()
        documents = container.document_service()
        decision = documents.bear_item(
            project, "decision", "Which tent?", run, DECISION
        )
        notice = documents.bear_item(project, "notice", "The palette", run, NOTICE)
        return person.id, decision.id, notice.id


def _work_session(
    session: DbSession, project: Project, environment: Environment
) -> models.Session:
    """A work Session of `project` whose start is written, with no Item yet."""
    run = models.Session(
        project_id=project.id,
        environment_id=environment.id,
        kind_code="work",
        cwd="/work/Example",
        token_hash=uuid.uuid4().hex,
        state_code=SessionState.STARTING,
    )
    session.add(run)
    session.flush()
    return run


REVIEW = "---\ntitle: The camp survey\n---\n\nThe lake and the forest compared.\n"


def _stopped_work(
    session: DbSession,
    container: ServiceContainer,
    project: Project,
    environment: Environment,
    conversation: str | None = None,
) -> models.Session:
    """A worker's run placed and stopped, on `conversation` where given."""
    run = _work_session(session, project, environment)
    run.state_code = SessionState.STOPPED
    run.conversation_id = conversation
    container.record_service().place_work(project, run, "Renaming")
    return run


def _notices(session: DbSession, project: Project) -> list[tuple[Item, set[uuid.UUID]]]:
    """The project's debrief's notices in order, each with the work items it
    carries."""
    return [
        (
            notice,
            set(
                session.scalars(
                    select(Work.id).where(Work.debrief_notice_id == notice.id)
                )
            ),
        )
        for notice in session.scalars(
            select(Item)
            .where(Item.project_id == project.id, Item.kind_code == "debrief_notice")
            .order_by(Item.seq)
        )
    ]


def _pass_ends(
    session: DbSession,
    container: ServiceContainer,
    project: Project,
    run: models.Session,
    at: datetime,
) -> Item:
    """The pass after the turn of `run`, a done run, placed and ended at
    `at`, its end placing the debrief's notice the run owes: its work
    item."""
    records = container.record_service()
    job = pass_after(session, container, project, run)
    records.work_done(job.id, at)
    records.debrief_notice_after_pass(project, session.get_one(Work, job.id))
    return session.get_one(Item, job.id)


def _brain(db: DbSession, project: Project) -> models.Session:
    """A chat of the project's: a session of Pilot's own, handed
    `pilot-store`, which adds items."""
    chat = models.Session(
        project_id=project.id,
        kind_code="chat",
        cwd=STORE_REPO,
        token_hash=uuid.uuid4().hex,
        state_code=SessionState.RUNNING,
    )
    db.add(chat)
    db.flush()
    return chat


def _jobs_after(db: DbSession, item: Item) -> list[models.Session]:
    """The jobs placed after the item's closes, in the order placed."""
    return list(
        db.scalars(
            select(models.Session)
            .join(Work, Work.id == models.Session.id)
            .join(Item, Item.id == Work.id)
            .where(
                Work.trigger_code == WorkTrigger.ITEM_DONE,
                Work.trigger_item_id == item.id,
            )
            .order_by(Item.seq)
            .execution_options(populate_existing=True)
        )
    )


def _work_item(
    session: DbSession,
    container: ServiceContainer,
    project: Project,
    title: str = "Rotating the CI token",
) -> Work:
    """A worker's run placed as a work item of `project`."""
    run = models.Session(
        project_id=project.id,
        kind_code="work",
        cwd="/work/Example",
        token_hash=f"hash-{uuid.uuid4()}",
        state_code=SessionState.RUNNING,
    )
    session.add(run)
    session.flush()
    return container.record_service().place_work(
        project, run, title, repo="example/Example"
    )


def _waiting(session: DbSession, project: Project, person: User) -> list[uuid.UUID]:
    """The project's items that wait on `person`."""
    return list(
        session.scalars(
            select(Item.id)
            .where(Item.project_id == project.id, waiting_on(person, Reading(session)))
            .order_by(Item.seq)
        )
    )
