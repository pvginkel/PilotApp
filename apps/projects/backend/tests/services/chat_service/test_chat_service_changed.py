"""What changed in the project's record since the message before, carried before a later message's words in a project's chat (design 3 §5.3; F38.5; DB assertion 251; P-414). The list's own rules are `test_what_changed.py`'s."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy.orm import Session as DbSession

from app import models
from app.engine.views import utc_time
from app.models import Item, Project, User
from app.models.reference import CloseCause, RecordKind, SessionState
from app.services.chat_service import STORE_NOTIFICATION, ChatService
from app.services.container import ServiceContainer
from app.services.relay_service import RelayService
from app.services.session_record_service import read_records
from app.services.session_start_service import SessionStartService
from app.services.supervisor import LoopHandle
from app.services.what_changed import CHANGED_HEADING
from app.utils.after_commit import clear_after_commit_callbacks
from tests.services.chat_service.support import (
    STORE_REPO,
    _badge,
    _idle_chat,
    _send,
    _sends,
    _Sent,
    _up,
)
from tests.support.chats import close_chat
from tests.support.fake_sidecar import STORE_ENVIRONMENT_ID

pytestmark = pytest.mark.usefixtures("store")


def _ago(minutes: int) -> datetime:
    return datetime.now(UTC) - timedelta(minutes=minutes)


def _sent_at(db: DbSession, run_id: uuid.UUID, seq: int, at: datetime) -> None:
    """The chat's message `seq` sent at `at`, as its `send` record has it: a
    test's rows all date from the start of its one transaction."""
    for stored in read_records(db, run_id, kind=RecordKind.SEND, limit=1000):
        if stored.turn == seq:
            stored.record.at = at
    db.flush()


def _added(db: DbSession, item: Item, at: datetime) -> str:
    """The conftest's `item` added at `at`: the list naming it."""
    item.created_at = at
    db.flush()
    return (
        f"{CHANGED_HEADING}\n"
        f"{utc_time(at)} · item 1 added · decision · Which colour for the badge?"
    )


def _turn_ends(
    services: tuple[SessionStartService, RelayService],
    fake: _Sent,
    run: models.Session,
) -> None:
    """The chat's turn in flight ended, as its relay ends it."""
    clear_after_commit_callbacks()
    assert run.controller_session is not None
    fake.finish(STORE_ENVIRONMENT_ID, run.controller_session, "success", "Done.")
    services[1].relay(run.id, LoopHandle(f"relay:{run.id}"))
    clear_after_commit_callbacks()


class TestChanged:
    def test_a_later_message_carries_what_changed_once_before_its_words(
        self,
        session: DbSession,
        chats: ChatService,
        services: tuple[SessionStartService, RelayService],
        fake: _Sent,
        opened: Project,
        person: User,
        item: Item,
    ) -> None:
        """Its Turn's words and its `send`, which the chat and `chat.md` show,
        are the person's alone (V02); the message after it, nothing changed
        since, is its words alone (V01)."""
        run = _idle_chat(services, chats, session, fake, opened, person)
        _sent_at(session, run.id, 1, _ago(10))
        listed = _added(session, item, _ago(5))

        second = _send(chats, opened, person, "Two")
        _turn_ends(services, fake, run)
        third = _send(chats, opened, person, "Three")

        assert (second.message, second.words) == (f"{listed}\n\nTwo", "Two")
        assert third.message == "Three"
        assert fake.sent == [second.message, "Three"]
        assert _sends(session, run.id) == [(1, "One"), (2, "Two"), (3, "Three")]

    def test_the_five_parts_stand_in_their_order(
        self,
        session: DbSession,
        container: ServiceContainer,
        chats: ChatService,
        services: tuple[SessionStartService, RelayService],
        fake: _Sent,
        opened: Project,
        person: User,
        bea: User,
        item: Item,
    ) -> None:
        """The handbook's notice, what changed, the quoted item, the line
        naming the author, the words (V02)."""
        run = _idle_chat(services, chats, session, fake, opened, person)
        _sent_at(session, run.id, 1, _ago(10))
        listed = _added(session, item, _ago(5))
        container.document_service().bear_handbook(opened, "# Handbook\n")
        words = f'<quoted_item id="{item.id}">Badge</quoted_item id="{item.id}"> Blue.'

        turn = _send(chats, opened, bea, words)

        assert (turn.message, turn.words) == (
            f"{STORE_NOTIFICATION}\n\n"
            f"{listed}\n\n"
            f"{_badge(item)}\n\n"
            f"The message, from bea (member):\n{words}",
            words,
        )

    def test_a_change_made_while_its_opening_waits_on_its_start_is_in_the_next(
        self,
        session: DbSession,
        chats: ChatService,
        services: tuple[SessionStartService, RelayService],
        fake: _Sent,
        opened: Project,
        person: User,
        item: Item,
    ) -> None:
        """The opening's brief was composed before the change, and its Turn's
        `started_at` moves to the send, after it (V05)."""
        opening = _send(chats, opened, person, "One")
        clear_after_commit_callbacks()
        _sent_at(session, opening.session_id, 1, _ago(10))
        listed = _added(session, item, _ago(5))
        run = _up(services, session, opening.session_id)
        assert opening.started_at > item.created_at
        assert run.controller_session is not None
        fake.play(
            STORE_ENVIRONMENT_ID,
            run.controller_session,
            ['{"type": "system", "subtype": "init", "session_id": "conversation-1"}'],
        )
        _turn_ends(services, fake, run)

        assert _send(chats, opened, person, "Two").message == f"{listed}\n\nTwo"

    def test_a_retry_after_a_failed_send_carries_it_again(
        self,
        session: DbSession,
        chats: ChatService,
        services: tuple[SessionStartService, RelayService],
        fake: _Sent,
        opened: Project,
        person: User,
        item: Item,
    ) -> None:
        """What it listed reached no brain (V04)."""
        run = _idle_chat(services, chats, session, fake, opened, person)
        _sent_at(session, run.id, 1, _ago(10))
        listed = _added(session, item, _ago(5))
        fake.unreachable(STORE_ENVIRONMENT_ID)
        assert _send(chats, opened, person, "Two").error is not None
        fake.unreachable(STORE_ENVIRONMENT_ID, on=False)

        assert _send(chats, opened, person, "Two").message == f"{listed}\n\nTwo"

    @pytest.mark.parametrize("closed", [False, True])
    def test_the_chat_after_a_failed_start_carries_what_changed_before_it(
        self,
        session: DbSession,
        chats: ChatService,
        services: tuple[SessionStartService, RelayService],
        fake: _Sent,
        opened: Project,
        person: User,
        item: Item,
        closed: bool,
    ) -> None:
        """The message of a chat whose create the controller refused reached
        no brain, whether that chat starts afresh or, once it closed, the next
        one opens (V04); and what the message that did brought is not listed
        again (V20)."""
        services[0]._folder_wait, services[0]._folder_retry = 2.0, 0.05
        first = _idle_chat(services, chats, session, fake, opened, person)
        _sent_at(session, first.id, 1, _ago(180))
        listed = _added(session, item, _ago(150))
        close_chat(session, first, _ago(125), CloseCause.TIMEOUT)
        root = f"{STORE_REPO}/CLAUDE.md"
        fake.remove_file(STORE_ENVIRONMENT_ID, root)
        failed = _send(chats, opened, person, "Two")
        clear_after_commit_callbacks()
        run = _up(services, session, failed.session_id)
        assert (run.state_code, failed.error) == (SessionState.FAILED, None)
        fake.put_file(STORE_ENVIRONMENT_ID, root, b"# Pilot\n")
        if closed:
            close_chat(session, run, _ago(1), CloseCause.TIMEOUT)

        opening = _send(chats, opened, person, "Three")

        assert (opening.session_id == failed.session_id) is not closed
        assert f"\n\n{listed}\n\nThe message, from ada" in opening.message
        clear_after_commit_callbacks()
        run = _up(services, session, opening.session_id)
        assert run.controller_session is not None
        fake.play(
            STORE_ENVIRONMENT_ID,
            run.controller_session,
            ['{"type": "system", "subtype": "init", "session_id": "conversation-2"}'],
        )
        _turn_ends(services, fake, run)
        assert _send(chats, opened, person, "Four").message == "Four"
