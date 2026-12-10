"""The use of a project's chat and a draft's definition chat: its create is
boxed to its project's folder with Pilot's store surface, which a finished
project's goes without, and keeps Claude Code's own prompt cache (design 7
decision 2; F50, F5.5; P-191)."""

from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.models import Project, Turn
from app.models.reference import ProjectState, SessionState, Surface
from app.services.project_chat_use import ProjectChatUse
from app.services.session_use import Box, Scope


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
        self, session: DbSession, project: Project
    ) -> None:
        project.state_code, project.slug = ProjectState.OPEN, "soup-club"
        run = _session(session, project)

        assert ProjectChatUse().scope(session, run) == Scope(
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
        self, session: DbSession, project: Project
    ) -> None:
        project.state_code, project.slug = ProjectState.FINISHED, "soup-club"
        run = _session(session, project)

        assert ProjectChatUse().scope(session, run) == Scope(
            Box(
                (
                    "PILOT_PROJECT=/work/Projects/soup-club",
                    f"PILOT_SESSION={run.id}",
                )
            ),
            None,
        )

    def test_a_chat_keeps_claude_codes_own_prompt_cache(
        self, session: DbSession, project: Project
    ) -> None:
        box = ProjectChatUse().scope(session, _session(session, project)).box

        assert box is not None
        assert not any(
            entry.startswith("CLAUDE_CODE_PROMPT_CACHE_TTL=") for entry in box.env
        )


class TestItsStart:
    """It takes the store, its Turn written by its caller, and its turns hold
    no Block."""

    def test_it_takes_the_store_and_never_the_pools(
        self, session: DbSession, project: Project
    ) -> None:
        assert ProjectChatUse.in_store is True
        assert ProjectChatUse().pool(session, _session(session, project)) is None

    def test_its_caller_writes_its_turn(
        self, session: DbSession, project: Project
    ) -> None:
        run = _session(session, project)

        ProjectChatUse().brief(session, run, datetime.now(UTC))

        assert run.turns == 0
        assert (
            session.scalars(select(Turn).where(Turn.session_id == run.id)).all() == []
        )

    def test_its_failed_start_hands_no_block_and_asks_for_nothing(
        self, session: DbSession, project: Project
    ) -> None:
        run = _session(session, project)

        assert (
            ProjectChatUse().sides(session, run),
            ProjectChatUse().start_failed(session, run),
        ) == (
            None,
            None,
        )
