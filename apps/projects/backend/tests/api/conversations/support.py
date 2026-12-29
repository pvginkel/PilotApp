"""The helpers the conversations' tests share."""

import json
import uuid
from datetime import datetime
from typing import Any

from flask.testing import FlaskClient
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.models import Environment, Project, Turn
from app.models.reference import CloseCause
from app.services.caller_environment_service import (
    CALLER_ENVIRONMENT_HEADER,
    CALLER_SESSION_HEADER,
)
from app.services.relay_service import RelayService
from app.services.session_start_service import SessionStartService
from tests.support.chats import close_conversation, open_conversation

CALLER = "example-recipebox-1a2b3c"


CALLER_SESSION = "ui-sweep-triage"


OTHER = "example-automation-9f8e7d"


HEADERS = {CALLER_ENVIRONMENT_HEADER: CALLER, CALLER_SESSION_HEADER: CALLER_SESSION}


OTHERS_HEADERS = {CALLER_ENVIRONMENT_HEADER: OTHER, CALLER_SESSION_HEADER: "nightly"}


WORDS = "How is the stock going?"


STORE_REPO = "/work/PilotProjects"


FOLDER = "/work/Projects/soup-club"


ROOT = "/api/projects/conversations"


Services = tuple[SessionStartService, RelayService]


def _sign_in(
    client: FlaskClient, subject: str, roles: tuple[str, ...] = ("editor",)
) -> None:
    response = client.post(
        "/api/projects/testing/auth/session",
        json={"subject": subject, "name": None, "email": None, "roles": list(roles)},
    )
    assert response.status_code == 201, response.get_json()


def _stamp(at: datetime) -> str:
    """A time as the API writes it."""
    return at.isoformat().replace("+00:00", "Z")


def _made(
    db: DbSession, project: Project, caller: Environment, **spec: Any
) -> models.Session:
    """A conversation on the record, committed, so that a refused call's
    rollback keeps it."""
    run = open_conversation(db, project, caller, **spec)
    db.commit()
    return run


def _closed(
    db: DbSession, run: models.Session, at: datetime, cause: CloseCause
) -> None:
    close_conversation(db, run, at, cause)
    db.commit()


def _refusal(response: Any, conversation_id: uuid.UUID) -> dict[str, Any]:
    """A refusal as its caller reads it, but for the request's own id and
    the conversation's: what tells one refusal from another."""
    body = response.get_json()
    del body["correlationId"]
    return json.loads(json.dumps(body).replace(str(conversation_id), "<id>"))


def _read(db: DbSession, run_id: uuid.UUID) -> models.Session:
    return db.get_one(models.Session, run_id, populate_existing=True)


def _turns(db: DbSession) -> int:
    return len(db.scalars(select(Turn)).all())


def _open(client: FlaskClient, **changes: Any) -> Any:
    body = {"address": "soup-club", "words": WORDS} | changes
    return client.post(ROOT, json=body, headers=HEADERS)
