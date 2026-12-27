"""The use of a project's chat and a draft's definition chat: its create is
boxed to its project's folder with Pilot's store surface, which a finished
project's goes without, and keeps Claude Code's own prompt cache; it locks
its project's row before its Session's, tells its project's screens and
`chat.md` what moves, and closes on its Chat's row, a project's chat on the
timer too (design 7 decision 2; F50, F5.5, F130; P-191; DB 228, 342)."""

from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.database import scoped_session
from app.engine.bus import EngineEvent, ProjectChanged, TreeHashMoved
from app.models import Chat, Project, Turn
from app.models.reference import (
    ChatKind,
    CloseCause,
    ProjectState,
    RecordKind,
    SessionState,
    Surface,
    TurnCause,
)
from app.services.container import ServiceContainer
from app.services.project_chat_use import ProjectChatUse
from app.services.session_use import Box, Scope, ServerTurn
from tests.support.chats import close_chat, open_chat
from tests.support.statements import row_locks, sent
from tests.support.uses import turn_end


def _use(container: ServiceContainer) -> ProjectChatUse:
    return ProjectChatUse(container, create_refusals_max=3)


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

        assert _use(container).scope(session, run) == Scope(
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

        assert _use(container).scope(session, run) == Scope(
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
        box = _use(container).scope(session, _session(session, project)).box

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
        run = _session(session, project)

        assert _use(container).in_store(session, run) is True
        assert _use(container).pool(session, run) is None

    def test_its_caller_writes_its_turn(
        self, container: ServiceContainer, session: DbSession, project: Project
    ) -> None:
        run = _session(session, project)

        _use(container).brief(session, run, datetime.now(UTC))

        assert run.turns == 0
        assert (
            session.scalars(select(Turn).where(Turn.session_id == run.id)).all() == []
        )

    def test_its_failed_start_hands_no_block_and_asks_for_nothing(
        self, container: ServiceContainer, session: DbSession, project: Project
    ) -> None:
        run = _session(session, project)

        assert (
            _use(container).sides(session, run),
            _use(container).start_failed(session, run, "Failed", None),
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
            _use(container).lock(session, run)

        assert row_locks(statements, "projects") == ["KEY SHARE"]

    def test_its_turns_end_takes_it_shared(
        self, container: ServiceContainer, session: DbSession, project: Project
    ) -> None:
        run = open_chat(session, project, kind=ChatKind.DEFINITION)

        with sent(session) as statements:
            _use(container).lock_turn_end(session, run)

        assert row_locks(statements, "projects") == ["KEY SHARE"]

    def test_an_unattended_drafts_definition_chats_turn_end_takes_it_exclusively(
        self, container: ServiceContainer, session: DbSession, project: Project
    ) -> None:
        # Create may follow its turn's end, and takes the row for update.
        project.unattended = True
        run = open_chat(session, project, kind=ChatKind.DEFINITION)

        with sent(session) as statements:
            _use(container).lock_turn_end(session, run)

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
        use = _use(container)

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
            _use(container).moved(db, run, state=True)

        assert engine_events == [ProjectChanged(project.id)]

    def test_a_record_chat_md_shows_moves_its_hash(
        self,
        container: ServiceContainer,
        session: DbSession,
        project: Project,
        engine_events: list[EngineEvent],
    ) -> None:
        run = open_chat(session, project)
        use = _use(container)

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
    """A project's chat closes on the timer, the definition chat never
    (F130.2); either closes on its Chat's row, told to its project's screens
    and `chat.md` (F130; F80.2's chat)."""

    def test_the_timer_closes_an_open_project_chat_alone(
        self, container: ServiceContainer, session: DbSession, project: Project
    ) -> None:
        closed = open_chat(session, project)
        close_chat(session, closed, datetime.now(UTC), CloseCause.TIMEOUT)
        run = open_chat(session, project)
        draft = Project(created_by_user_id=project.created_by_user_id)
        session.add(draft)
        session.flush()
        open_chat(session, draft, kind=ChatKind.DEFINITION)
        condition = _use(container).timed_close()

        assert set(session.scalars(select(models.Session.id).where(condition))) == {
            run.id
        }

    def test_it_reads_its_chats_close_cause(
        self, container: ServiceContainer, session: DbSession, project: Project
    ) -> None:
        run = open_chat(session, project)
        use = _use(container)

        assert use.closed(session, run) is None
        close_chat(session, run, datetime.now(UTC), CloseCause.FINISHED)
        assert use.closed(session, run) is CloseCause.FINISHED

    def test_its_close_writes_its_chat_and_moves_the_project_and_chat_md(
        self,
        container: ServiceContainer,
        session: DbSession,
        project: Project,
        engine_events: list[EngineEvent],
    ) -> None:
        run = open_chat(session, project)
        at = datetime.now(UTC)

        with scoped_session(container) as db:
            _use(container).close(db, run, CloseCause.ARCHIVED, at)

        chat = session.get_one(Chat, run.id, populate_existing=True)
        assert (chat.closed_at, chat.close_cause_code) == (at, CloseCause.ARCHIVED)
        assert engine_events == [
            TreeHashMoved(
                f"draft-{project.number}/chat.md",
                container.view_service().chat(project).hash,
            ),
            ProjectChanged(project.id),
        ]


class TestItsTurnsEnd:
    """A save of its own still held at its turn's end gets the server's
    follow-up turn (F79; design 3 §5.1); a definition chat gets Create only
    where its draft is unattended and its refusals are not spent (DB 342):
    the Create itself, `TestCreateAtTheTurnEnd` in the relay's tests."""

    def test_a_save_still_held_gets_the_follow_up_turn(
        self, container: ServiceContainer, session: DbSession, project: Project
    ) -> None:
        run = _session(session, project)
        held = ("Projects/camp-site/notes.md",)

        assert _use(container).next_turn(
            session, run, turn_end(session, run, held=held)
        ) == ServerTurn(container.brief_service().follow_up(held), TurnCause.FOLLOW_UP)

    def test_its_refusals_spent_the_server_tries_create_no_more(
        self, container: ServiceContainer, session: DbSession, project: Project
    ) -> None:
        """The bound is the use's own setting (DB 342): none of Create's
        refusals went to the draft, and it tries no Create, which this draft,
        with no text of its own, could not run."""
        project.unattended = True
        run = open_chat(session, project, kind=ChatKind.DEFINITION)
        use = ProjectChatUse(container, create_refusals_max=0)

        assert use.next_turn(session, run, turn_end(session, run)) is None

    def test_an_attended_drafts_definition_chat_gets_no_turn(
        self, container: ServiceContainer, session: DbSession, project: Project
    ) -> None:
        run = open_chat(session, project, kind=ChatKind.DEFINITION)

        assert _use(container).next_turn(session, run, turn_end(session, run)) is None
        assert project.state_code is ProjectState.DRAFT
