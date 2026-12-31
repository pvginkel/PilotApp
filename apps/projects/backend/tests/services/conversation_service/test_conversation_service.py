"""A calling session's conversation with a project's brain: opened in the
store, briefed, from the environment and the session that called, as the
service user; its caller's Environment row; its later messages, one in
flight at a time; several open at once, beside the project's chat; its
caller's interrupt and end; the store's update, the pause and its project's
Finish, Reopen and Archive (F150.10, F150.12; design 3 §5.3; DB decision 77,
assertions 330 to 337)."""

import uuid
from datetime import UTC, datetime

import pytest
from flask import Flask
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.database import scoped_session
from app.engine.bus import ProjectChanged, TreeHashMoved
from app.engine.views import utc_time
from app.exceptions import InvalidOperationException, RecordNotFoundException
from app.models import Chat, Conversation, Environment, Project, Turn, User
from app.models.reference import RecordKind, SessionState, TransitionKind
from app.services.container import ServiceContainer
from app.services.controller_outage import ControllerOutage
from app.services.conversation_service import ConversationService
from app.services.relay_service import RelayService
from app.services.session_start_service import SessionStartService
from app.utils.after_commit import clear_after_commit_callbacks
from tests.services.conversation_service.support import (
    CALLER,
    CALLER_NAME,
    CALLER_SESSION,
    FOLDER,
    KIND,
    MCP_URL,
    STORE_REPO,
    WORDS,
    _callbacks,
    _committed_idle,
    _conversations,
    _emitted,
    _idle,
    _open,
    _read,
    _records,
    _row,
    _rows,
    _sends,
    _Sent,
    _starts,
    _transition,
    _turns,
    _up,
)
from tests.support.agents import no_answer, unanswered
from tests.support.chats import open_chat
from tests.support.fake_sidecar import STORE_ENVIRONMENT_ID
from tests.support.supervisor import Supervise

pytestmark = pytest.mark.usefixtures("store")


class TestOpen:
    def test_it_opens_a_conversation_in_the_store_briefed_as_the_service_users_turn(
        self,
        session: DbSession,
        container: ServiceContainer,
        conversations: ConversationService,
        fake: _Sent,
        opened: Project,
        service_user: User,
    ) -> None:
        turn = _open(conversations, opened, service_user)

        (conversation,) = _rows(session, opened)
        assert (
            conversation.id,
            conversation.caller_environment_id,
            conversation.caller_session,
            conversation.closed_at,
            conversation.close_cause_code,
        ) == (turn.session_id, CALLER, CALLER_SESSION, None, None)
        run = _read(session, conversation.id)
        assert (run.kind_code, run.cwd, run.model, run.reasoning_effort) == (
            "conversation",
            STORE_REPO,
            "opus",
            "xhigh",
        )
        assert (run.state_code, run.environment_id, run.controller_session) == (
            SessionState.STARTING,
            None,
            None,
        )
        assert (turn.seq, turn.author_user_id, turn.words) == (
            1,
            service_user.id,
            WORDS,
        )
        assert turn.message == container.brief_service().conversation(
            opened,
            session.get_one(Environment, CALLER),
            CALLER_SESSION,
            WORDS,
            turn.started_at,
        )
        assert turn.message.startswith(KIND)
        assert turn.message.endswith(
            f"\n\nThe message, from the session in RecipeBox-2:\n{WORDS}"
        )
        assert (run.turns, run.turn_started_at, run.turn_ended_at) == (
            1,
            turn.started_at,
            None,
        )
        assert _sends(session, run.id) == [(1, WORDS)]
        assert "_LoopStart" in _callbacks()
        assert ProjectChanged(opened.id) in _emitted()
        assert [call for call in fake.calls if "/sessions" in call[1]] == []

    def test_it_is_no_chat_and_stands_beside_the_projects_open_chat(
        self,
        session: DbSession,
        conversations: ConversationService,
        opened: Project,
        service_user: User,
    ) -> None:
        chat = open_chat(session, opened)

        turn = _open(conversations, opened, service_user)

        assert session.scalars(select(Chat.id)).all() == [chat.id]
        assert session.get_one(Chat, chat.id).closed_at is None
        assert turn.session_id != chat.id
        assert _turns(session) == 1

    def test_its_start_reaches_the_brain_in_the_store_boxed_to_the_projects_folder(
        self,
        session: DbSession,
        conversations: ConversationService,
        services: tuple[SessionStartService, RelayService],
        fake: _Sent,
        opened: Project,
        service_user: User,
    ) -> None:
        """DB 333: it runs in the store, handed `pilot-store`, whatever
        environment it was opened from."""
        turn = _open(conversations, opened, service_user)
        clear_after_commit_callbacks()

        run = _up(services, session, turn.session_id)

        assert (run.state_code, run.environment_id) == (
            SessionState.RUNNING,
            STORE_ENVIRONMENT_ID,
        )
        assert fake.sent == [turn.message]
        assert fake.sessions(CALLER) == []
        (created,) = fake.sessions(STORE_ENVIRONMENT_ID)
        body = created.create_body
        assert (
            body["cwd"],
            body["sandboxReadOnlyCwd"],
            body["sandboxWritableDirs"],
        ) == (STORE_REPO, True, [FOLDER])
        assert body["env"][:2] == [f"PILOT_PROJECT={FOLDER}", f"PILOT_SESSION={run.id}"]
        (registration,) = body["mcpConfig"]
        assert f'"url": "{MCP_URL}/store"' in registration
        assert _sends(session, run.id) == [(1, WORDS)]

    def test_its_turn_is_relayed_to_its_end_as_a_chats(
        self,
        session: DbSession,
        conversations: ConversationService,
        services: tuple[SessionStartService, RelayService],
        fake: _Sent,
        opened: Project,
        service_user: User,
    ) -> None:
        run = _idle(services, conversations, session, fake, opened, service_user)

        (turn,) = session.scalars(select(Turn).where(Turn.session_id == run.id))
        assert turn.ended_at is not None and turn.error is None
        kinds = [stored.record.kind_code for stored in _records(session, run.id)]
        assert kinds[0] is RecordKind.SEND
        assert kinds[-1] is RecordKind.RESULT
        assert [
            stored.record.payload["message"]["content"][0]["text"]
            for stored in _records(session, run.id)
            if stored.record.kind_code is RecordKind.CLAUDE
            and stored.record.payload.get("type") == "assistant"
        ] == ["Simmering."]
        assert session.get_one(Conversation, run.id).closed_at is None

    def test_a_call_that_named_no_session_opens_one_with_none(
        self,
        session: DbSession,
        conversations: ConversationService,
        opened: Project,
        service_user: User,
    ) -> None:
        turn = _open(conversations, opened, service_user, caller_session=None)

        (conversation,) = _rows(session, opened)
        assert conversation.caller_session is None
        assert turn.message.startswith(
            "/chat\n\nPilot's brief · a conversation with a session in RecipeBox-2"
            " (example-recipebox-1a2b3c) ·"
        )

    def test_while_the_controller_is_unreachable_its_start_is_held(
        self,
        session: DbSession,
        conversations: ConversationService,
        opened: Project,
        service_user: User,
        controller_outage: ControllerOutage,
    ) -> None:
        controller_outage.call_unanswered()

        turn = _open(conversations, opened, service_user)

        assert _read(session, turn.session_id).state_code == SessionState.HELD
        assert "_HeldWritten" in _callbacks()

    def test_a_finished_projects_reads_only_with_no_surface(
        self,
        session: DbSession,
        container: ServiceContainer,
        conversations: ConversationService,
        services: tuple[SessionStartService, RelayService],
        fake: _Sent,
        opened: Project,
        person: User,
        service_user: User,
    ) -> None:
        """DB 334: as a finished project's chat (F5.5)."""
        _transition(container, opened, person, TransitionKind.FINISHED)

        turn = _open(conversations, opened, service_user, "What was settled?")

        assert turn.message.startswith(KIND)
        assert "\n\nThis project is finished (" in turn.message
        assert "Auto pilot:" not in turn.message
        clear_after_commit_callbacks()
        run = _up(services, session, turn.session_id)
        assert run.state_code == SessionState.RUNNING
        (created,) = fake.sessions(STORE_ENVIRONMENT_ID)
        body = created.create_body
        assert (body["cwd"], body["sandboxReadOnlyCwd"]) == (STORE_REPO, True)
        assert "sandboxWritableDirs" not in body
        assert "mcpConfig" not in body
        assert body["env"] == [f"PILOT_PROJECT={FOLDER}", f"PILOT_SESSION={run.id}"]


class TestItsTranscript:
    """The conversation in `chat.md`, beside the chats' (F150.12)."""

    def test_its_opening_puts_it_in_chat_md_and_tells_the_store(
        self,
        container: ServiceContainer,
        conversations: ConversationService,
        opened: Project,
        service_user: User,
    ) -> None:
        turn = _open(conversations, opened, service_user)

        chat = container.view_service().chat(opened)
        # A message stands under its `send` record's time, the database's, not
        # under its Turn's start, the server's clock, a second later at times.
        (sent,) = [
            stored.record
            for stored in _records(conversations.db, turn.session_id)
            if stored.record.kind_code == RecordKind.SEND
        ]
        assert chat.text.split("\n\n")[1:] == [
            "## Conversation with a session in RecipeBox-2"
            " (example-recipebox-1a2b3c, session ui-sweep-triage)"
            f" · opened {utc_time(_read(conversations.db, turn.session_id).created_at)}",
            f"**fleet** · {utc_time(sent.at)}",
            WORDS,
            "Open\n",
        ]
        assert TreeHashMoved("soup-club/chat.md", chat.hash) in _emitted()

    def test_its_turns_stand_in_it_as_the_caller_and_pilot_said_them(
        self,
        session: DbSession,
        container: ServiceContainer,
        services: tuple[SessionStartService, RelayService],
        conversations: ConversationService,
        fake: _Sent,
        opened: Project,
        service_user: User,
    ) -> None:
        chat = open_chat(
            session, opened, opened_at=datetime(2026, 1, 1, 9, 0, tzinfo=UTC)
        )
        run = _idle(services, conversations, session, fake, opened, service_user)
        conversations.send(run.id, service_user, "Two")
        before = container.view_service().chat(opened).text

        conversations.end(run.id, service_user)

        said = [
            paragraph
            for paragraph in before.split("\n\n")
            if not paragraph.startswith("**")
        ]
        assert said == [
            said[0],
            f"## Chat · opened {utc_time(chat.created_at)}",
            "Open",
            "## Conversation with a session in RecipeBox-2"
            " (example-recipebox-1a2b3c, session ui-sweep-triage)"
            f" · opened {utc_time(run.created_at)}",
            "One",
            "Simmering.",
            "Two",
            "Open\n",
        ]
        assert [
            paragraph.split(" · ")[0]
            for paragraph in before.split("\n\n")
            if paragraph.startswith("**")
        ] == ["**fleet**", "**agent**", "**fleet**"]
        closed = _row(session, run.id).closed_at
        assert closed is not None
        after = container.view_service().chat(opened)
        assert after.text.endswith(f"\n\nTwo\n\nClosed {utc_time(closed)}\n")
        assert TreeHashMoved("soup-club/chat.md", after.hash) in _emitted()


class TestTheCallersEnvironment:
    def test_its_row_is_written_at_the_opening_named_as_the_controller_reports_it(
        self,
        session: DbSession,
        conversations: ConversationService,
        opened: Project,
        service_user: User,
    ) -> None:
        assert session.get(Environment, CALLER) is None

        _open(conversations, opened, service_user)

        row = session.get_one(Environment, CALLER)
        assert (row.name, row.last_state, row.repo) == (
            CALLER_NAME,
            "running",
            "example/Example",
        )

    def test_an_environment_the_controller_does_not_know_opens_it_named_by_its_id(
        self,
        session: DbSession,
        conversations: ConversationService,
        opened: Project,
        service_user: User,
    ) -> None:
        """No call is refused for where it came from (F150.1)."""
        turn = _open(
            conversations, opened, service_user, environment="other-fleet-7c1d"
        )

        row = session.get_one(Environment, "other-fleet-7c1d")
        assert (row.name, row.last_state, row.as_of) == (
            "other-fleet-7c1d",
            None,
            None,
        )
        (conversation,) = _rows(session, opened)
        assert conversation.caller_environment_id == "other-fleet-7c1d"
        assert turn.message.startswith(
            "/chat\n\nPilot's brief · a conversation with a session in"
            " other-fleet-7c1d (other-fleet-7c1d, session ui-sweep-triage) ·"
        )
        assert _read(session, turn.session_id).state_code == SessionState.STARTING

    def test_a_controller_that_does_not_answer_opens_it_named_by_its_id(
        self,
        session: DbSession,
        conversations: ConversationService,
        fake: _Sent,
        opened: Project,
        service_user: User,
        controller_outage: ControllerOutage,
    ) -> None:
        """Its start waits at the gate for the controller, as any start
        does."""
        fake.outage()

        turn = _open(conversations, opened, service_user)

        assert session.get_one(Environment, CALLER).name == CALLER
        (conversation,) = _rows(session, opened)
        assert conversation.id == turn.session_id
        assert _read(session, turn.session_id).state_code == SessionState.HELD

    @no_answer
    def test_one_that_agents_does_not_answer_for_is_named_by_its_id_too(
        self,
        session: DbSession,
        container: ServiceContainer,
        conversations: ConversationService,
        opened: Project,
        service_user: User,
        arrived: bool,
    ) -> None:
        with unanswered(container, "environment", arrived=arrived):
            _open(conversations, opened, service_user)

        assert session.get_one(Environment, CALLER).name == CALLER

    def test_agents_is_asked_between_two_transactions(
        self, committed_app: Flask, supervise: Supervise
    ) -> None:
        """On commits that are real: a call within the opening's own would take a second
        connection beside it, which fails a test here."""
        container = committed_app.container
        fake = _Sent(keepalive_seconds=0.2)
        try:
            fake.add_environment(
                STORE_ENVIRONMENT_ID, name="PilotProjects", status="running"
            )
            caller_id, _, _, project_id = _committed_idle(container, fake)
            fake.add_environment("example-shed-4d5e6f", name="ShedMonitor-1")
            services = _starts(container, supervise)

            with scoped_session(container) as db:
                _open(
                    _conversations(container, *services),
                    db.get_one(Project, project_id),
                    db.get_one(User, caller_id),
                    environment="example-shed-4d5e6f",
                )
                clear_after_commit_callbacks()

            with scoped_session(container) as db:
                copy = db.get_one(Environment, "example-shed-4d5e6f")
                assert copy.name == "ShedMonitor-1"
                assert (
                    db.scalars(
                        select(Turn.message).where(
                            Turn.message.contains("a session in ShedMonitor-1")
                        )
                    ).one_or_none()
                    is not None
                )
        finally:
            fake.close()

    def test_a_later_conversation_from_it_finds_its_row_and_asks_nothing(
        self,
        session: DbSession,
        conversations: ConversationService,
        fake: _Sent,
        opened: Project,
        service_user: User,
    ) -> None:
        _open(conversations, opened, service_user)
        fake.environment(CALLER).name = "Renamed since"
        fake.calls.clear()

        second = _open(conversations, opened, service_user, caller_session="ga-prep")

        assert fake.calls == []
        assert session.get_one(Environment, CALLER).name == CALLER_NAME
        assert (
            "a session in RecipeBox-2 (example-recipebox-1a2b3c, session ga-prep)"
            in (second.message)
        )

    def test_the_store_itself_may_be_where_it_is_opened_from(
        self,
        session: DbSession,
        conversations: ConversationService,
        opened: Project,
        service_user: User,
        store: Environment,
    ) -> None:
        """DB 333: a brain session's own call."""
        store.name = "PilotProjects"
        session.flush()
        turn = _open(
            conversations, opened, service_user, environment=STORE_ENVIRONMENT_ID
        )

        (conversation,) = _rows(session, opened)
        assert conversation.caller_environment_id == STORE_ENVIRONMENT_ID
        assert "a session in PilotProjects (" in turn.message


class TestSeveralAtOnce:
    def test_one_calling_session_and_several_open_conversations_on_one_project(
        self,
        session: DbSession,
        conversations: ConversationService,
        opened: Project,
        service_user: User,
    ) -> None:
        """DB 335, the ruling of 2026-11-08."""
        open_chat(session, opened)
        turns = [
            _open(conversations, opened, service_user, "One"),
            _open(conversations, opened, service_user, "Two"),
            _open(
                conversations, opened, service_user, "Three", caller_session="ga-prep"
            ),
            _open(
                conversations,
                opened,
                service_user,
                "Four",
                environment="other-fleet-7c1d",
                caller_session=None,
            ),
        ]

        rows = _rows(session, opened)
        assert {row.id for row in rows} == {turn.session_id for turn in turns}
        assert len(rows) == 4
        assert all(row.closed_at is None for row in rows)
        assert [_read(session, turn.session_id).state_code for turn in turns] == [
            SessionState.STARTING
        ] * 4
        assert [turn.seq for turn in turns] == [1, 1, 1, 1]

    def test_it_waits_behind_no_job_and_takes_no_work_items_slot(
        self,
        session: DbSession,
        container: ServiceContainer,
        supervise: Supervise,
        fake: _Sent,
        opened: Project,
        environment: Environment,
        service_user: User,
    ) -> None:
        """DB 335: beside the project's jobs, never in their queue, and for
        neither maximum at the gate."""
        for kind_code in ("job", "work"):
            session.add(
                models.Session(
                    project_id=opened.id,
                    environment_id=environment.id,
                    kind_code=kind_code,
                    cwd=STORE_REPO,
                    token_hash=uuid.uuid4().hex * 2,
                    state_code=SessionState.RUNNING,
                )
            )
        session.flush()
        conversations = _conversations(
            container, *_starts(container, supervise, work_max=1)
        )

        turn = _open(conversations, opened, service_user)

        assert _read(session, turn.session_id).state_code == SessionState.STARTING


class TestOpeningRefused:
    def test_a_draft_takes_none(
        self,
        session: DbSession,
        conversations: ConversationService,
        fake: _Sent,
        project: Project,
        service_user: User,
    ) -> None:
        """DB 334: its definition chat is the one session that writes its
        `project.md`."""
        with pytest.raises(
            InvalidOperationException,
            match="Cannot open a conversation with Pilot in .* because its project"
            " is a draft",
        ):
            _open(conversations, project, service_user)

        assert _rows(session, project) == []
        assert session.get(Environment, CALLER) is None
        assert fake.calls == []

    def test_an_archived_project_takes_none(
        self,
        session: DbSession,
        conversations: ConversationService,
        opened: Project,
        service_user: User,
    ) -> None:
        opened.archived = True
        session.flush()

        with pytest.raises(
            InvalidOperationException,
            match="Cannot open a conversation with Pilot in Soup club because its"
            " project is archived",
        ):
            _open(conversations, opened, service_user)

        assert _rows(session, opened) == []

    def test_no_project_has_the_id(
        self, conversations: ConversationService, service_user: User
    ) -> None:
        with pytest.raises(RecordNotFoundException):
            conversations.open(uuid.uuid4(), service_user, CALLER, None, WORDS)

    def test_without_a_controller_configured_none_starts(
        self,
        container: ServiceContainer,
        supervise: Supervise,
        fake: _Sent,
        opened: Project,
        service_user: User,
    ) -> None:
        conversations = _conversations(
            container, *_starts(container, supervise, controller_configured=False)
        )

        with pytest.raises(
            InvalidOperationException, match="no controller is configured"
        ):
            _open(conversations, opened, service_user)
