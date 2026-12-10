"""What a Session's headless create is handed, derived in one place from its
columns and its use's scope, of each of the project's uses and of one on no
project (TD §4.2, §4.5; F50, F84, F5.5; design 3 §12; design 7 decision 2; DB
decision 57, assertion 244; D067; V05, V13, V27)."""

import pytest
from sqlalchemy import text as sql
from sqlalchemy.orm import Session as DbSession

from app import models
from app.models import Project
from app.models.reference import ProjectState, SessionState, Surface, WorkTrigger
from app.services.container import ServiceContainer
from app.services.controller_client import HeadlessCreateRequest
from app.services.session_scope import ScopedCreate, scoped_create
from app.services.session_use import SessionUse
from tests.support.uses import ProbeUse, probe_session

COLUMNS = HeadlessCreateRequest(
    cwd="/work/Example",
    resume="conversation-1",
    agent="worker",
    model="model-1",
    reasoning_effort="high",
)
"""The create `_session`'s columns make."""


def _session(db: DbSession, project: Project, kind: str) -> models.Session:
    run = models.Session(
        project_id=project.id,
        kind_code=kind,
        cwd="/work/Example",
        conversation_id="conversation-1",
        agent="worker",
        model="model-1",
        reasoning_effort="high",
        token_hash="1" * 64,
        state_code=SessionState.STARTING,
    )
    db.add(run)
    db.flush()
    return run


def _job(
    container: ServiceContainer, project: Project, trigger: WorkTrigger
) -> models.Session:
    """A job's Session placed with its Work of trigger `trigger`."""
    run = _session(container.db_session(), project, "job")
    container.record_service().place_work(project, run, "A job", trigger=trigger)
    return run


def _use(container: ServiceContainer, run: models.Session) -> SessionUse:
    """The Session's use, as the container's lookup finds it."""
    return container.session_uses().of(run)


def _brain(container: ServiceContainer, project: Project, kind: str) -> models.Session:
    """A chat's Session, or a wait's run, whose create keeps Claude Code's
    own prompt cache."""
    if kind == "chat":
        return _session(container.db_session(), project, "chat")
    return _job(container, project, WorkTrigger.WAIT_FIRED)


class TestScopedCreate:
    def test_a_work_items_create_is_its_columns_and_pilot_work(
        self, session: DbSession, container: ServiceContainer, project: Project
    ) -> None:
        run = _session(session, project, "work")

        assert scoped_create(session, run, _use(container, run)) == ScopedCreate(
            COLUMNS, Surface.WORK
        )

    @pytest.mark.parametrize("kind", ["chat", "job"])
    def test_a_brain_sessions_create_is_boxed_to_its_projects_folder(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        kind: str,
    ) -> None:
        project.state_code, project.slug = ProjectState.OPEN, "soup-club"
        run = _brain(container, project, kind)

        assert scoped_create(session, run, _use(container, run)) == ScopedCreate(
            COLUMNS.model_copy(
                update={
                    "sandbox_read_only_cwd": True,
                    "sandbox_writable_dirs": ["/work/Projects/soup-club"],
                    "env": [
                        "PILOT_PROJECT=/work/Projects/soup-club",
                        f"PILOT_SESSION={run.id}",
                    ],
                }
            ),
            Surface.STORE,
        )

    def test_a_drafts_brain_session_writes_its_drafts_folder(
        self, session: DbSession, container: ServiceContainer, project: Project
    ) -> None:
        run = _session(session, project, "chat")

        request = scoped_create(session, run, _use(container, run)).request

        folder = f"/work/Projects/draft-{project.number}"
        assert request.sandbox_writable_dirs == [folder]
        assert request.env == [f"PILOT_PROJECT={folder}", f"PILOT_SESSION={run.id}"]

    @pytest.mark.parametrize("kind", ["chat", "job"])
    def test_a_finished_projects_brain_session_reads_only_with_no_surface(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        kind: str,
    ) -> None:
        project.state_code, project.slug = ProjectState.FINISHED, "soup-club"
        run = _brain(container, project, kind)

        assert scoped_create(session, run, _use(container, run)) == ScopedCreate(
            COLUMNS.model_copy(
                update={
                    "sandbox_read_only_cwd": True,
                    "env": [
                        "PILOT_PROJECT=/work/Projects/soup-club",
                        f"PILOT_SESSION={run.id}",
                    ],
                }
            ),
            None,
        )

    def test_a_finished_projects_work_item_keeps_its_columns_and_pilot_work(
        self, session: DbSession, container: ServiceContainer, project: Project
    ) -> None:
        project.state_code, project.slug = ProjectState.FINISHED, "soup-club"
        run = _session(session, project, "work")

        assert scoped_create(session, run, _use(container, run)) == ScopedCreate(
            COLUMNS, Surface.WORK
        )

    def test_the_projects_state_is_read_as_the_database_has_it(
        self, session: DbSession, container: ServiceContainer, project: Project
    ) -> None:
        """A re-create in a transaction that read the project before its
        Finish committed takes the finished scope (V27)."""
        project.state_code, project.slug = ProjectState.OPEN, "soup-club"
        run = _session(session, project, "chat")
        session.execute(
            sql("UPDATE projects SET state_code = 'finished' WHERE id = :id"),
            {"id": project.id},
        )

        scoped = scoped_create(session, run, _use(container, run))

        assert (scoped.surface, scoped.request.sandbox_writable_dirs) == (None, None)

    @pytest.mark.parametrize("state", [ProjectState.OPEN, ProjectState.FINISHED])
    def test_a_use_on_no_project_creates_with_its_columns_alone(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        probe_use: ProbeUse,
        state: ProjectState,
    ) -> None:
        """Its Session's Project, which the column still names, boxes it
        nowhere (F184.4)."""
        project.state_code, project.slug = state, "soup-club"
        run = probe_session(session, project)

        assert scoped_create(session, run, _use(container, run)) == ScopedCreate(
            COLUMNS, None
        )
