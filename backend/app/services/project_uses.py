"""What the project's four uses share (design 7 decision 5): a Session of
theirs works one Project, and its brain sessions, a chat's, a conversation's
and a job's, are boxed to its folder in the store (TD §4.2, §4.5; F50, F84,
F5.5; design 3 §12; D067). A work item's and a job's start is held while
their Project is paused, and the Blocks a move of theirs hands to a person
are their Project's (`handing`). A send, a resume and a turn's end take
their Project's row before their Session's (the lock order), and what the
browsers are told of them is their Project's. A chat's and a conversation's
close is written on its own row and moves its Project's `chat.md`.

No column holds the box: a Chat closes when its Project finishes or reopens,
so the Project's state at a create is the state its chat was opened under.
"""

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engine.bus import ProjectChanged
from app.engine.paths import folder
from app.engine.views import ViewService, shows_in_chat
from app.exceptions import RecordNotFoundException
from app.models import Chat, Conversation, Project
from app.models import Session as AgentSession
from app.models.reference import CloseCause, ProjectState, RecordKind
from app.schemas.timeline import HeldReason
from app.services.handing import Sides, sides
from app.services.session_use import Box, Scope, kind_surface

if TYPE_CHECKING:
    from app.services.container import ServiceContainer

PROJECTS = "/work/Projects"
"""The store's tree, `pilot-sync`'s root, a folder per project under it."""

PROJECT_VARIABLE = "PILOT_PROJECT"
"""The `env` entry naming a brain session's project folder, which `pilot.py`
reads (design 3 §12)."""

BRAIN_GATE = frozenset({HeldReason.STORE_UPDATE, HeldReason.CONTROLLER_UNREACHABLE})
"""The gate's reasons that can hold a project's chat's and a conversation's
start: the store's update and the controller, never its project's pause
(F141.4), a usage halt, the slot or the queue."""

SESSION_VARIABLE = "PILOT_SESSION"
"""The `env` entry naming a brain session's Session, which the store's hooks
take the write lock of its project folder with, so that its saves are
credited to it."""


def project_id_of(session: AgentSession) -> uuid.UUID:
    """The Project a Session of the project's uses works, which every
    Session but a `standalone` one does (DB 593)."""
    assert session.project_id is not None
    return session.project_id


def project_folder(project: Project) -> str:
    """The project's folder in the store, absolute."""
    return f"{PROJECTS}/{folder(project)}"


def project_scope(
    db: Session, session: AgentSession, env: tuple[str, ...] = ()
) -> Scope:
    """A brain session's scope, boxed to its Project (F50): its project's
    folder its `PILOT_PROJECT`, its own id its `PILOT_SESSION`, then `env`.
    That folder is the one it writes and its surface its Session Kind's;
    while its Project is finished, it writes none and has no surface (F5.5).
    The Project's state is read as the database has it, so that a re-create
    in a transaction that read it before its Finish committed takes the
    finished scope."""
    project = db.get_one(Project, project_id_of(session), populate_existing=True)
    variables = (
        f"{PROJECT_VARIABLE}={project_folder(project)}",
        f"{SESSION_VARIABLE}={session.id}",
        *env,
    )
    if project.state_code is ProjectState.FINISHED:
        return Scope(Box(variables), None)
    return Scope(Box(variables, (project_folder(project),)), kind_surface(db, session))


def project_paused(db: Session, session: AgentSession) -> bool:
    """Whether the Session's Project is paused, as the database has it."""
    return db.get_one(Project, project_id_of(session), populate_existing=True).paused


def project_sides(db: Session, session: AgentSession) -> Sides:
    """The Blocks of the Session's Project that are Pilot's (`handing.sides`)."""
    return sides(db, project_id_of(session))


def standing(db: Session, project_id: uuid.UUID, *, births: bool) -> Project:
    """The project, its row locked until the transaction ends, so no change
    of its standing interleaves, read as the lock found it. A transaction
    that `births` an Item locks it as `next_seq` does, which then takes no
    stronger lock than the one it holds (the lock order); any other shares
    it.

    Raises:
        RecordNotFoundException: No Project has the id
    """
    project = db.scalars(
        select(Project)
        .where(Project.id == project_id)
        .with_for_update(read=not births)
        .execution_options(populate_existing=True)
    ).one_or_none()
    if project is None:
        raise RecordNotFoundException("Project", str(project_id))
    return project


def lock_project(
    db: Session, session: AgentSession, *, exclusive: bool = False
) -> None:
    """The Session's Project's row, held until the transaction ends and read
    as the lock found it: `FOR KEY SHARE`, or `FOR UPDATE` when `exclusive`,
    for a transaction that may place an Item under it. Taken before the
    Session's row, the lock order of a start, a close and a tool call: an
    insert naming the Project in a foreign key, and an `UPDATE` of a row the
    transaction wrote before, the Session's among them, take the Project's
    row `FOR KEY SHARE`, which a transaction holding it `FOR UPDATE` and
    waiting on the Session deadlocks with."""
    db.scalars(
        select(Project)
        .where(Project.id == project_id_of(session))
        .with_for_update(read=not exclusive, key_share=not exclusive)
        .execution_options(populate_existing=True)
    ).one()


def project_changed(container: "ServiceContainer", session: AgentSession) -> None:
    """Tell the browsers, once the transaction commits, that what the
    Session's Project's screens show moved."""
    container.engine_bus().emit(ProjectChanged(project_id_of(session)))


def timeline_row_moved(
    container: "ServiceContainer", db: Session, session: AgentSession
) -> None:
    """Tell the bus, once the transaction commits, that the timeline of the
    Session's Project, whose row of a work item's or a job's run names the
    Session's state, its environment and its controller session, has a new
    hash: the timeline's as the transaction has it at the call, so called
    after the write. What the screens show of the run moves through
    `work_moved`, so no `ProjectChanged` goes with it."""
    _views(container, db).timeline_hash_moved(
        db.get_one(Project, project_id_of(session))
    )


def transcript_recorded(
    container: "ServiceContainer",
    db: Session,
    session: AgentSession,
    kind: RecordKind,
    payload: Any,
) -> None:
    """A record of `kind` carrying `payload` was written for a chat's or a
    conversation's Session: tell the bus, once the transaction commits, that
    its Project's `chat.md` has a new hash, where the file shows the
    record."""
    if shows_in_chat(kind, payload):
        _views(container, db).chat_moved(db.get_one(Project, project_id_of(session)))


def talk_closed(
    container: "ServiceContainer",
    db: Session,
    talk: Chat | Conversation,
    cause: CloseCause,
    at: datetime,
) -> None:
    """A chat or a conversation closed with `cause` at `at`, under its
    Session's lock: its row written, and the bus told, once the transaction
    commits, that its Project's `chat.md` has a new hash and that what the
    Project's screens show moved."""
    talk.closed_at = at
    talk.close_cause_code = cause
    db.flush()
    _views(container, db).chats_moved(db.get_one(Project, talk.project_id))


def _views(container: "ServiceContainer", db: Session) -> ViewService:
    return ViewService(db, container.engine_bus(), container.closed_chats())
