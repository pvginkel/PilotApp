"""The helpers the plan's tests share."""

import json
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.models import Item, PlanNote, PlanNoteReference, PlanTask, Project
from app.services.container import ServiceContainer

TENT = """# Which tent?

```decision id=D1
options:
  - Dome
  - Tunnel
```

```decision id=D2
options:
  - North
  - South
```
"""


MOST_NUMBER = "9223372036854775807"


"""PostgreSQL's highest `bigint`."""


def _save(container: ServiceContainer, project: Project, data: Any) -> list[str]:
    """The messages of a save's faults; `data` is JSON's, or the bytes."""
    content = data if isinstance(data, bytes) else json.dumps(data).encode()
    faults = container.plan_service().save(project, content)
    assert all(
        fault.line is None for fault in faults if "not JSON" not in fault.message
    )
    return [fault.message for fault in faults]


def _tent(
    container: ServiceContainer, project: Project, project_session: models.Session
) -> Item:
    """An item of `project` with the blocks D1 and D2."""
    return container.document_service().bear_item(
        project, "decision", "Which tent?", project_session, TENT
    )


def _rows(session: DbSession, project: Project) -> dict[str, Any]:
    """The plan's rows as a value, to compare before and after."""
    session.flush()
    session.expire_all()
    return {
        "project": (project.ticket, project.repo),
        "tasks": [
            (
                task.task_id,
                task.task_number,
                task.position,
                task.title,
                task.status_code,
                task.removed_at,
            )
            for task in session.scalars(
                select(PlanTask)
                .where(PlanTask.project_id == project.id)
                .order_by(PlanTask.task_id)
            )
        ],
        "notes": [
            (
                note.id,
                note.note_id,
                note.note_number,
                note.plan_task_id,
                note.summary,
                note.content,
                note.deleted_at,
            )
            for note in session.scalars(
                select(PlanNote)
                .where(PlanNote.project_id == project.id)
                .order_by(PlanNote.id)
            )
        ],
        "references": _references(session),
    }


def _references(session: DbSession) -> list[tuple[int, int]]:
    return [
        (reference.plan_note_id, reference.block_id)
        for reference in session.scalars(
            select(PlanNoteReference).order_by(
                PlanNoteReference.plan_note_id, PlanNoteReference.block_id
            )
        )
    ]


def _task(session: DbSession, project: Project, task_id: str) -> PlanTask:
    return session.get_one(PlanTask, (project.id, task_id))


def _plan(**values: Any) -> dict[str, Any]:
    """A save with two tasks, `fix` carrying the note `n1`."""
    return {
        "ticket": "MD-8",
        "repo": "pvginkel/MyDownloads",
        "tasks": [
            {
                "id": "fix",
                "title": "Fix the client for v4",
                "status": "in_progress",
                "notes": [
                    {"id": "n1", "summary": "Ask about the key", "content": "Drop it."}
                ],
            },
            {"id": "verify", "title": "Verify in the app", "status": "pending"},
        ],
        **values,
    }


def _global(note_id: str) -> dict[str, str]:
    """A note of the plan's own, of id `note_id`."""
    return {"id": note_id, "summary": "Sweep", "content": "The fallback."}


def _step(task_id: str) -> dict[str, str]:
    """A task of id `task_id`."""
    return {"id": task_id, "title": "Verify in the app", "status": "pending"}
