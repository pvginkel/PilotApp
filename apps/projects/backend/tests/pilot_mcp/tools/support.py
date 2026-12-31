"""The helpers the MCP tools' tests share."""

import uuid
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
from pilot_scenario import SCENARIO
from pilot_scenario.scenario import HALVING
from sqlalchemy.orm import Session as DbSession
from starlette.applications import Starlette

from app import models
from app.models import Conversation, Document, Environment, Item, Project, Turn, User
from app.models.reference import SessionState, TurnCause
from app.schemas.testing_record import InventedProjectCreateSchema
from app.services.container import ServiceContainer
from pilot_mcp.api import ENVIRONMENT_HEADER, SESSION_HEADER
from pilot_mcp.server import PROJECTS_PATH
from tests.support.adoption import FIRST_MENUS
from tests.support.chats import open_conversation
from tests.support.environments import add_environment
from tests.support.fake_controller import ServedFakeController
from tests.support.pilot_mcp import (
    CALLER_ENVIRONMENT,
    PROJECTS_HEADERS,
    ApiRoutes,
    RecordedCredential,
    app_with_projects,
    call,
    mcp_session,
    running_session,
)

PATH = "/work/Example/docs/refinement.md"


TEXT = "Two options for the camp.\n\n```question id=Q1\n```\n"


def _file(
    fake_controller: ServedFakeController,
    environment: Environment,
    path: str = PATH,
    text: str = TEXT,
) -> None:
    fake_controller.add_environment(environment.id)
    fake_controller.put_file(environment.id, path, text.encode())


def _refusal(routes: ApiRoutes, tool: str) -> str:
    """The tool's error the route's last refusal makes: its `error` whole."""
    _, answer = routes.calls[-1]
    assert answer.is_error
    return f"Error executing tool {tool}: {answer.json()['error']}"


_PUBLISHED = [
    {"code": "P1.code", "label": "P1 · the client", "state": "done"},
    {"code": "test", "label": "Test"},
]


_WHY = "The reviewer found the migration's downgrade left the column"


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


REGISTERED = "/work/Example/docs/survey.md"


REGISTERED_TEXT = """---
title: Camp survey
---

```question id=Q1
```

```question id=Q2
```
"""


def _decision(
    session: DbSession, container: ServiceContainer, brain: models.Session
) -> Item:
    """A decision the brain added, committed."""
    project = session.get_one(models.Project, brain.project_id)
    item = container.document_service().bear_item(
        project, "decision", "Which tent?", brain, DECISION
    )
    session.commit()
    return item


def _registered_document(
    session: DbSession,
    container: ServiceContainer,
    project: models.Project,
    environment: Environment,
) -> Item:
    """A document a worker registered, read at its run's end, committed."""
    worker = models.Session(
        project_id=project.id,
        environment_id=environment.id,
        kind_code="work",
        cwd="/work/Example",
        token_hash="3" * 64,
        state_code=SessionState.IDLE,
    )
    session.add(worker)
    session.flush()
    documents = container.document_service()
    item = documents.register(project, worker, REGISTERED).item
    documents.publish_read(
        session.get_one(Document, item.id), REGISTERED_TEXT, worker.id
    )
    session.commit()
    return item


def _job(
    session: DbSession,
    container: ServiceContainer,
    project: models.Project,
    environment: Environment,
) -> models.Session:
    """The project's job, running, whose bearer is `TOKEN`, its turn in
    flight."""
    job = running_session(session, container, project, environment, kind="job")
    session.add(
        Turn(
            session_id=job.id,
            seq=1,
            message="Pre-rule.",
            started_at=datetime.now(UTC),
            cause_code=TurnCause.BRIEF,
        )
    )
    session.commit()
    return job


def _make(container: ServiceContainer, **spec: Any) -> models.Project:
    spec.setdefault("members", ["ada"])
    return container.test_data_service().project(
        InventedProjectCreateSchema.model_validate(spec)
    )


def _adopted(container: ServiceContainer) -> models.Project:
    """The adopted Project of an invented group, as a publication that first
    names the group makes it, by the service user the surface calls as."""
    project_id = container.adoption_service().adopt(
        FIRST_MENUS, "The first menus", "The menus Ada wrote by hand."
    )
    return container.db_session().get_one(models.Project, project_id)


async def _ask(app: Starlette, tool: str, arguments: dict[str, Any]) -> Any:
    """One call to `pilot-projects` as a session's entry makes it."""
    return await call(app, tool, arguments, PROJECTS_HEADERS, path=PROJECTS_PATH)


async def _ask_each(app: Starlette, tool: str, *asks: dict[str, Any]) -> list[Any]:
    """Calls to one tool of `pilot-projects`, one after another, in one
    session of the app, which serves one."""
    async with mcp_session(app, PROJECTS_HEADERS, PROJECTS_PATH) as (session, _):
        return [await session.call_tool(tool, arguments) for arguments in asks]


def _numbered(lines: list[str], first: int = 1) -> str:
    return "".join(f"{number}: {line}\n" for number, line in enumerate(lines, first))


def _canned(answer: dict[str, Any], credential: RecordedCredential) -> Starlette:
    """The app with its projects surface, whose API answers every call with
    `answer`: a list longer than a suite's project holds."""
    return app_with_projects(
        httpx.MockTransport(lambda request: httpx.Response(200, json=answer)),
        credential,
    )


STOCK = "How is the stock going?"


AUTOMATION = "example-automation-9f8e7d"


ANOTHERS_HEADERS = PROJECTS_HEADERS | {
    ENVIRONMENT_HEADER: AUTOMATION,
    SESSION_HEADER: "nightly",
}


"""What a session in another environment sends."""


NO_ENVIRONMENT = {"Authorization": PROJECTS_HEADERS["Authorization"]}


"""What an entry that names no caller sends."""


def _talk(
    db: DbSession,
    project: models.Project,
    opener: User,
    environment: str = CALLER_ENVIRONMENT,
    **spec: Any,
) -> models.Session:
    """A conversation `opener` opened from `environment`, its first turn
    ended. Committed, so that a refused call's rollback keeps it."""
    caller = db.get(Environment, environment)
    if caller is None:
        caller = add_environment(db, environment, environment)
        db.add(caller)
        db.flush()
    run = open_conversation(db, project, caller, opener=opener, **spec)
    db.commit()
    return run


async def _ask_as(
    routes: ApiRoutes,
    credential: RecordedCredential,
    headers: dict[str, str],
    tool: str,
    arguments: dict[str, Any],
) -> Any:
    """One call to `pilot-projects` from the caller `headers` names, through
    an app of its own on the same API: an app serves one session."""
    return await call(
        app_with_projects(routes, credential),
        tool,
        arguments,
        headers,
        path=PROJECTS_PATH,
    )


def _stamp(at: datetime) -> str:
    """A time as the API writes it."""
    return at.isoformat().replace("+00:00", "Z")


def _standing(db: DbSession, run_id: uuid.UUID, **moved: Any) -> dict[str, Any]:
    """The conversation as the surface answers it, read from the rows."""
    run = db.get_one(models.Session, run_id, populate_existing=True)
    row = db.get_one(Conversation, run_id, populate_existing=True)
    return {
        "id": str(run_id),
        "project": str(row.project_id),
        "environment": row.caller_environment_id,
        "session": row.caller_session,
        "opened_at": _stamp(run.created_at),
        "closed_at": None if row.closed_at is None else _stamp(row.closed_at),
        "close_cause": row.close_cause_code,
        "turns": run.turns,
        "running": False,
    } | moved


def _never_was(tool: str, conversation_id: uuid.UUID) -> str:
    """The tool's error for a conversation no id names."""
    return f"Error executing tool {tool}: Conversation {conversation_id} was not found"


SUPPER_UNTIL = datetime(2026, 11, 12, 11, 30, tzinfo=UTC)


"""The invented scenario's last moment, in quota week 46."""


GATHERED = SUPPER_UNTIL + timedelta(minutes=5)


"""The collector's last walk."""


AS_OF = "2026-11-12T12:35:00+01:00"


_ITS_SESSION_ALONE = replace(
    SCENARIO, units=(), sessions=(replace(HALVING, unit=None),)
)


"""The scenario's Pilot session alone, in no unit of work."""


@dataclass(frozen=True)
class Supper:
    """The invented scenario on two projects: `recipes` holds the whole of
    it, its Pilot session `halving` with its main thread `thread`, and a
    second run of that session, `again`; `club` holds a third run, `clubs`.
    The errand and its leg, the stew, are `recipes`' alone, and the gears'
    thread, run by hand, is the adopted project `rides`'."""

    recipes: Project
    club: Project
    rides: Project
    halving: models.Session
    again: models.Session
    clubs: models.Session
    thread: models.Transcript
    errand: models.WorkUnit
    stew: models.WorkUnit


def _token(dimension: str, value: object) -> str:
    return f"{dimension}:{value}"


def _query(routes: ApiRoutes) -> tuple[str, list[tuple[str, str]]]:
    """The path of the one call the tool made, and its query's values in
    their order."""
    [(request, answer)] = routes.calls
    assert request.method == "GET"
    return request.url.path, list(request.url.params.multi_items())


def _passed_on(routes: ApiRoutes, result: Any) -> None:
    """The tool's answer is its route's, as the route words it."""
    [(_, answer)] = routes.calls
    assert answer.status_code == 200
    assert result.structuredContent == answer.json()


SECTIONS = ("now", "figures", "timeline", "problems")


def _near(key: uuid.UUID) -> str:
    """A key one letter off `key`."""
    written = str(key)
    return written[:-1] + ("0" if written[-1] != "0" else "1")
