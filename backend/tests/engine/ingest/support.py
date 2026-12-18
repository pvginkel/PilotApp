"""The helpers the ingest's tests share."""

import json
import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.database import scoped_session
from app.engine.ingest import Ingested
from app.models import (
    Document,
    DocumentVersion,
    Environment,
    PlanTask,
    Project,
    SaveError,
)
from app.models.reference import ErrorKind, ProjectState, TaskStatus, VersionCause
from app.services.container import ServiceContainer

DRAFT = "---\ntitle: Badge colours\n---\n\nWhich colours for the badges?\n"


RETITLED = "---\ntitle: Badge palette\n---\n\nWhich colours for the badges?\n"


BROKEN = "```decision id=D1\noptions:\n  - Dome\n"


UNANSWERED = """---
title: Which tent?
---

```decision id=D1
options:
  - Dome
  - Tunnel
```
"""


ANSWERED = """---
title: Which tent?
---

```decision id=D1
options:
  - Dome
  - Tunnel
answer: Dome
by: ada
at: 2026-10-12T09:40:00Z
```
"""


HANDBOOK = """Keep it short.

```decision id=D1
options:
  - Dome
  - Tunnel
```
"""


TENT_FRONT_MATTER = "---\ntitle: Which tent?\n---\n"


FROZEN = "block D1 reverted: answered by a person"


PLAN = (
    json.dumps(
        {
            "ticket": "MD-8",
            "repo": "pvginkel/MyDownloads",
            "tasks": [
                {
                    "id": "fix",
                    "title": "Fix the client for v4",
                    "status": "in_progress",
                    "notes": [],
                }
            ],
            "notes": [],
            "highest_note_number": 0,
            "highest_task_number": 0,
        },
        indent=2,
    )
    + "\n"
)


"""A plan as the engine renders it."""


MISSPELT_PLAN = '{"tickets": "MD-9"}\n'


def _ingest(
    container: ServiceContainer,
    path: str,
    content: str | bytes,
    environment: Environment,
    base: str | None = None,
    session: models.Session | None = None,
) -> Ingested:
    data = content.encode() if isinstance(content, str) else content
    with scoped_session(container):
        return container.ingest_service().ingest(path, data, base, environment, session)


def _bear_draft(container: ServiceContainer, project: Project, text: str) -> Document:
    with scoped_session(container):
        return container.document_service().bear_draft(project, text)


def _errors(session: DbSession) -> list[tuple[str, str, ErrorKind, int | None, str]]:
    return [
        (error.environment_id, error.path, error.kind_code, error.line, error.message)
        for error in session.scalars(select(SaveError).order_by(SaveError.id))
    ]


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


def _versions(
    session: DbSession, document: Document
) -> list[tuple[int, VersionCause, str | None, uuid.UUID | None]]:
    """The document's Versions in order: number, cause, text and Session."""
    return [
        (version.number, version.cause_code, version.text, version.session_id)
        for version in session.scalars(
            select(DocumentVersion)
            .where(DocumentVersion.document_id == document.id)
            .order_by(DocumentVersion.number)
        )
    ]


def _open(session: DbSession, project: Project, slug: str) -> None:
    project.slug = slug
    project.state_code = ProjectState.OPEN
    session.flush()
