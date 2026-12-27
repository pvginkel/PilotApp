"""The use of a work item's run: where its start goes, the pause and the slot
its gate reads, the Blocks a move of it hands, and its create, its columns
alone with Pilot's work surface, keeping Claude Code's own prompt cache; its
project's row locked before its Session's, exclusively at its turn's end; its
work status and its timeline's row told to the browsers (design 7 decision
4; §13.5; F84; F80.2; F74.1; DB 243, 344; P-191)."""

import json
import uuid

import pytest
from sqlalchemy.orm import Session as DbSession

from app import models
from app.database import scoped_session
from app.engine.bus import EngineEvent, ProjectChanged, TreeHashMoved, WorkMoved
from app.models import Item, Project, User
from app.models.reference import ProjectState, RecordKind, SessionState, Surface
from app.services.brief_service import RESTARTED
from app.services.container import ServiceContainer
from app.services.handing import Sides
from app.services.session_use import Pooled, Scope
from app.services.start_gate import WorkSlots
from app.services.work_item_use import WorkItemUse
from app.utils import after_commit as after_commit_module
from app.utils.after_commit import clear_after_commit_callbacks
from tests.support.chats import open_chat
from tests.support.statements import row_locks, sent
from tests.support.uses import turn_end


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
        self, container: ServiceContainer, session: DbSession, project: Project
    ) -> None:
        run = _session(session, project)
        open_ = WorkItemUse(container).scope(session, run)
        project.state_code, project.slug = ProjectState.FINISHED, "soup-club"

        assert (open_, WorkItemUse(container).scope(session, run)) == (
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

        assert WorkItemUse(container).scope(db, run).box is None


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

    def test_it_never_takes_the_store(
        self, container: ServiceContainer, project: Project
    ) -> None:
        use = WorkItemUse(container)
        run = _placed(container, project, "acme/Badge")

        assert use.in_store(container.db_session(), run) is False
        assert use.takes_store() is None

    def test_by_repository_the_pool_places_it_named_after_its_project(
        self, container: ServiceContainer, project: Project
    ) -> None:
        project.state_code, project.slug = ProjectState.OPEN, "soup-club"
        run = _placed(container, project, "acme/Badge")

        assert WorkItemUse(container).pool(container.db_session(), run) == Pooled(
            "acme/Badge", "soup-club"
        )

    def test_a_drafts_environment_takes_no_name(
        self, container: ServiceContainer, project: Project
    ) -> None:
        run = _placed(container, project, "acme/Badge")

        assert WorkItemUse(container).pool(container.db_session(), run) == Pooled(
            "acme/Badge", None
        )

    def test_one_placed_by_name_has_no_pool(
        self, container: ServiceContainer, project: Project
    ) -> None:
        run = _placed(container, project, None)

        assert WorkItemUse(container).pool(container.db_session(), run) is None

    def test_a_work_session_with_no_work_has_no_pool(
        self, container: ServiceContainer, session: DbSession, project: Project
    ) -> None:
        """The testing routes' project session."""
        assert WorkItemUse(container).pool(session, _session(session, project)) is None


class TestGate:
    def test_its_projects_pause_holds_it(
        self, container: ServiceContainer, session: DbSession, project: Project
    ) -> None:
        run = _session(session, project)
        running = WorkItemUse(container).paused(session, run)
        project.paused = True

        assert (running, WorkItemUse(container).paused(session, run)) == (False, True)

    def test_the_slots_count_is_its_projects(
        self,
        container: ServiceContainer,
        session: DbSession,
        project: Project,
        person: User,
    ) -> None:
        slots = WorkSlots(work_max=4, project_max=2)
        run = _session(session, project)
        other = Project(created_by_user_id=person.id)
        session.add(other)
        session.flush()
        _session(session, other).state_code = SessionState.RUNNING
        session.flush()
        free = WorkItemUse(container).filled(session, run, slots)
        _session(session, project).state_code = SessionState.RUNNING
        session.flush()

        assert (free, WorkItemUse(container).filled(session, run, slots)) == (None, 2)


class TestSides:
    def test_a_move_of_it_hands_its_projects_blocks(
        self, container: ServiceContainer, session: DbSession, project: Project
    ) -> None:
        sides = WorkItemUse(container).sides(session, _session(session, project))

        assert sides == Sides(project.id, frozenset())


class TestLocks:
    def test_a_send_takes_its_projects_row_shared_and_its_turns_end_exclusively(
        self, container: ServiceContainer, session: DbSession, project: Project
    ) -> None:
        # Its done run places the job after its turn.
        run = _session(session, project)
        use = WorkItemUse(container)

        with sent(session) as statements:
            use.lock(session, run)
            use.lock_turn_end(session, run)

        assert row_locks(statements, "projects") == ["KEY SHARE", "UPDATE"]


class TestWhatTheBrowsersAreTold:
    def test_a_move_tells_its_work_status_and_with_its_state_its_project(
        self,
        container: ServiceContainer,
        session: DbSession,
        project: Project,
        engine_events: list[EngineEvent],
    ) -> None:
        run = _session(session, project)
        use = WorkItemUse(container)

        with scoped_session(container) as db:
            use.moved(db, run)
            use.recorded(db, run, RecordKind.SEND, None)
            use.send_failed(db, run)
        with scoped_session(container) as db:
            use.moved(db, run, state=True)

        assert engine_events == [
            WorkMoved(project.id, run.id),
            WorkMoved(project.id, run.id),
            ProjectChanged(project.id),
        ]

    def test_run_moved_tells_the_bus_of_a_work_items_timeline_alone(
        self,
        session: DbSession,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        project: Project,
        project_session: models.Session,
    ) -> None:
        container.record_service().place_work(
            project, project_session, "Pitch the tent", repo="example/Camp"
        )
        chat = open_chat(session, project)
        clear_after_commit_callbacks()
        uses = container.session_uses()
        views = container.view_service()
        with scoped_session(container) as db:
            # Before the write: an event of the chat's would carry the hash
            # before it, and so stand beside the work item's, not merge into it.
            uses.of(chat).run_moved(db, chat)
            project_session.controller_session = "camp-1"
            uses.of(project_session).run_moved(db, project_session)
            assert engine_events == []

        [entry] = json.loads(views.timeline(project).text)["items"]
        assert entry["session"] == "camp-1"
        assert engine_events == [
            TreeHashMoved(
                f"draft-{project.number}/timeline.json", views.timeline(project).hash
            )
        ]


def _run(container: ServiceContainer, project: Project) -> models.Session:
    """A work item's run, placed with its Work, `idle` at its turn's end."""
    db = container.db_session()
    run = _session(db, project)
    container.record_service().place_work(project, run, "Renaming the badge")
    run.state_code = SessionState.IDLE
    return run


class TestItsTurnsEnd:
    """Its turn's end in error fails it, and one on a `halted:` line leaves
    it open, its nudge owed and asked for (F125; D379; DB 232); a restart
    carries it on with its brief again (F71); a `work` Session with no Work,
    the testing routes' project session, has no run to end. The ends' own
    outcomes: the relay's tests."""

    def test_a_turn_ended_in_error_fails_it(
        self, container: ServiceContainer, project: Project
    ) -> None:
        db = container.db_session()
        run = _run(container, project)

        WorkItemUse(container).ended(db, run, turn_end(db, run, error=True))

        assert run.state_code == SessionState.FAILED

    @pytest.mark.parametrize("paused", [True, False])
    def test_one_on_a_halted_line_leaves_it_open_its_nudge_owed_and_asked_for(
        self, container: ServiceContainer, project: Project, paused: bool
    ) -> None:
        db = container.db_session()
        project.paused = paused
        run = _run(container, project)
        end = turn_end(db, run, result="halted: before the third badge")
        clear_after_commit_callbacks()

        WorkItemUse(container).ended(db, run, end)

        assert (run.state_code, run.nudge_owed_at) == (SessionState.IDLE, end.at)
        assert db.get_one(Item, run.id).done_at is None
        assert after_commit_module._callbacks.get() == (
            container.session_start_service().send_nudges,
        )
        clear_after_commit_callbacks()

    def test_a_work_session_with_no_work_is_left_as_the_relay_wrote_it(
        self, container: ServiceContainer, session: DbSession, project: Project
    ) -> None:
        run = _session(session, project)
        run.state_code = SessionState.IDLE
        use = WorkItemUse(container)

        use.ended(session, run, turn_end(session, run, error=True))

        assert run.state_code == SessionState.IDLE
        assert use.carry_on(session, run) is None

    def test_a_restart_carries_its_run_on_with_its_brief_again(
        self, container: ServiceContainer, project: Project
    ) -> None:
        db = container.db_session()
        run = _run(container, project)
        turn_end(db, run, "Rename the badge")

        carried_on = WorkItemUse(container).carry_on(db, run)

        assert carried_on is not None
        assert carried_on.startswith(RESTARTED)
