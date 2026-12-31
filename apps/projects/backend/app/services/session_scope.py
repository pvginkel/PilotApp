"""What a Session's headless create is handed (TD §4.2, §4.5; F50, F84, F5.5;
design 3 §12; DB decision 57, assertion 244; D067), derived in one place from
the Session's columns and its use's scope (`SessionUse.scope`), for every
create of it alike: the start loop's from the Session's rows and the relay's
re-create of a gone controller session. No column holds it.

A brain session on no project reads only (`reading_scope`; F181.2, F181.3):
the box of a finished project's chat, with no project's folder, which any use
on no project takes, a Pilot chat's the first."""

from dataclasses import dataclass
from typing import Any

from sqlalchemy.orm import Session

from app.models import Session as AgentSession
from app.models.reference import Surface
from app.services.controller_session_shapes import HeadlessCreateRequest
from app.services.session_use import Box, Scope, SessionUse

STORE_REPO = "/work/PilotProjects"
"""The store repo's root: every brain session's cwd (design 3 §12)."""

SESSION_VARIABLE = "PILOT_SESSION"
"""The `env` entry naming a brain session's Session, which the store's hooks
take the write lock of its project folder with, so that its saves are
credited to it; with no `PILOT_PROJECT` beside it, they take none."""

GRANTS_FILE = f"{STORE_REPO}/rules/grants.md"
"""The store's grants, in its checkout: a work item's brief takes the text its
project's switch selects from it."""


@dataclass(frozen=True)
class ScopedCreate:
    """A Session's headless create, and the surface Pilot's server hands it."""

    request: HeadlessCreateRequest
    surface: Surface | None
    """Its use's: a work item's `pilot-work`, a chat's and a job's
    `pilot-store`, never both (F84); none for a brain session of a finished
    project, which reads only (F5.5)."""


def scoped_create(db: Session, session: AgentSession, use: SessionUse) -> ScopedCreate:
    """The Session's create as its rows have it: its cwd, the conversation it
    resumes, its agent, model and effort, boxed as its use `use` scopes it
    (F50), its cwd read-only and its use's folders writable, with its use's
    surface."""
    request = HeadlessCreateRequest(
        cwd=session.cwd,
        resume=session.conversation_id,
        agent=session.agent,
        model=session.model,
        reasoning_effort=session.reasoning_effort,
    )
    scope = use.scope(db, session)
    if scope.box is None:
        return ScopedCreate(request, scope.surface)
    box: dict[str, Any] = {"sandbox_read_only_cwd": True, "env": list(scope.box.env)}
    if scope.box.writable:
        box["sandbox_writable_dirs"] = list(scope.box.writable)
    return ScopedCreate(request.model_copy(update=box), scope.surface)


def reading_scope(session: AgentSession) -> Scope:
    """The scope of a brain session on no project, which reads only, boxed as
    a finished project's chat is (F181.2, F5.5): nothing under `/work` it
    writes, its cwd read-only, its home and `/tmp` writable, no surface; its
    `env` naming its Session alone, and no project."""
    return Scope(Box((f"{SESSION_VARIABLE}={session.id}",)), None)
