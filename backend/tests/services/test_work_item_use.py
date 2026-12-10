"""The use of a work item's run: where its start goes, the pause and the slot
its gate reads, the Blocks a move of it hands, and its create, its columns
alone with Pilot's work surface, keeping Claude Code's own prompt cache
(design 7 decision 4; §13.5; F84; DB 243, 344; P-191)."""

import uuid

from sqlalchemy.orm import Session as DbSession

from app import models
from app.models import Project, User
from app.models.reference import ProjectState, SessionState, Surface
from app.services.container import ServiceContainer
from app.services.handing import Sides
from app.services.session_use import Pooled, Scope
from app.services.start_gate import WorkSlots
from app.services.work_item_use import WorkItemUse


def _session(db: DbSession, project: Project) -> models.Session:
    run = models.Session(
        project_id=project.id,
        kind_code="work",
        cwd="/work/Example",
        token_hash=uuid.uuid4().hex,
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


def _placed(
    container: ServiceContainer, project: Project, repo: str | None
) -> models.Session:
    """A work item's Session placed with its Work, by `repo` or, with none,
    by name."""
    db = container.db_session()
    run = _session(db, project)
    container.record_service().place_work(project, run, "Renaming the badge", repo=repo)
    return run


class TestWhereItStarts:
    """In the environment its placing named, or in the pool's, made from its
    Work's repository and named after its project's slug (§13.5; DB 344)."""

    def test_it_never_takes_the_store(self) -> None:
        assert WorkItemUse.in_store is False

    def test_by_repository_the_pool_places_it_named_after_its_project(
        self, container: ServiceContainer, project: Project
    ) -> None:
        project.state_code, project.slug = ProjectState.OPEN, "soup-club"
        run = _placed(container, project, "acme/Badge")

        assert WorkItemUse().pool(container.db_session(), run) == Pooled(
            "acme/Badge", "soup-club"
        )

    def test_a_drafts_environment_takes_no_name(
        self, container: ServiceContainer, project: Project
    ) -> None:
        run = _placed(container, project, "acme/Badge")

        assert WorkItemUse().pool(container.db_session(), run) == Pooled(
            "acme/Badge", None
        )

    def test_one_placed_by_name_has_no_pool(
        self, container: ServiceContainer, project: Project
    ) -> None:
        run = _placed(container, project, None)

        assert WorkItemUse().pool(container.db_session(), run) is None

    def test_a_work_session_with_no_work_has_no_pool(
        self, session: DbSession, project: Project
    ) -> None:
        """The testing routes' project session."""
        assert WorkItemUse().pool(session, _session(session, project)) is None


class TestGate:
    def test_its_projects_pause_holds_it(
        self, session: DbSession, project: Project
    ) -> None:
        run = _session(session, project)
        running = WorkItemUse().paused(session, run)
        project.paused = True

        assert (running, WorkItemUse().paused(session, run)) == (False, True)

    def test_the_slots_count_is_its_projects(
        self, session: DbSession, project: Project, person: User
    ) -> None:
        slots = WorkSlots(work_max=4, project_max=2)
        run = _session(session, project)
        other = Project(created_by_user_id=person.id)
        session.add(other)
        session.flush()
        _session(session, other).state_code = SessionState.RUNNING
        session.flush()
        free = WorkItemUse().filled(session, run, slots)
        _session(session, project).state_code = SessionState.RUNNING
        session.flush()

        assert (free, WorkItemUse().filled(session, run, slots)) == (None, 2)


class TestSides:
    def test_a_move_of_it_hands_its_projects_blocks(
        self, session: DbSession, project: Project
    ) -> None:
        sides = WorkItemUse().sides(session, _session(session, project))

        assert sides == Sides(project.id, frozenset())
