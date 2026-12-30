"""The helpers the conversations' tests share."""

import json
import uuid
from collections.abc import Generator
from contextlib import contextmanager
from datetime import datetime
from typing import Any

from dependency_injector import providers
from flask.testing import FlaskClient
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.models import Environment, Project, Turn
from app.models.reference import CloseCause, SessionState
from app.services.caller_environment_service import (
    CALLER_ENVIRONMENT_HEADER,
    CALLER_SESSION_HEADER,
)
from app.services.container import ServiceContainer
from app.services.relay_service import RelayService
from app.services.session_start_service import SessionStartService
from app.services.supervisor import LoopHandle
from app.utils.after_commit import clear_after_commit_callbacks
from tests.support.chats import close_conversation, open_conversation
from tests.support.fake_controller import ServedFakeController, client_of
from tests.support.fake_sidecar import STORE_ENVIRONMENT_ID
from tests.support.starts import configured_starts_and_relays
from tests.support.supervisor import Supervise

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


@contextmanager
def _controller(container: ServiceContainer) -> Generator[ServedFakeController]:
    """The fake controller, `container`'s client on it: the store running in
    it with the store repo's root and the project's folder on its tree."""
    served = ServedFakeController(keepalive_seconds=0.2)
    client_of(container, served)
    served.add_environment(
        STORE_ENVIRONMENT_ID, name="PilotProjects", status="running", exempt=True
    )
    served.put_file(STORE_ENVIRONMENT_ID, f"{STORE_REPO}/CLAUDE.md", b"# Pilot\n")
    served.put_file(STORE_ENVIRONMENT_ID, f"{FOLDER}/plan.json", b"{}")
    try:
        yield served
    finally:
        served.close()


@contextmanager
def _on_starts(
    container: ServiceContainer, supervise: Supervise
) -> Generator[Services]:
    """`container`'s session start and relay with a controller and the store
    configured, on a supervisor of their own whose loops never run."""
    starts, relays = configured_starts_and_relays(container, supervise)
    container.session_start_service.override(providers.Object(starts))
    container.relay_service.override(providers.Object(relays))
    try:
        yield starts, relays
    finally:
        container.relay_service.reset_last_overriding()
        container.session_start_service.reset_last_overriding()


def _says(text: str) -> str:
    """A main-thread `assistant` line of the raw stream, one text."""
    return json.dumps(
        {
            "type": "assistant",
            "parent_tool_use_id": None,
            "message": {
                "role": "assistant",
                "content": [{"type": "text", "text": text}],
            },
        }
    )


def _answered(
    db: DbSession,
    fake: ServedFakeController,
    services: Services,
    run_id: uuid.UUID,
    *texts: str,
) -> None:
    """The start of the conversation run and its first turn ended, Pilot
    having written `texts` in it: idle on its headless session in the
    store."""
    clear_after_commit_callbacks()
    starts, relays = services
    starts.run(run_id, LoopHandle(f"start:{run_id}"))
    clear_after_commit_callbacks()
    run = _read(db, run_id)
    assert run.controller_session is not None
    fake.play(
        STORE_ENVIRONMENT_ID,
        run.controller_session,
        [
            json.dumps({"type": "system", "subtype": "init", "session_id": "thread-1"}),
            *(_says(text) for text in texts),
        ],
    )
    fake.finish(STORE_ENVIRONMENT_ID, run.controller_session, "success", "Done.")
    relays.relay(run_id, LoopHandle(f"relay:{run_id}"))
    clear_after_commit_callbacks()
    assert _read(db, run_id).state_code == SessionState.IDLE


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
