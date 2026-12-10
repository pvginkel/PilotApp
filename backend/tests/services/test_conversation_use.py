"""The use of a Conversation with Pilot: its create is boxed to its project's
folder with Pilot's store surface, which a finished project's goes without
(design 7 decision 2; DB decision 77; F50, F5.5)."""

from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.models import Project, Turn
from app.models.reference import ProjectState, SessionState, Surface
from app.services.conversation_use import ConversationUse
from app.services.session_use import Box, Scope


def _session(db: DbSession, project: Project) -> models.Session:
    run = models.Session(
        project_id=project.id,
        kind_code="conversation",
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

        assert ConversationUse().scope(session, run) == Scope(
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

        assert ConversationUse().scope(session, run) == Scope(
            Box(
                (
                    "PILOT_PROJECT=/work/Projects/soup-club",
                    f"PILOT_SESSION={run.id}",
                )
            ),
            None,
        )


class TestItsStart:
    """It takes the store, its Turn written by its caller, and its turns hold
    no Block."""

    def test_it_takes_the_store_and_never_the_pools(
        self, session: DbSession, project: Project
    ) -> None:
        assert ConversationUse.in_store is True
        assert ConversationUse().pool(session, _session(session, project)) is None

    def test_its_caller_writes_its_turn(
        self, session: DbSession, project: Project
    ) -> None:
        run = _session(session, project)

        ConversationUse().brief(session, run, datetime.now(UTC))

        assert run.turns == 0
        assert (
            session.scalars(select(Turn).where(Turn.session_id == run.id)).all() == []
        )

    def test_its_failed_start_hands_no_block_and_asks_for_nothing(
        self, session: DbSession, project: Project
    ) -> None:
        run = _session(session, project)

        assert (
            ConversationUse().sides(session, run),
            ConversationUse().start_failed(session, run),
        ) == (
            None,
            None,
        )
