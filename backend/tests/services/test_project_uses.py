"""What the project's uses share: the project's folder in the store, and a
brain session's scope boxed to it, read as the database has the project (F50,
F5.5; design 3 §12; D067; V27)."""

from sqlalchemy import text as sql
from sqlalchemy.orm import Session as DbSession

from app import models
from app.models import Project
from app.models.reference import ProjectState, SessionState, Surface
from app.services.project_uses import project_folder, project_scope
from app.services.session_use import Box, Scope


def _session(db: DbSession, project: Project) -> models.Session:
    run = models.Session(
        project_id=project.id,
        kind_code="job",
        cwd="/work/PilotProjects",
        token_hash="1" * 64,
        state_code=SessionState.STARTING,
    )
    db.add(run)
    db.flush()
    return run


class TestProjectFolder:
    def test_it_is_the_folder_under_the_stores_tree(
        self, session: DbSession, project: Project
    ) -> None:
        assert project_folder(project) == f"/work/Projects/draft-{project.number}"
        project.slug = "soup-club"
        assert project_folder(project) == "/work/Projects/soup-club"


class TestProjectScope:
    def test_its_variables_come_first_then_the_uses_own(
        self, session: DbSession, project: Project
    ) -> None:
        project.state_code, project.slug = ProjectState.OPEN, "soup-club"
        run = _session(session, project)

        assert project_scope(session, run, ("EXTRA=1",)) == Scope(
            Box(
                (
                    "PILOT_PROJECT=/work/Projects/soup-club",
                    f"PILOT_SESSION={run.id}",
                    "EXTRA=1",
                ),
                ("/work/Projects/soup-club",),
            ),
            Surface.STORE,
        )

    def test_a_drafts_writes_its_drafts_folder(
        self, session: DbSession, project: Project
    ) -> None:
        run = _session(session, project)

        box = project_scope(session, run).box

        assert box is not None
        assert box.writable == (f"/work/Projects/draft-{project.number}",)

    def test_a_finished_projects_reads_only_with_no_surface(
        self, session: DbSession, project: Project
    ) -> None:
        project.state_code, project.slug = ProjectState.FINISHED, "soup-club"
        run = _session(session, project)

        assert project_scope(session, run) == Scope(
            Box(
                (
                    "PILOT_PROJECT=/work/Projects/soup-club",
                    f"PILOT_SESSION={run.id}",
                )
            ),
            None,
        )

    def test_the_projects_state_is_read_as_the_database_has_it(
        self, session: DbSession, project: Project
    ) -> None:
        """A re-create in a transaction that read the project before its
        Finish committed takes the finished scope (V27)."""
        project.state_code, project.slug = ProjectState.OPEN, "soup-club"
        run = _session(session, project)
        session.execute(
            sql("UPDATE projects SET state_code = 'finished' WHERE id = :id"),
            {"id": project.id},
        )

        scope = project_scope(session, run)

        assert scope.surface is None
        assert scope.box is not None
        assert scope.box.writable == ()
