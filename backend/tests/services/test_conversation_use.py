"""The use of a Conversation with Pilot: its create is boxed to its project's
folder with Pilot's store surface, which a finished project's goes without;
it locks its project's row before its Session's, tells its project's screens
and `chat.md` what moves, and closes on its Conversation's row, on the timer
too (design 7 decision 2; DB decision 77; F50, F5.5, F150.12; DB 228, 334,
641)."""

from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.database import scoped_session
from app.engine.bus import EngineEvent, ProjectChanged, TreeHashMoved
from app.models import Conversation, Environment, Project, Turn
from app.models.reference import (
    CloseCause,
    ProjectState,
    RecordKind,
    SessionState,
    Surface,
    TurnCause,
)
from app.services.container import ServiceContainer
from app.services.conversation_use import ConversationUse
from app.services.session_use import Box, Scope, ServerTurn
from tests.support.chats import close_conversation, open_conversation
from tests.support.statements import row_locks, sent
from tests.support.uses import turn_end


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
        self, container: ServiceContainer, session: DbSession, project: Project
    ) -> None:
        project.state_code, project.slug = ProjectState.OPEN, "soup-club"
        run = _session(session, project)

        assert ConversationUse(container).scope(session, run) == Scope(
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

        assert ConversationUse(container).scope(session, run) == Scope(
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
        self, container: ServiceContainer, session: DbSession, project: Project
    ) -> None:
        run = _session(session, project)

        assert ConversationUse(container).in_store(session, run) is True
        assert ConversationUse(container).pool(session, run) is None

    def test_its_caller_writes_its_turn(
        self, container: ServiceContainer, session: DbSession, project: Project
    ) -> None:
        run = _session(session, project)

        ConversationUse(container).brief(session, run, datetime.now(UTC))

        assert run.turns == 0
        assert (
            session.scalars(select(Turn).where(Turn.session_id == run.id)).all() == []
        )

    def test_its_failed_start_hands_no_block_and_asks_for_nothing(
        self, container: ServiceContainer, session: DbSession, project: Project
    ) -> None:
        run = _session(session, project)

        assert (
            ConversationUse(container).sides(session, run),
            ConversationUse(container).start_failed(session, run, "Failed", None),
        ) == (
            None,
            None,
        )


class TestLocks:
    def test_a_send_and_its_turns_end_take_its_projects_row_shared(
        self, container: ServiceContainer, session: DbSession, project: Project
    ) -> None:
        run = _session(session, project)
        use = ConversationUse(container)

        with sent(session) as statements:
            use.lock(session, run)
            use.lock_turn_end(session, run)

        assert row_locks(statements, "projects") == ["KEY SHARE", "KEY SHARE"]


class TestWhatTheBrowsersAreTold:
    def test_a_move_of_its_state_and_a_failed_send_tell_its_project(
        self,
        container: ServiceContainer,
        session: DbSession,
        project: Project,
        engine_events: list[EngineEvent],
    ) -> None:
        run = _session(session, project)
        use = ConversationUse(container)

        with scoped_session(container) as db:
            use.moved(db, run)
            use.run_moved(db, run)
            assert engine_events == []
        with scoped_session(container) as db:
            use.moved(db, run, state=True)
        with scoped_session(container) as db:
            # Its title on the timeline reads every Turn's words (DB 641).
            use.send_failed(db, run)

        assert engine_events == [ProjectChanged(project.id), ProjectChanged(project.id)]

    def test_a_record_chat_md_shows_moves_its_hash(
        self,
        container: ServiceContainer,
        session: DbSession,
        project: Project,
        engine_events: list[EngineEvent],
    ) -> None:
        run = _session(session, project)
        use = ConversationUse(container)

        with scoped_session(container) as db:
            use.recorded(db, run, RecordKind.RESULT, {"turn": 1})
            use.recorded(db, run, RecordKind.SEND, None)

        assert engine_events == [
            TreeHashMoved(
                f"draft-{project.number}/chat.md",
                container.view_service().chat(project).hash,
            )
        ]


class TestItsClose:
    """It closes on the timer as a project's chat does, on its
    Conversation's row, told to its project's screens and `chat.md`
    (F150.12; DB 334)."""

    def test_the_timer_closes_an_open_one(
        self,
        container: ServiceContainer,
        session: DbSession,
        project: Project,
        environment: Environment,
    ) -> None:
        closed = open_conversation(session, project, environment)
        close_conversation(session, closed, datetime.now(UTC), CloseCause.ENDED)
        run = open_conversation(session, project, environment)
        condition = ConversationUse(container).timed_close()

        assert set(session.scalars(select(models.Session.id).where(condition))) == {
            run.id
        }

    def test_it_reads_its_conversations_close_cause(
        self,
        container: ServiceContainer,
        session: DbSession,
        project: Project,
        environment: Environment,
    ) -> None:
        run = open_conversation(session, project, environment)
        use = ConversationUse(container)

        assert use.closed(session, run) is None
        close_conversation(session, run, datetime.now(UTC), CloseCause.ENDED)
        assert use.closed(session, run) is CloseCause.ENDED

    def test_its_close_writes_its_conversation_and_moves_the_project_and_chat_md(
        self,
        container: ServiceContainer,
        session: DbSession,
        project: Project,
        environment: Environment,
        engine_events: list[EngineEvent],
    ) -> None:
        run = open_conversation(session, project, environment)
        at = datetime.now(UTC)

        with scoped_session(container) as db:
            ConversationUse(container).close(db, run, CloseCause.TIMEOUT, at)

        conversation = session.get_one(Conversation, run.id, populate_existing=True)
        assert (conversation.closed_at, conversation.close_cause_code) == (
            at,
            CloseCause.TIMEOUT,
        )
        assert engine_events == [
            TreeHashMoved(
                f"draft-{project.number}/chat.md",
                container.view_service().chat(project).hash,
            ),
            ProjectChanged(project.id),
        ]


class TestItsTurnsEnd:
    """A save of its own still held at its turn's end gets the server's
    follow-up turn, one per turn (F79; design 3 §5.1; D065)."""

    HELD = ("Projects/camp-site/notes.md",)

    def test_a_save_still_held_gets_the_follow_up_turn(
        self, container: ServiceContainer, session: DbSession, project: Project
    ) -> None:
        run = _session(session, project)
        end = turn_end(session, run, held=self.HELD)

        assert ConversationUse(container).next_turn(session, run, end) == ServerTurn(
            container.brief_service().follow_up(self.HELD), TurnCause.FOLLOW_UP
        )

    def test_a_follow_up_and_a_turn_that_holds_none_get_no_turn(
        self, container: ServiceContainer, session: DbSession, project: Project
    ) -> None:
        run = _session(session, project)
        use = ConversationUse(container)
        follow_up = container.brief_service().follow_up(self.HELD)

        assert use.next_turn(session, run, turn_end(session, run)) is None
        assert (
            use.next_turn(
                session, run, turn_end(session, run, follow_up, held=self.HELD)
            )
            is None
        )
