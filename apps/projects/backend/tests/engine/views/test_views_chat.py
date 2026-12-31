"""The read-only view `chat.md`, its shape pinned, with its hash computed on render."""

import hashlib
import uuid

import pytest
from sqlalchemy.orm import Session as DbSession

from app import models
from app.database import scoped_session
from app.engine.bus import EngineEvent, ProjectChanged, TreeHashMoved
from app.engine.closed_chats import ClosedChats
from app.engine.views import (
    CONVERSATION_HEADING,
    READONLY,
    Rendering,
    ViewService,
    caller_named,
    project_chats,
    utc_time,
)
from app.models import Environment, Project, User
from app.models.reference import ChatKind, CloseCause, RecordKind
from app.services.container import ServiceContainer
from app.utils.after_commit import clear_after_commit_callbacks
from tests.engine.views.support import _at
from tests.support.chats import (
    ChatWriter,
    close_chat,
    close_conversation,
    open_chat,
    open_conversation,
)
from tests.support.environments import add_environment

_COMMENT = f"<!-- {READONLY} -->"


def _writer(
    session: DbSession, container: ServiceContainer, run: models.Session
) -> ChatWriter:
    return ChatWriter(session, container.session_record_service(), run)


def _rendering(rendering: Rendering) -> str:
    assert rendering.hash == hashlib.sha256(rendering.text.encode()).hexdigest()
    return rendering.text


def _views(session: DbSession, container: ServiceContainer) -> ViewService:
    """A view service keeping closed chats of its own, none yet."""
    return ViewService(session, container.engine_bus(), ClosedChats())


def _reads(monkeypatch: pytest.MonkeyPatch) -> list[uuid.UUID]:
    """The chats whose records each render reads, in order."""
    read: list[uuid.UUID] = []
    conversation = ViewService._conversation

    def reading(views: ViewService, session_id: uuid.UUID) -> list[str]:
        read.append(session_id)
        return conversation(views, session_id)

    monkeypatch.setattr(ViewService, "_conversation", reading)
    return read


class TestChatView:
    """`chat.md` (design 3 §10; F74; D7)."""

    def test_a_project_with_no_chat_has_the_comment_alone(
        self, container: ServiceContainer, project: Project
    ) -> None:
        assert _rendering(container.view_service().chat(project)) == f"{_COMMENT}\n"

    def test_a_chat_shows_the_messages_and_pilots_main_thread_text(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        person: User,
    ) -> None:
        run = open_chat(session, project, opened_at=_at(9))
        chat = _writer(session, container, run)
        asked = chat.message(person, "What next?\n")
        said = chat.assistant(
            [
                {"type": "thinking", "thinking": "The plan first."},
                {"type": "text", "text": "Two things."},
                {"type": "text", "text": "  "},
            ]
        )
        chat.call("toolu_1", "Read")
        chat.line(
            {
                "type": "user",
                "message": {
                    "content": [
                        {
                            "type": "tool_result",
                            "tool_use_id": "toolu_1",
                            "content": "x",
                        }
                    ]
                },
            }
        )
        chat.text("A sub-agent's words.", parent="toolu_2")
        chat.line({"type": "system", "subtype": "init"})
        chat.line("not JSON")
        chat.text("First, the stock.", "Then the bread.")
        quoted = '<quoted_block id="i/D1">Leek</quoted_block id="i/D1"> Why leek?'
        again = chat.message(person, quoted)
        answered = chat.text("Because it is milder.")

        text = _rendering(container.view_service().chat(project))

        assert (
            text
            == "\n\n".join(
                [
                    _COMMENT,
                    "## Chat · opened 2026-10-12T09:00:00Z",
                    f"**ada** · {utc_time(asked.at)}",
                    "What next?",
                    f"**agent** · {utc_time(said.at)}",
                    "Two things.",
                    "First, the stock.",
                    "Then the bread.",
                    f"**ada** · {utc_time(again.at)}",
                    quoted,
                    f"**agent** · {utc_time(answered.at)}",
                    "Because it is milder.",
                    "Open",
                ]
            )
            + "\n"
        )

    def test_an_effect_stands_where_its_call_ran(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        person: User,
    ) -> None:
        run = open_chat(session, project, opened_at=_at(9))
        chat = _writer(session, container, run)
        chat.message(person, "Leek, please.")
        first = chat.call("toolu_1")
        chat.text("Recorded.")
        # A call's effect recorded before the relay recorded the call.
        chat.effect("toolu_2", "Marked done", "Build notes")
        chat.call("toolu_2", "mcp__pilot__mark")
        chat.effect("toolu_1", "Answered", "D1 · Which stock?")
        chat.effect(None, "Finished", "Soup club")
        chat.text("All done.")

        text = _rendering(container.view_service().chat(project))

        assert text.split("\n\n")[4:] == [
            f"**agent** · {utc_time(first.at)}",
            "Answered · D1 · Which stock?",
            "Recorded.",
            "Marked done · Build notes",
            "Finished · Soup club",
            "All done.",
            "Open\n",
        ]

    def test_a_chat_pilot_speaks_first_in_opens_with_its_line(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
    ) -> None:
        run = open_chat(session, project, opened_at=_at(9))
        chat = _writer(session, container, run)
        chat.server_turn("Your save of `draft-1/project.md` is held.")
        fixed = chat.effect("toolu_1", "Added", "Action · Store the key")

        text = _rendering(container.view_service().chat(project))

        assert text.split("\n\n")[2:] == [
            f"**agent** · {utc_time(fixed.at)}",
            "Added · Action · Store the key",
            "Open\n",
        ]

    def test_the_chats_are_oldest_first_the_definition_chat_first_each_closed(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        person: User,
    ) -> None:
        earlier = open_chat(session, project, opened_at=_at(10))
        close_chat(session, earlier, _at(10, 30), CloseCause.TIMEOUT)
        definition = open_chat(
            session, project, kind=ChatKind.DEFINITION, opened_at=_at(12)
        )
        close_chat(session, definition, _at(12, 5), CloseCause.CREATED)
        later = open_chat(session, project, opened_at=_at(11))
        _writer(session, container, later).message(person, "Later.")

        text = _rendering(container.view_service().chat(project))

        assert [
            paragraph
            for paragraph in text.rstrip("\n").split("\n\n")
            if paragraph.startswith(("## ", "Closed", "Open"))
        ] == [
            "## Chat · opened 2026-10-12T12:00:00Z",
            "Closed 2026-10-12T12:05:00Z",
            "## Chat · opened 2026-10-12T10:00:00Z",
            "Closed 2026-10-12T10:30:00Z",
            "## Chat · opened 2026-10-12T11:00:00Z",
            "Open",
        ]
        assert [listed.chat.id for listed in project_chats(session, project.id)] == [
            definition.id,
            earlier.id,
            later.id,
        ]

    def test_a_closed_chat_is_read_once_and_an_open_one_at_every_render(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        person: User,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        closed = open_chat(session, project, opened_at=_at(9))
        _writer(session, container, closed).message(person, "Earlier.")
        close_chat(session, closed, _at(9, 30), CloseCause.TIMEOUT)
        running = open_chat(session, project, opened_at=_at(10))
        _writer(session, container, running).message(person, "Now.")
        views = _views(session, container)
        read = _reads(monkeypatch)

        first = views.chat(project)
        again = views.chat(project)

        assert again == first
        assert "Earlier." in first.text
        assert read == [closed.id, running.id, running.id]

    def test_the_containers_view_services_share_one_read_of_a_closed_chat(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        person: User,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        # Each request and transaction builds a ViewService of its own; the
        # container hands every one the same ClosedChats.
        closed = open_chat(session, project, opened_at=_at(9))
        _writer(session, container, closed).message(person, "Earlier.")
        close_chat(session, closed, _at(9, 30), CloseCause.TIMEOUT)
        one, other = container.view_service(), container.view_service()
        read = _reads(monkeypatch)

        first = one.chat(project)
        again = other.chat(project)

        assert one is not other
        assert again == first
        assert "Earlier." in first.text
        assert read == [closed.id]

    def test_a_record_a_closed_chat_takes_after_its_render_shows_in_the_next(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        person: User,
    ) -> None:
        # A Finish or Reopen while the chat's start sends its brief leaves the
        # turn's records after the close (slice 022's B7).
        run = open_chat(session, project, opened_at=_at(9))
        chat = _writer(session, container, run)
        chat.message(person, "Finish it.")
        close_chat(session, run, _at(9, 30), CloseCause.FINISHED)
        views = _views(session, container)
        views.chat(project)

        chat.text("Finished.")

        assert "Finished." in _rendering(views.chat(project))

    def test_a_record_taken_while_a_closed_chat_is_read_shows_in_the_next_render(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        person: User,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        run = open_chat(session, project, opened_at=_at(9))
        chat = _writer(session, container, run)
        chat.message(person, "Finish it.")
        close_chat(session, run, _at(9, 30), CloseCause.FINISHED)
        views = _views(session, container)
        conversation = ViewService._conversation
        late: list[str] = []

        def reading(views: ViewService, session_id: uuid.UUID) -> list[str]:
            paragraphs = conversation(views, session_id)
            if not late:
                late.append("Late.")
                chat.text("Late.")
            return paragraphs

        monkeypatch.setattr(ViewService, "_conversation", reading)

        assert "Late." not in views.chat(project).text
        assert "Late." in _rendering(views.chat(project))

    def test_a_record_rolled_back_never_shows_once_another_takes_its_place(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        person: User,
    ) -> None:
        run = open_chat(session, project, opened_at=_at(9))
        chat = _writer(session, container, run)
        chat.message(person, "Finish it.")
        close_chat(session, run, _at(9, 30), CloseCause.FINISHED)
        views = _views(session, container)
        nested = session.begin_nested()
        chat.text("Rolled back.")
        assert "Rolled back." in views.chat(project).text
        nested.rollback()

        chat.text("Kept.")

        text = _rendering(views.chat(project))
        assert "Kept." in text
        assert "Rolled back." not in text

    def test_another_projects_chats_are_not_in_it(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        person: User,
    ) -> None:
        other = Project(created_by_user_id=person.id)
        session.add(other)
        session.flush()
        _writer(session, container, open_chat(session, other)).message(person, "Hi.")

        assert _rendering(container.view_service().chat(project)) == f"{_COMMENT}\n"

    def test_a_record_it_shows_moves_its_hash_after_the_commit(
        self,
        session: DbSession,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        project: Project,
        person: User,
    ) -> None:
        run = open_chat(session, project)
        chat = _writer(session, container, run)
        path = f"draft-{project.number}/chat.md"
        views = container.view_service()

        with scoped_session(container):
            chat.message(person, "What next?")
            assert engine_events == []
        sent = views.chat(project).hash
        with scoped_session(container):
            chat.text("Two things.")
        said = views.chat(project).hash
        with scoped_session(container):
            chat.call("toolu_1")
        with scoped_session(container):
            chat.effect("toolu_1", "Answered", "D1 · Which stock?")

        assert engine_events == [
            TreeHashMoved(path, sent),
            TreeHashMoved(path, said),
            TreeHashMoved(path, said),
            TreeHashMoved(path, views.chat(project).hash),
        ]

    def test_a_record_it_does_not_show_moves_nothing(
        self,
        session: DbSession,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        project: Project,
        person: User,
    ) -> None:
        chat = _writer(session, container, open_chat(session, project))
        chat.message(person, "What next?")
        records = container.session_record_service()
        clear_after_commit_callbacks()

        with scoped_session(container):
            chat.line({"type": "system", "subtype": "init"})
            chat.assistant([{"type": "thinking", "thinking": "Hm."}])
            chat.text("A sub-agent's words.", parent="toolu_2")
            records.append(chat.run.id, RecordKind.SERVER, payload={"type": "closed"})
            assert chat.turn is not None
            records.append(
                chat.run.id,
                RecordKind.RESULT,
                payload={"turn": 1, "isError": False},
                turn_id=chat.turn.id,
                raw_offset=900,
                controller_session="session-1",
            )

        assert engine_events == []

    def test_a_work_sessions_record_moves_no_chat(
        self,
        session: DbSession,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        project_session: models.Session,
    ) -> None:
        chat = _writer(session, container, project_session)
        chat.server_turn("Build it.")

        with scoped_session(container):
            chat.text("Built.")

        assert engine_events == []

    def test_chats_moved_tells_the_bus_of_the_file_and_the_project(
        self,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        project: Project,
    ) -> None:
        views = container.view_service()
        with scoped_session(container):
            views.chats_moved(project)
            assert engine_events == []

        assert engine_events == [
            TreeHashMoved(f"draft-{project.number}/chat.md", views.chat(project).hash),
            ProjectChanged(project.id),
        ]


@pytest.fixture
def caller(session: DbSession) -> Environment:
    """The environment a conversation is opened from."""
    row = add_environment(session, "example-recipebox-1a2b3c", "RecipeBox-2")
    session.add(row)
    session.flush()
    return row


_HEADING = (
    "## Conversation with a session in RecipeBox-2"
    " (example-recipebox-1a2b3c, session ui-sweep-triage)"
)


class TestConversationsInChatView:
    """A conversation's transcript in `chat.md`, beside the chats' (F150.12)."""

    def test_a_conversation_stands_under_a_heading_naming_its_caller(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        service_user: User,
        caller: Environment,
    ) -> None:
        run = open_conversation(
            session,
            project,
            caller,
            caller_session="ui-sweep-triage",
            opened_at=_at(9),
        )
        conversation = _writer(session, container, run)
        asked = conversation.message(service_user, "How is the stock going?\n")
        conversation.call("toolu_1")
        conversation.effect("toolu_1", "Added", "Action · Taste the stock")
        said = conversation.text("Simmering.")
        # The server's follow-up, sent after the caller's turn ended: no `send`.
        conversation.server_turn("Your save of `soup-club/plan.json` is held.")
        conversation.text("Saved now.")
        again = conversation.message(service_user, "And the bread?")

        text = _rendering(container.view_service().chat(project))

        assert (
            text
            == "\n\n".join(
                [
                    _COMMENT,
                    f"{_HEADING} · opened 2026-10-12T09:00:00Z",
                    f"**fleet** · {utc_time(asked.at)}",
                    "How is the stock going?",
                    f"**agent** · {utc_time(asked.at)}",
                    "Added · Action · Taste the stock",
                    "Simmering.",
                    "Saved now.",
                    f"**fleet** · {utc_time(again.at)}",
                    "And the bread?",
                    "Open",
                ]
            )
            + "\n"
        )
        assert said.at >= asked.at

    def test_its_heading_names_the_caller_as_its_brief_does(
        self, caller: Environment
    ) -> None:
        assert CONVERSATION_HEADING == "Conversation with a session in"
        assert (
            f"## {CONVERSATION_HEADING} {caller_named(caller, 'ui-sweep-triage')}"
            == (_HEADING)
        )

    def test_one_whose_call_named_no_session_is_headed_by_its_environment_alone(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        caller: Environment,
    ) -> None:
        open_conversation(session, project, caller, opened_at=_at(9))

        text = _rendering(container.view_service().chat(project))

        assert text == (
            f"{_COMMENT}\n\n"
            "## Conversation with a session in RecipeBox-2 (example-recipebox-1a2b3c)"
            " · opened 2026-10-12T09:00:00Z\n\n"
            "Open\n"
        )

    def test_the_chats_and_the_conversations_are_in_the_order_they_opened(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        caller: Environment,
    ) -> None:
        """The definition chat first, as among the chats alone; each closed
        one ends with its close's stamp."""
        first = open_conversation(
            session, project, caller, caller_session="one", opened_at=_at(9)
        )
        close_conversation(session, first, _at(9, 30), CloseCause.ENDED)
        chat = open_chat(session, project, opened_at=_at(10))
        close_chat(session, chat, _at(10, 30), CloseCause.TIMEOUT)
        open_conversation(
            session, project, caller, caller_session="two", opened_at=_at(11)
        )
        definition = open_chat(
            session, project, kind=ChatKind.DEFINITION, opened_at=_at(12)
        )
        close_chat(session, definition, _at(12, 5), CloseCause.CREATED)
        open_chat(session, project, opened_at=_at(13))
        open_conversation(session, project, caller, opened_at=_at(14))
        named = (
            "## Conversation with a session in RecipeBox-2 (example-recipebox-1a2b3c"
        )

        text = _rendering(container.view_service().chat(project))

        assert [
            paragraph
            for paragraph in text.rstrip("\n").split("\n\n")
            if paragraph.startswith(("## ", "Closed", "Open"))
        ] == [
            "## Chat · opened 2026-10-12T12:00:00Z",
            "Closed 2026-10-12T12:05:00Z",
            f"{named}, session one) · opened 2026-10-12T09:00:00Z",
            "Closed 2026-10-12T09:30:00Z",
            "## Chat · opened 2026-10-12T10:00:00Z",
            "Closed 2026-10-12T10:30:00Z",
            f"{named}, session two) · opened 2026-10-12T11:00:00Z",
            "Open",
            "## Chat · opened 2026-10-12T13:00:00Z",
            "Open",
            f"{named}) · opened 2026-10-12T14:00:00Z",
            "Open",
        ]
        # The chats a person reads are the chats alone.
        assert len(project_chats(session, project.id)) == 3

    def test_a_closed_conversation_is_read_once_until_it_takes_a_record(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        service_user: User,
        caller: Environment,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """A stopped turn of an ended conversation ends after its close."""
        run = open_conversation(session, project, caller, opened_at=_at(9))
        conversation = _writer(session, container, run)
        conversation.message(service_user, "Earlier.")
        close_conversation(session, run, _at(9, 30), CloseCause.ENDED)
        views = _views(session, container)
        read = _reads(monkeypatch)

        first = views.chat(project)
        again = views.chat(project)

        assert again == first
        assert "Earlier." in first.text
        assert read == [run.id]

        conversation.text("One more line.")

        assert "One more line." in views.chat(project).text

    def test_another_projects_conversations_are_not_in_it(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        person: User,
        service_user: User,
        caller: Environment,
    ) -> None:
        other = Project(created_by_user_id=person.id)
        session.add(other)
        session.flush()
        run = open_conversation(session, other, caller)
        _writer(session, container, run).message(service_user, "Hi.")

        assert _rendering(container.view_service().chat(project)) == f"{_COMMENT}\n"

    def test_a_record_of_it_the_file_shows_moves_its_hash_after_the_commit(
        self,
        session: DbSession,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        project: Project,
        service_user: User,
        caller: Environment,
    ) -> None:
        run = open_conversation(session, project, caller)
        conversation = _writer(session, container, run)
        path = f"draft-{project.number}/chat.md"
        views = container.view_service()

        with scoped_session(container):
            conversation.message(service_user, "How is the stock going?")
            assert engine_events == []
        sent = views.chat(project).hash
        with scoped_session(container):
            conversation.text("Simmering.")
        with scoped_session(container):
            conversation.line({"type": "system", "subtype": "init"})

        assert engine_events == [
            TreeHashMoved(path, sent),
            TreeHashMoved(path, views.chat(project).hash),
        ]
        assert sent != views.chat(project).hash
