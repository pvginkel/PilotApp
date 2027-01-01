"""A chat's title: a prompt's, and the one KubeCoder reports at each turn's end (DB 681)."""

import uuid
from datetime import UTC, datetime

from dependency_injector import providers
from sqlalchemy.orm import Session as DbSession

from app.models import Turn, User
from app.models.reference import TurnCause
from app.services.container import ServiceContainer
from app.services.relay_service import RelayService
from app.services.session_start_service import SessionStartService
from app.services.sse_connection_manager import SSEConnection
from app.services.standalone_chat_service import StandaloneChatService, prompt_title
from app.services.standalone_chat_title import StandaloneChatTitles
from app.utils.after_commit import clear_after_commit_callbacks
from tests.services.standalone_chat.support import (
    ENV,
    WORDS,
    _answered,
    _changes,
    _chat_id,
    _chat_of,
    _Chats,
    _first,
    _idle,
    _title,
    _up,
)


class TestPromptTitle:
    def test_a_short_prompt_is_its_lines_joined_and_trimmed(self) -> None:
        assert prompt_title("  Fix\nthe badge  ") == "Fix the badge"

    def test_it_is_cut_at_two_hundred_utf16_units_and_trimmed(self) -> None:
        assert prompt_title("a" * 198 + " b") == "a" * 198 + " b"
        assert prompt_title("a" * 199 + " bc") == "a" * 199 + "…"

    def test_a_character_that_would_straddle_the_bound_is_dropped(self) -> None:
        """An astral character is two units, as JavaScript counts it."""
        assert prompt_title("a" * 199 + "😀" + "b") == "a" * 199 + "…"
        assert prompt_title("a" * 198 + "😀") == "a" * 198 + "😀"


class TestTheTitle:
    """Once the first run's first turn has ended with no error, the title is
    the one KubeCoder reports for the session at each turn's end: the
    person's words where it is a prompt, never the session's name (DB 681;
    F179.6, F182.6)."""

    def test_a_title_set_or_generated_is_taken_as_it_reads_and_told(
        self,
        session: DbSession,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        titles: StandaloneChatTitles,
        fake: _Chats,
        person: User,
        connection: SSEConnection,
    ) -> None:
        run = _idle(services, chats, session, fake, person)
        chat_id = _chat_id(session, run.id)
        assert run.controller_session is not None
        fake.title_session(ENV, run.controller_session, "Badge renders twice")
        _changes(connection)

        assert _title(titles, session, chat_id) == "Badge renders twice"
        assert _changes(connection) == [(str(chat_id), "titled", None)]

        assert _title(titles, session, chat_id) == "Badge renders twice"
        assert _changes(connection) == []

    def test_a_later_prompt_is_its_persons_words_alone(
        self,
        session: DbSession,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        titles: StandaloneChatTitles,
        fake: _Chats,
        person: User,
        other: User,
    ) -> None:
        """KubeCoder takes the last prompt whole: the sender's line and the
        words, which Pilot sent."""
        run = _idle(services, chats, session, fake, person)
        chat_id = _chat_id(session, run.id)
        chats.send(chat_id, other, "And then\nthe header?")
        clear_after_commit_callbacks()
        assert run.controller_session is not None
        assert fake.session(ENV, run.controller_session).title == (
            "The message, from bo:\nAnd then\nthe header?"
        )

        assert _title(titles, session, chat_id) == "And then the header?"

    def test_a_prompt_as_kubecoder_titles_it_is_its_persons_words_so_titled(
        self,
        session: DbSession,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        titles: StandaloneChatTitles,
        fake: _Chats,
        person: User,
    ) -> None:
        words = "Why\n" + "twice " * 40
        first = _first(chats, person, words)
        clear_after_commit_callbacks()
        _up(services, session, first.session_id)
        run = _answered(services, session, fake, first.session_id)
        clear_after_commit_callbacks()
        chat_id = _chat_id(session, run.id)
        assert run.controller_session is not None
        fake.title_session(ENV, run.controller_session, prompt_title(first.message))
        _chat_of(session, run.id).title = "Retitled meanwhile"
        session.flush()

        assert _title(titles, session, chat_id) == prompt_title(words)

    def test_the_sessions_name_keeps_the_title(
        self,
        session: DbSession,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        titles: StandaloneChatTitles,
        fake: _Chats,
        person: User,
    ) -> None:
        run = _idle(services, chats, session, fake, person)
        assert run.controller_session is not None
        fake.title_session(ENV, run.controller_session, run.controller_session)

        assert _title(titles, session, _chat_id(session, run.id)) == WORDS

    def test_a_message_of_the_servers_own_keeps_the_title(
        self,
        session: DbSession,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        titles: StandaloneChatTitles,
        fake: _Chats,
        person: User,
    ) -> None:
        run = _idle(services, chats, session, fake, person)
        now = datetime.now(UTC)
        session.add(
            Turn(
                session_id=run.id,
                seq=2,
                message="continue",
                started_at=now,
                ended_at=now,
                cause_code=TurnCause.CARRY_ON,
            )
        )
        session.flush()
        assert run.controller_session is not None
        fake.title_session(ENV, run.controller_session, "continue")

        assert _title(titles, session, _chat_id(session, run.id)) == WORDS

    def test_a_failed_first_turn_keeps_the_first_title(
        self,
        session: DbSession,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        titles: StandaloneChatTitles,
        fake: _Chats,
        person: User,
    ) -> None:
        first = _first(chats, person)
        clear_after_commit_callbacks()
        _up(services, session, first.session_id)
        run = _answered(services, session, fake, first.session_id, error=True)
        clear_after_commit_callbacks()
        chat_id = _chat_id(session, run.id)
        chats.send(chat_id, person, "Once more?")
        clear_after_commit_callbacks()
        _answered(services, session, fake, run.id)
        clear_after_commit_callbacks()
        assert run.controller_session is not None
        fake.title_session(ENV, run.controller_session, "Badge renders twice")

        assert _title(titles, session, chat_id) == WORDS

    def test_before_its_first_turn_ends_nothing_is_read(
        self,
        session: DbSession,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        titles: StandaloneChatTitles,
        fake: _Chats,
        person: User,
    ) -> None:
        first = _first(chats, person)
        clear_after_commit_callbacks()
        run = _up(services, session, first.session_id)
        assert run.controller_session is not None
        fake.title_session(ENV, run.controller_session, "Badge renders twice")
        fake.calls.clear()

        assert _title(titles, session, _chat_id(session, run.id)) == WORDS
        assert fake.calls == []

    def test_a_read_that_fails_keeps_the_title(
        self,
        session: DbSession,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        titles: StandaloneChatTitles,
        fake: _Chats,
        person: User,
    ) -> None:
        run = _idle(services, chats, session, fake, person)
        assert run.controller_session is not None
        fake.title_session(ENV, run.controller_session, "Badge renders twice")
        fake.outage()

        assert _title(titles, session, _chat_id(session, run.id)) == WORDS

    def test_a_turns_end_asks_for_the_read_once_it_commits(
        self,
        session: DbSession,
        container: ServiceContainer,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        fake: _Chats,
        person: User,
        titles: StandaloneChatTitles,
    ) -> None:
        """The relay's turn end asks; the read runs on a loop of its own."""
        container.standalone_chat_titles.override(providers.Object(titles))
        asked: list[uuid.UUID] = []
        titles.ask = asked.append  # type: ignore[method-assign]
        try:
            first = _first(chats, person)
            clear_after_commit_callbacks()
            _up(services, session, first.session_id)
            _answered(services, session, fake, first.session_id)
        finally:
            container.standalone_chat_titles.reset_last_overriding()

        assert asked == [_chat_id(session, first.session_id)]
