"""The helpers the timeline's tests share."""

import base64
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.app_config import HaltSetting
from app.engine.paths import tree_path
from app.engine.permalinks import project_link
from app.models import (
    DebriefEntry,
    Document,
    DocumentVersion,
    Environment,
    Item,
    Project,
    SessionRecord,
    Turn,
    User,
    Wait,
    Work,
)
from app.models.reference import (
    RecordKind,
    SessionState,
    TurnCause,
    VersionCause,
    WorkTrigger,
)
from app.schemas.testing_record import InventedFileSchema, InventedProjectCreateSchema
from app.services.auth_service import AuthContext
from app.services.container import ServiceContainer
from app.services.start_gate import WorkSlots
from app.services.usage_halts import UsageHalts
from tests.support.debriefs import pass_ended
from tests.support.people import put_person
from tests.support.turns import turn_in_flight
from tests.support.working_on import Camp

SLOTS = WorkSlots(work_max=3, project_max=3)


HALTS = UsageHalts(
    week_limit=0.9,
    week_allowance=0.05,
    week_second_limit=0.98,
    five_hour_limit=0.75,
    week_halt=HaltSetting.COOPERATIVE_STOP,
    five_hour_halt=HaltSetting.COOPERATIVE_STOP,
)


"""The slot of the defaults: the work items these tests place leave it room."""


ADA = AuthContext(
    subject="subject-ada", email=None, name="Ada Example", roles={"editor"}
)


"""The `person` fixture, signed in."""


ADA_USER = {
    "kind": "person",
    "handle": "ada",
    "name": "Ada Example",
    "initials": "AE",
    "avatar_slot": 1,
}


PILOT = {
    "kind": "agent",
    "handle": "agent",
    "name": "Pilot",
    "initials": "P",
    "avatar_slot": None,
}


DECISION = """---
title: Which tent?
step: build
---

# Which tent?

The dome stands up in five minutes.

```decision id=D1
options:
  - Dome: up in five minutes
  - Tunnel
recommend: Dome
check: The tent is in the car.
```

Pick before the weekend.
"""


CONFIRMATION = """---
title: Book the site
---

```decision id=C1
type: confirmation
because: rider
proposal: Book the lakeside pitch.
```
"""


QUESTION = """---
title: Where do we camp?
---

```question id=Q1
default: By the lake
```
"""


ACTION = """---
title: Pack the stove
---

```action id=A1
```
"""


NOTICE = "---\ntitle: The site opens in May\n---\n\nThe site opens in May.\n"


CLAIM = "answer: Pilot does it\nby: agent\nat: 2026-10-12T09:30:00Z\n"


CLAIMED_AND_OPEN = f"""```action id=A1
{CLAIM}```

```action id=A2
```
"""


TWO_ASKS = """---
title: Camp plan
---

```decision id=D1
proposal: Cook on the fire.
```

```question id=Q1
default: Two nights
```
"""


NOTICE_LATER = "---\ntitle: The site opens in May\n---\n\nThe site opens on 1 May.\n"


CAMP_KIT = """---
title: Camp kit
summary: What we bring, and the stove.
---

# Camp kit

What we bring.

## Which stove?

```decision id=D1
options:
  - Gas
  - Wood
answer: Gas
by: agent
at: 2026-10-12T09:30:00Z
```
"""


"""Its own count past the front matter, whatever collapses: `# Camp kit` 3,
the prose 3, the heading 3, the fence's lines 2, 1, 2, 2 and 1, its answer
lines left out."""


def _permalink(container: ServiceContainer, project: Project, path: str) -> str:
    """The full link of the thing at `path` in the project's folder."""
    return f"{project_link(container.config().baseurl, project)}/{path}"


def _make(container: ServiceContainer, **spec: Any) -> Project:
    spec.setdefault("members", ["ada"])
    spec.setdefault("name", "Camp")
    return container.test_data_service().project(
        InventedProjectCreateSchema.model_validate(spec)
    )


def _run(
    session: DbSession,
    project: Project,
    environment: Environment | None,
    state: SessionState = SessionState.IDLE,
) -> models.Session:
    """A work session of `project`, in `environment` or, while its start has
    provided none, in no environment."""
    run = models.Session(
        project_id=project.id,
        environment_id=None if environment is None else environment.id,
        kind_code="work",
        cwd="/work/Camp",
        token_hash=uuid.uuid4().hex * 2,
        state_code=state,
    )
    session.add(run)
    session.flush()
    return run


DEBRIEF = "It went well, if slowly.\n\nThe second review was worth it."


"""A stage session's debrief, invented."""


def _debriefed(
    session: DbSession,
    work: Item,
    *entries: dict[str, Any],
    debrief: str = DEBRIEF,
    subject: str | None = None,
    completes: bool | None = None,
) -> None:
    """The work item's debrief and its `entries`, in their order, as its
    session's call stores them, with the `subject` it names and whether it
    `completes` it, neither unless given, as a debrief given before they were
    taken; an entry's `round` 1 and `duration` 60 unless it gives its own."""
    given = session.get_one(Work, work.id)
    given.debrief = debrief
    given.debrief_subject = subject
    given.debrief_completes = completes
    session.add_all(
        DebriefEntry(
            work_id=work.id,
            position=position,
            **({"round": 1, "duration": 60} | entry),
        )
        for position, entry in enumerate(entries, start=1)
    )
    session.flush()


def _pass_ended(
    session: DbSession,
    container: ServiceContainer,
    project: Project,
    work: Item,
    at: datetime,
) -> None:
    """The pass after the turn of the done work item `work`, placed and ended
    well at `at`: its end places the debrief's notice the work item owes."""
    pass_ended(
        session, container, project, session.get_one(models.Session, work.id), at
    )


def _work(
    session: DbSession,
    project: Project,
    environment: Environment | None,
    state: SessionState,
    *,
    autopilot: bool = False,
    **values: Any,
) -> Item:
    """A work item, its Item, its Session and its Work one identity (DB
    decision 3), its Work briefed under `autopilot`."""
    run = _run(session, project, environment, state)
    work = Item(
        id=run.id,
        project_id=project.id,
        seq=_next_seq(session, project),
        kind_code="work",
        title="Build the camp",
        created_by_session_id=run.id,
        **values,
    )
    session.add(work)
    session.flush()
    session.add(
        Work(
            id=run.id,
            project_id=project.id,
            session_kind_code="work",
            autopilot=autopilot,
        )
    )
    session.flush()
    return work


def _job(
    session: DbSession,
    project: Project,
    environment: Environment,
    state: SessionState,
    created_at: datetime | None = None,
) -> Item:
    """The setup, a job of Pilot's own in the store, in `state`, created at
    `created_at` or now."""
    run = models.Session(
        project_id=project.id,
        environment_id=environment.id,
        kind_code="job",
        cwd="/work/PilotProjects",
        token_hash=uuid.uuid4().hex * 2,
        state_code=state,
        created_at=created_at or datetime.now(UTC),
    )
    session.add(run)
    session.flush()
    job = Item(
        id=run.id,
        project_id=project.id,
        seq=_next_seq(session, project),
        kind_code="work",
        title="Setting up the project",
        created_by_session_id=run.id,
    )
    session.add(job)
    session.flush()
    session.add(
        Work(
            id=run.id,
            project_id=project.id,
            session_kind_code="job",
            trigger_code=WorkTrigger.SETUP,
            autopilot=False,
        )
    )
    session.flush()
    return job


def _retried(session: DbSession, job: Item, retry: Item) -> None:
    session.get_one(Work, job.id).retried_by_id = retry.id
    session.flush()


def _turn(
    session: DbSession, run: models.Session, seq: int, error: str | None = None
) -> Turn:
    turn = Turn(
        session_id=run.id,
        seq=seq,
        message="Build the camp",
        started_at=datetime.now(UTC),
        ended_at=datetime.now(UTC),
        error=error,
        cause_code=TurnCause.BRIEF,
    )
    session.add(turn)
    session.flush()
    return turn


def _hard_stopped(
    session: DbSession, project: Project, environment: Environment
) -> Item:
    """A work item a usage halt's hard stop stopped: by Pilot, its nudge owed
    (DB 269)."""
    stopped = _work(session, project, environment, SessionState.STOPPED)
    run = session.get_one(models.Session, stopped.id)
    run.stopped_at = run.nudge_owed_at = datetime(2026, 10, 24, 9, 5, tzinfo=UTC)
    run.stopped_by_user_id = _pilot(session).id
    session.flush()
    return stopped


def _halted_end(
    session: DbSession,
    project: Project,
    environment: Environment,
    result: str = "halted: before the camp's gate",
) -> Item:
    """A work item whose turn ended on `result`, its `halted:` line, just now:
    `idle`, open, its nudge owed (DB 232)."""
    halted = _work(session, project, environment, SessionState.IDLE)
    run = session.get_one(models.Session, halted.id)
    turn = _turn(session, run, 1)
    session.add(
        SessionRecord(
            session_id=run.id,
            seq=1,
            turn_id=turn.id,
            kind_code=RecordKind.RESULT,
            payload={"outcome": "success", "isError": False, "result": result},
            raw_offset=1,
            controller_session="claude-1",
        )
    )
    run.nudge_owed_at = turn.ended_at
    session.flush()
    return halted


def _wait(session: DbSession, project: Project, run: models.Session) -> Item:
    wait = Item(
        project_id=project.id,
        seq=_next_seq(session, project),
        kind_code="timed_wait",
        title="The site opens",
        created_by_session_id=run.id,
    )
    session.add(wait)
    session.flush()
    session.add(
        Wait(
            id=wait.id,
            kind_code="timed_wait",
            due_at=datetime.now(UTC) + timedelta(hours=1),
        )
    )
    session.flush()
    return wait


def _next_seq(session: DbSession, project: Project) -> int:
    return (
        max(
            session.scalars(select(Item.seq).where(Item.project_id == project.id)),
            default=0,
        )
        + 1
    )


def _bear(
    container: ServiceContainer,
    project: Project,
    run: models.Session,
    kind: str,
    title: str,
    text: str,
) -> Item:
    return container.document_service().bear_item(project, kind, title, run, text)


def _document(session: DbSession, item: Item) -> Document:
    return session.get_one(Document, item.id)


def _save(
    container: ServiceContainer,
    session: DbSession,
    project: Project,
    item: Item,
    environment: Environment,
    run: models.Session,
    text: str,
) -> None:
    """A clean save of the item's file by `run` in its turn, which it is then
    writing."""
    turn_in_flight(session, run)
    document = _document(session, item)
    ingested = container.ingest_service().ingest(
        tree_path(project, document.path),
        text.encode(),
        container.tree_service().hash(project, document),
        environment,
        run,
    )
    assert not ingested.held, ingested.faults


def _versions(
    session: DbSession, item: Item, cause: VersionCause
) -> list[DocumentVersion]:
    return list(
        session.scalars(
            select(DocumentVersion)
            .where(
                DocumentVersion.document_id == item.id,
                DocumentVersion.cause_code == cause,
            )
            .order_by(DocumentVersion.number)
        )
    )


def _file(
    filename: str, content: bytes, content_type: str = "text/markdown"
) -> InventedFileSchema:
    return InventedFileSchema.model_validate(
        {
            "title": filename.split(".")[0].capitalize(),
            "filename": filename,
            "content_type": content_type,
            "content": base64.b64encode(content).decode(),
        }
    )


ASKED = datetime(2026, 9, 24, 14, 2, tzinfo=UTC)


REPLIED = datetime(2026, 9, 24, 14, 21, tzinfo=UTC)


def _items(container: ServiceContainer, project: Project) -> list[dict[str, Any]]:
    timeline = container.timeline_service().timeline(project.id)
    items: list[dict[str, Any]] = timeline.model_dump(mode="json")["items"]
    return items


def _ben(container: ServiceContainer) -> User:
    return put_person(container, "ben", "Ben Example")


def _stamp(at: datetime) -> str:
    return at.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _registered(
    container: ServiceContainer,
    session: DbSession,
    project: Project,
    run: models.Session,
    name: str,
    text: str,
) -> Item:
    """A document `run` registered as `<name>.md`, read at its run's end."""
    documents = container.document_service()
    item = documents.register(project, run, f"/work/Camp/docs/{name}.md").item
    documents.publish_read(_document(session, item), text, run.id)
    return item


def _blocks(entry: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """The entry's blocks by their local ids."""
    return {
        part["block"]["id"]: part["block"]
        for part in entry["body"]
        if part["type"] == "block"
    }


def _pilot(session: DbSession) -> User:
    return session.scalars(select(User).where(User.handle == "agent")).one()


def _read(container: ServiceContainer, item: Item) -> dict[str, Any]:
    read: dict[str, Any] = (
        container.timeline_service().item_document(item.id).model_dump(mode="json")
    )
    return read


_SURVEY = "# The survey\n\nNine of ten want the lake.\n"


"""A document with no block: a report."""


def _entry(camp: Camp, item: Item) -> dict[str, Any]:
    """The item's entry on its project's timeline."""
    return next(
        entry
        for entry in _items(camp.container, camp.project)
        if entry["id"] == str(item.id)
    )
