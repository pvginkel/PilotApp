"""The use of a work item's run: its create is its columns alone, with Pilot's
work surface, and keeps Claude Code's own prompt cache (design 7 decision 4;
F84; P-191)."""

from sqlalchemy.orm import Session as DbSession

from app import models
from app.models import Project
from app.models.reference import ProjectState, SessionState, Surface
from app.services.container import ServiceContainer
from app.services.session_use import Scope
from app.services.work_item_use import WorkItemUse


def _session(db: DbSession, project: Project) -> models.Session:
    run = models.Session(
        project_id=project.id,
        kind_code="work",
        cwd="/work/Example",
        token_hash="1" * 64,
        state_code=SessionState.STARTING,
    )
    db.add(run)
    db.flush()
    return run


class TestScope:
    def test_it_has_no_box_and_pilot_work_its_project_open_or_finished(
        self, session: DbSession, project: Project
    ) -> None:
        run = _session(session, project)
        open_ = WorkItemUse().scope(session, run)
        project.state_code, project.slug = ProjectState.FINISHED, "soup-club"

        assert (open_, WorkItemUse().scope(session, run)) == (
            Scope(None, Surface.WORK),
            Scope(None, Surface.WORK),
        )

    def test_a_work_items_run_keeps_claude_codes_own(
        self, container: ServiceContainer, project: Project
    ) -> None:
        """No `env` of its own: no prompt cache's TTL (P-191)."""
        db = container.db_session()
        run = _session(db, project)
        container.record_service().place_work(project, run, "Renaming the badge")

        assert WorkItemUse().scope(db, run).box is None
