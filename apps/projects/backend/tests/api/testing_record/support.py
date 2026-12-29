"""The helpers the testing record's tests share."""

import base64
import uuid
from datetime import UTC, datetime
from typing import Any

from dependency_injector import providers
from flask.testing import FlaskClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import models
from app.models import Turn
from app.models.reference import TurnCause
from app.services.chat_close_service import ChatCloseService
from app.services.container import ServiceContainer
from app.services.environment_pool import EnvironmentPool
from app.services.environment_service import EnvironmentService
from app.services.relay_service import RelayService
from app.services.session_start_service import SessionStartService
from app.services.start_gate import WorkSlots
from app.services.turn_end_read_service import TurnEndReadService
from tests.support.supervisor import Supervise

PEOPLE = "/api/projects/testing/people"


SERVICE_USERS = "/api/projects/testing/service-users"


FLEET = {"handle": "fleet", "name": "KubeCoder fleet", "subject": "subject-fleet"}


ENVIRONMENTS = "/api/projects/testing/environments"


PROJECTS = "/api/projects/testing/projects"


ARCHIVE = "/api/projects/testing/projects/archive"


BRING_BACK = "/api/projects/testing/projects/bring-back"


STORE_UPDATE = "/api/projects/testing/store-update"


SCENARIOS = "/api/projects/testing/scenarios"


WALKS = "/api/projects/testing/walks"


TASKS = [{"id": "build", "title": "Build the camp", "status": "pending"}]


AT = "2026-10-20T09:00:00Z"


def _count(session: Session, model: Any) -> int:
    return session.scalar(select(func.count()).select_from(model)) or 0


def _items_path(project_id: uuid.UUID | str) -> str:
    return f"{PROJECTS}/{project_id}/items"


def _saves_path(item_id: uuid.UUID | str) -> str:
    return f"/api/projects/testing/items/{item_id}/saves"


def _attachments_path(item_id: uuid.UUID | str) -> str:
    return f"/api/projects/testing/items/{item_id}/attachments"


def _draft_attachments_path(project_id: uuid.UUID | str) -> str:
    return f"{PROJECTS}/{project_id}/attachments"


def _turn_ends_path(project_id: uuid.UUID | str) -> str:
    return f"{PROJECTS}/{project_id}/turn-ends"


def _document_saves_path(project_id: uuid.UUID | str, document: str) -> str:
    return f"{PROJECTS}/{project_id}/{document}/saves"


def _done_path(item_id: uuid.UUID | str) -> str:
    return f"/api/projects/testing/items/{item_id}/done"


def _work_path(project_id: uuid.UUID | str) -> str:
    return f"{PROJECTS}/{project_id}/work"


def _registrations_path(item_id: uuid.UUID | str) -> str:
    return f"/api/projects/testing/items/{item_id}/registrations"


def _progress_path(item_id: uuid.UUID | str) -> str:
    return f"/api/projects/testing/items/{item_id}/progress"


def _debrief_path(item_id: uuid.UUID | str) -> str:
    return f"/api/projects/testing/items/{item_id}/debrief"


def _notable_path(item_id: uuid.UUID | str) -> str:
    return f"/api/projects/testing/items/{item_id}/notable"


def _worker_attachments_path(item_id: uuid.UUID | str) -> str:
    return f"/api/projects/testing/items/{item_id}/worker-attachments"


def _writer_questions_path(item_id: uuid.UUID | str) -> str:
    return f"/api/projects/testing/items/{item_id}/writer-questions"


def _clarification_path(item_id: uuid.UUID | str) -> str:
    return f"/api/projects/testing/items/{item_id}/clarification"


def _notes_path(item_id: uuid.UUID | str) -> str:
    return f"/api/projects/testing/items/{item_id}/notes"


def _alerts_path(item_id: uuid.UUID | str) -> str:
    return f"/api/projects/testing/items/{item_id}/alerts"


def _chat_answers_path(project_id: uuid.UUID | str) -> str:
    return f"/api/projects/testing/projects/{project_id}/chat/answers"


def _chat_cancellations_path(project_id: uuid.UUID | str) -> str:
    return f"/api/projects/testing/projects/{project_id}/chat/cancellations"


def _chat_stops_path(project_id: uuid.UUID | str) -> str:
    return f"/api/projects/testing/projects/{project_id}/chat/stops"


def _chat_finish_path(project_id: uuid.UUID | str) -> str:
    return f"/api/projects/testing/projects/{project_id}/chat/finish"


def _waits_path(project_id: uuid.UUID | str) -> str:
    return f"{PROJECTS}/{project_id}/waits"


def _wait_run_path(item_id: uuid.UUID | str) -> str:
    return f"/api/projects/testing/waits/{item_id}/run"


def _wait_close_path(item_id: uuid.UUID | str) -> str:
    return f"/api/projects/testing/waits/{item_id}/close"


TRACKER_EVENTS = "/api/projects/testing/tracker-events"


DUE = "/api/projects/testing/waits/due"


WORK_REPO = "example/Camp"


WORK = {
    "repo": WORK_REPO,
    "title": "Building the camp",
    "brief": "Build the camp.",
    "cwd": "/work/Camp",
}


def _file(filename: str, data: bytes, **fields: Any) -> dict[str, Any]:
    return {
        "title": "Sketch",
        "filename": filename,
        "content_type": "text/markdown",
        "content": base64.b64encode(data).decode(),
        **fields,
    }


def _make(client: FlaskClient, **spec: Any) -> str:
    spec.setdefault("members", ["ada"])
    response = client.post(PROJECTS, json=spec)
    assert response.status_code == 201, response.get_json()
    project_id: str = response.get_json()["id"]
    return project_id


def _place(client: FlaskClient, project_id: str, kind: str, text: str) -> str:
    response = client.post(
        _items_path(project_id),
        json={"kind": kind, "title": "Which tent?", "text": text},
    )
    assert response.status_code == 201, response.get_json()
    item_id: str = response.get_json()["id"]
    return item_id


def _timeline(client: FlaskClient, project_id: str) -> list[dict[str, Any]]:
    response = client.get(f"/api/projects/ui/projects/{project_id}/timeline")
    assert response.status_code == 200, response.get_json()
    items: list[dict[str, Any]] = response.get_json()["items"]
    return items


def _timeline_item(
    client: FlaskClient, project_id: str, item_id: str
) -> dict[str, Any]:
    return next(item for item in _timeline(client, project_id) if item["id"] == item_id)


def _within(actual: Any, expected: Any) -> bool:
    """Whether `actual` holds `expected`: a mapping's keys that `expected`
    names, compared the same way, and anything else equal."""
    if isinstance(expected, dict):
        return isinstance(actual, dict) and all(
            key in actual and _within(actual[key], value)
            for key, value in expected.items()
        )
    return bool(actual == expected)


PILOT = {
    "kind": "agent",
    "handle": "agent",
    "name": "Pilot",
    "initials": "P",
    "avatar_slot": None,
}


def _starts(
    container: ServiceContainer, supervise: Supervise, *, controller_configured: bool
) -> SessionStartService:
    """The session starts, on a supervisor of their own whose loops never run."""
    supervisor, _ = supervise(container)
    environments = EnvironmentService(
        container=container,
        stop_after_seconds=1800,
    )
    pool = EnvironmentPool(
        container=container,
        supervisor=supervisor,
        environment_service=environments,
        delete_after_seconds=604800,
    )
    slots = WorkSlots(work_max=3, project_max=3)
    container.turn_end_read_service.override(
        providers.Object(
            TurnEndReadService(
                container=container,
                supervisor=supervisor,
                session_streams=container.session_stream_service(),
            )
        )
    )
    return SessionStartService(
        container=container,
        supervisor=supervisor,
        session_streams=container.session_stream_service(),
        environment_service=environments,
        environment_pool=pool,
        relay_service=RelayService(
            container=container,
            supervisor=supervisor,
            session_streams=container.session_stream_service(),
            environment_service=environments,
            work_slots=slots,
            pilot_server=container.pilot_server(),
            chat_closes=ChatCloseService(
                container=container,
                supervisor=supervisor,
                session_streams=container.session_stream_service(),
                close_after_seconds=3300,
            ),
        ),
        controller_outage=container.controller_outage(),
        work_slots=slots,
        usage_halts=container.usage_halts(),
        pilot_server=container.pilot_server(),
        controller_configured=controller_configured,
        environment_store=container.environment_store(),
    )


# A fixed id that names no row: it lands in the test ids, which every xdist
# worker must collect alike.
NO_ROW = uuid.UUID("00000000-0000-4000-8000-000000000000")


def _standalone_close_path(chat_id: uuid.UUID) -> str:
    return f"/api/projects/testing/standalone-chats/{chat_id}/close"


REGISTERED = "/work/Camp/docs/refinement.md"


def _turn_in_flight(session: Session, run: models.Session) -> Turn:
    """The work item's brief, sent and not ended."""
    turn = Turn(
        session_id=run.id,
        seq=1,
        message="Build the camp.",
        started_at=datetime.now(UTC),
        cause_code=TurnCause.BRIEF,
    )
    session.add(turn)
    session.flush()
    return turn


QUESTIONED = "```question id=Q1\n```\n\n```question id=Q2\n```\n"
