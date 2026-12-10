"""What the project's four uses share (design 7 decision 5): a Session of
theirs works one Project, and its brain sessions, a chat's, a conversation's
and a job's, are boxed to its folder in the store (TD §4.2, §4.5; F50, F84,
F5.5; design 3 §12; D067).

No column holds the box: a Chat closes when its Project finishes or reopens,
so the Project's state at a create is the state its chat was opened under.
"""

from sqlalchemy.orm import Session

from app.engine.paths import folder
from app.models import Project
from app.models import Session as AgentSession
from app.models.reference import ProjectState
from app.services.session_use import Box, Scope, kind_surface

PROJECTS = "/work/Projects"
"""The store's tree, `pilot-sync`'s root, a folder per project under it."""

PROJECT_VARIABLE = "PILOT_PROJECT"
"""The `env` entry naming a brain session's project folder, which `pilot.py`
reads (design 3 §12)."""

SESSION_VARIABLE = "PILOT_SESSION"
"""The `env` entry naming a brain session's Session, which the store's hooks
take the write lock of its project folder with, so that its saves are
credited to it."""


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
    project = db.get_one(Project, session.project_id, populate_existing=True)
    variables = (
        f"{PROJECT_VARIABLE}={project_folder(project)}",
        f"{SESSION_VARIABLE}={session.id}",
        *env,
    )
    if project.state_code is ProjectState.FINISHED:
        return Scope(Box(variables), None)
    return Scope(Box(variables, (project_folder(project),)), kind_surface(db, session))
