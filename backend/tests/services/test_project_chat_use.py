"""The use of a project's chat and a draft's definition chat: its create is
boxed to its project's folder with Pilot's store surface, which a finished
project's goes without, and keeps Claude Code's own prompt cache; it locks
its project's row before its Session's, and tells its project's screens and
`chat.md` what moves (design 7 decision 2; F50, F5.5; P-191; DB 228, 342)."""

from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.database import scoped_session
from app.engine.bus import EngineEvent, ProjectChanged, TreeHashMoved
from app.models import Project, Turn
from app.models.reference import (
    ChatKind,
    ProjectState,
    RecordKind,
    SessionState,
    Surface,
)
from app.services.container import ServiceContainer
from app.services.project_chat_use import ProjectChatUse
from app.services.session_use import Box, Scope
from tests.support.chats import open_chat
from tests.support.statements import row_locks, sent


def _session(db: DbSession, project: Project) -> models.Session:
    run = models.Session(
        project_id=project.id,
        kind_code="chat",
        cwd="/work/PilotProjects",
        token_hash="1" * 64,
        state_code=SessionState.STARTING,
    )
    db.add(run)
    db.flush()
    return run


class TestScope:
    def test_it_is_boxed_to_its_projects_folder_with_pilot_store(
        self, container: ServiceContainer, session: DbSession, project: Project
    ) -> None:
        project.state_code, project.slug = ProjectState.OPEN, "soup-club"
        run = _session(session, project)

        assert ProjectChatUse(container).scope(session, run) == Scope(
            Box(
                (
                    "PILOT_PROJECT=/work/Projects/soup-club",
                    f"PILOT_SESSION={run.id}",
                ),
                ("/work/Projects/soup-club",),
            ),
            Surface.STORE,
        )

    def test_a_finished_projects_reads_only_with_no_surface(
        self, container: ServiceContainer, session: DbSession, project: Project
    ) -> None:
        project.state_code, project.slug = ProjectState.FINISHED, "soup-club"
        run = _session(session, project)

        assert ProjectChatUse(container).scope(session, run) == Scope(
            Box(
                (
                    "PILOT_PROJECT=/work/Projects/soup-club",
                    f"PILOT_SESSION={run.id}",
                )
            ),
            None,
        )

    def test_a_chat_keeps_claude_codes_own_prompt_cache(
        self, container: ServiceContainer, session: DbSession, project: Project
    ) -> None:
        box = ProjectChatUse(container).scope(session, _session(session, project)).box

        assert box is not None
        assert not any(
            entry.startswith("CLAUDE_CODE_PROMPT_CACHE_TTL=") for entry in box.env
        )


class TestItsStart:
    """It takes the store, its Turn written by its caller, and its turns hold
    no Block."""

    def test_it_takes_the_store_and_never_the_pools(
        self, container: ServiceContainer, session: DbSession, project: Project
    ) -> None:
        assert ProjectChatUse.in_store is True
        assert (
            ProjectChatUse(container).pool(session, _session(session, project)) is None
        )

    def test_its_caller_writes_its_turn(
        self, container: ServiceContainer, session: DbSession, project: Project
    ) -> None:
        run = _session(session, project)

        ProjectChatUse(container).brief(session, run, datetime.now(UTC))

        assert run.turns == 0
        assert (
            session.scalars(select(Turn).where(Turn.session_id == run.id)).all() == []
        )

    def test_its_failed_start_hands_no_block_and_asks_for_nothing(
        self, container: ServiceContainer, session: DbSession, project: Project
    ) -> None:
        run = _session(session, project)

        assert (
            ProjectChatUse(container).sides(session, run),
            ProjectChatUse(container).start_failed(session, run),
        ) == (
            None,
            None,
        )


class TestLocks:
    def test_a_send_takes_its_projects_row_shared(
        self, container: ServiceContainer, session: DbSession, project: Project
    ) -> None:
        run = _session(session, project)

        with sent(session) as statements:
            ProjectChatUse(container).lock(session, run)

        assert row_locks(statements, "projects") == ["KEY SHARE"]

    def test_its_turns_end_takes_it_shared(
        self, container: ServiceContainer, session: DbSession, project: Project
    ) -> None:
        run = open_chat(session, project, kind=ChatKind.DEFINITION)

        with sent(session) as statements:
            ProjectChatUse(container).lock_turn_end(session, run)

        assert row_locks(statements, "projects") == ["KEY SHARE"]

    def test_an_unattended_drafts_definition_chats_turn_end_takes_it_exclusively(
        self, container: ServiceContainer, session: DbSession, project: Project
    ) -> None:
        # Create may follow its turn's end, and takes the row for update.
        project.unattended = True
        run = open_chat(session, project, kind=ChatKind.DEFINITION)

        with sent(session) as statements:
            ProjectChatUse(container).lock_turn_end(session, run)

        assert row_locks(statements, "projects") == ["UPDATE"]


class TestWhatTheBrowsersAreTold:
    def test_a_chats_line_raises_nothing(
        self,
        container: ServiceContainer,
        session: DbSession,
        project: Project,
        engine_events: list[EngineEvent],
    ) -> None:
        run = _session(session, project)
        use = ProjectChatUse(container)

        with scoped_session(container) as db:
            use.moved(db, run)
            use.run_moved(db, run)
            use.send_failed(db, run)

        assert engine_events == []

    def test_a_chats_state_moves_the_project_alone(
        self,
        container: ServiceContainer,
        session: DbSession,
        project: Project,
        engine_events: list[EngineEvent],
    ) -> None:
        """The project's status reads a Chat's `running` (DB 228)."""
        run = _session(session, project)

        with scoped_session(container) as db:
            ProjectChatUse(container).moved(db, run, state=True)

        assert engine_events == [ProjectChanged(project.id)]

    def test_a_record_chat_md_shows_moves_its_hash(
        self,
        container: ServiceContainer,
        session: DbSession,
        project: Project,
        engine_events: list[EngineEvent],
    ) -> None:
        run = open_chat(session, project)
        use = ProjectChatUse(container)

        with scoped_session(container) as db:
            use.recorded(db, run, RecordKind.RESULT, {"turn": 1})
            use.recorded(db, run, RecordKind.SEND, None)

        assert engine_events == [
            TreeHashMoved(
                f"draft-{project.number}/chat.md",
                container.view_service().chat(project).hash,
            )
        ]
