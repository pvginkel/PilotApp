"""The helpers the `pilot-store` routes' tests share."""

from datetime import UTC, datetime
from typing import Any

from sqlalchemy.orm import Session as DbSession

from app import models
from app.models import Document, Environment, Item, Project, Turn
from app.models.reference import SessionState, TurnCause
from app.services.container import ServiceContainer
from app.services.pilot_server import token_hash

ITEMS = "/tools/pilot-store/items"


ATTACHMENTS = "/tools/pilot-store/attachments"


ANSWERS = "/tools/pilot-store/answers"


MARKS = "/tools/pilot-store/marks"


CANCELLATIONS = "/tools/pilot-store/cancellations"


STOPS = "/tools/pilot-store/stops"


FINISH = "/tools/pilot-store/finish"


WRITER_QUESTIONS = "/tools/pilot-store/writer-questions"


NOTES = "/tools/pilot-store/notes"


NOTABLE = "/tools/pilot-store/notable"


ALERTS = "/tools/pilot-store/alerts"


RESEARCHES = "/tools/pilot-store/researches"


TOKEN = "brain-token"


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


REGISTERED_TEXT = """Two asks about the camp.

```question id=Q1
```

```question id=Q2
```
"""


CLAIM = "answer: Pilot does it\nby: agent\nat: 2026-10-12T09:30:00Z\n"


def _bearer(token: str = TOKEN) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _brain(
    db: DbSession,
    project: Project,
    environment: Environment,
    kind: str = "chat",
    state: SessionState = SessionState.RUNNING,
) -> models.Session:
    """A Session of `kind` whose bearer is `TOKEN`, its one Turn in flight."""
    now = datetime.now(UTC)
    run = models.Session(
        project_id=project.id,
        environment_id=environment.id,
        kind_code=kind,
        cwd="/work/PilotProjects",
        token_hash=token_hash(TOKEN),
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


def _decision(
    container: ServiceContainer, project: Project, run: models.Session
) -> Item:
    return container.document_service().bear_item(
        project, "decision", "Which tent?", run, DECISION
    )


def _registered(
    db: DbSession,
    container: ServiceContainer,
    project: Project,
    environment: Environment,
    text: str = REGISTERED_TEXT,
) -> Item:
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
    item = documents.register(project, worker, "/work/Example/survey.md").item
    documents.publish_read(db.get_one(Document, item.id), text, worker.id)
    return item


def _work(
    db: DbSession, container: ServiceContainer, project: Project
) -> models.Session:
    run = models.Session(
        project_id=project.id,
        kind_code="work",
        cwd="/work/Example",
        token_hash=token_hash("work-token"),
        state_code=SessionState.HELD,
        turns=1,
        turn_started_at=datetime.now(UTC),
    )
    db.add(run)
    db.flush()
    db.add(
        Turn(
            session_id=run.id,
            seq=1,
            message="Go.",
            started_at=datetime.now(UTC),
            cause_code=TurnCause.BRIEF,
        )
    )
    container.record_service().place_work(project, run, "Pitching the tent")
    return run


def _error(response: Any) -> str:
    error: str = response.get_json()["error"]
    return error
