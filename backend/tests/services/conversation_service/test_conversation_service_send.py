"""A conversation's later messages, one in flight at a time; the handbook's notice (design 3 §5.3); the pause; and the store's update (F144.2; DB 282, 335)."""

import threading
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from flask import Flask
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app.database import scoped_session
from app.exceptions import InvalidOperationException, RecordNotFoundException
from app.models import (
    Conversation,
    Environment,
    Item,
    Project,
    ProjectTransition,
    Turn,
    User,
)
from app.models.reference import CloseCause, SessionState, TransitionKind
from app.schemas.timeline_work import HeldReason
from app.services.chat_service import HANDBOOK_CHANGED_TOTAL, STORE_NOTIFICATION
from app.services.container import ServiceContainer
from app.services.conversation_service import ConversationService
from app.services.relay_service import RelayService
from app.services.session_start_service import SessionStartService
from app.services.start_gate import Held
from app.services.supervisor import LoopHandle
from app.services.what_changed import what_changed
from app.utils.after_commit import clear_after_commit_callbacks
from tests.services.conversation_service.support import (
    CALLER,
    CALLER_SESSION,
    KIND,
    _callbacks,
    _committed_idle,
    _conversations,
    _idle,
    _open,
    _read,
    _row,
    _rows,
    _sends,
    _Sent,
    _starts,
    _turns,
    _up,
)
from tests.support.chats import ChatWriter, open_chat
from tests.support.fake_sidecar import STORE_ENVIRONMENT_ID
from tests.support.locks import in_thread, lock_waits
from tests.support.store_updates import hold, lift
from tests.support.supervisor import WAIT_SECONDS, Supervise, metric_value, wait_until

pytestmark = pytest.mark.usefixtures("store")


class TestSend:
    def test_a_message_to_its_idle_conversation_is_a_turn_of_it_its_words_alone(
        self,
        session: DbSession,
        conversations: ConversationService,
        services: tuple[SessionStartService, RelayService],
        fake: _Sent,
        opened: Project,
        service_user: User,
    ) -> None:
        run = _idle(services, conversations, session, fake, opened, service_user)

        turn = conversations.send(run.id, service_user, "Two")

        assert (turn.session_id, turn.seq, turn.message, turn.words) == (
            run.id,
            2,
            "Two",
            "Two",
        )
        assert (turn.author_user_id, turn.error) == (service_user.id, None)
        assert fake.sent == ["Two"]
        assert _read(session, run.id).state_code == SessionState.RUNNING
        assert _sends(session, run.id) == [(1, "One"), (2, "Two")]
        assert len(_rows(session, opened)) == 1

    def test_what_changed_in_the_record_is_no_part_of_its_message(
        self,
        session: DbSession,
        conversations: ConversationService,
        services: tuple[SessionStartService, RelayService],
        fake: _Sent,
        opened: Project,
        person: User,
        service_user: User,
        item: Item,
    ) -> None:
        """A project's chat alone carries it, which would list the item, added
        since its own message (F38.5)."""
        now = datetime.now(UTC)
        chat = open_chat(session, opened)
        ChatWriter(session, conversations.records, chat).reached(
            person, "How far?", now - timedelta(minutes=10)
        )
        run = _idle(services, conversations, session, fake, opened, service_user)
        assert len(what_changed(session, opened)) == 2

        assert conversations.send(run.id, service_user, "Two").message == "Two"

    def test_a_message_while_a_turn_of_it_runs_is_refused_and_nothing_queued(
        self,
        session: DbSession,
        conversations: ConversationService,
        services: tuple[SessionStartService, RelayService],
        fake: _Sent,
        opened: Project,
        service_user: User,
    ) -> None:
        """DB 336: read from the record, with no call to the controller."""
        first = _open(conversations, opened, service_user, "One")
        clear_after_commit_callbacks()
        _up(services, session, first.session_id)
        fake.calls.clear()

        with pytest.raises(
            InvalidOperationException,
            match="Cannot send a message to Pilot in Soup club because a turn of"
            " its conversation is in flight",
        ):
            conversations.send(first.session_id, service_user, "Two")

        assert fake.calls == []
        assert fake.sent == [first.message]
        assert _sends(session, first.session_id) == [(1, "One")]
        assert _turns(session) == 1

    @pytest.mark.parametrize("state", [SessionState.HELD, SessionState.STARTING])
    def test_a_message_while_its_start_is_held_or_under_way_is_refused(
        self,
        session: DbSession,
        conversations: ConversationService,
        opened: Project,
        service_user: User,
        state: SessionState,
    ) -> None:
        first = _open(conversations, opened, service_user)
        _read(session, first.session_id).state_code = state
        session.flush()

        with pytest.raises(
            InvalidOperationException, match="a turn of its conversation is in flight"
        ):
            conversations.send(first.session_id, service_user, "Again")

        assert _turns(session) == 1

    def test_a_stopped_turn_still_ending_is_refused(
        self,
        session: DbSession,
        conversations: ConversationService,
        services: tuple[SessionStartService, RelayService],
        fake: _Sent,
        opened: Project,
        person: User,
        service_user: User,
    ) -> None:
        """A turn stopped and still relayed to its end is in flight."""
        first = _open(conversations, opened, service_user, "One")
        clear_after_commit_callbacks()
        _up(services, session, first.session_id)
        services[0].stop_chat(session, first.session_id, person, "stop Pilot")
        clear_after_commit_callbacks()
        run = _read(session, first.session_id)
        assert (run.state_code, run.turn_ended_at) == (SessionState.STOPPED, None)

        with pytest.raises(
            InvalidOperationException, match="a turn of its conversation is in flight"
        ):
            conversations.send(first.session_id, service_user, "Two")

        assert _turns(session) == 1

    def test_an_interrupted_conversation_is_kept_for_the_next_message(
        self,
        session: DbSession,
        conversations: ConversationService,
        services: tuple[SessionStartService, RelayService],
        fake: _Sent,
        opened: Project,
        service_user: User,
    ) -> None:
        run = _idle(services, conversations, session, fake, opened, service_user)
        run.state_code = SessionState.STOPPED
        session.flush()

        turn = conversations.send(run.id, service_user, "Two")

        assert (turn.session_id, turn.seq, turn.message) == (run.id, 2, "Two")
        assert fake.sent == ["Two"]

    def test_one_whose_start_failed_starts_afresh_briefed_in_the_same_conversation(
        self,
        session: DbSession,
        container: ServiceContainer,
        conversations: ConversationService,
        opened: Project,
        service_user: User,
    ) -> None:
        first = _open(conversations, opened, service_user, "One")
        clear_after_commit_callbacks()
        container.environment_service().ensure_environment(
            session, STORE_ENVIRONMENT_ID
        )
        run = _read(session, first.session_id)
        run.environment_id = STORE_ENVIRONMENT_ID
        run.controller_session, run.token_hash = "claude-1", "a" * 64
        run.state_code, run.error = SessionState.FAILED, "the create was refused"
        first.ended_at = run.turn_ended_at = datetime.now(UTC)
        session.flush()

        second = conversations.send(first.session_id, service_user, "Two")

        assert second.session_id == first.session_id
        run = _read(session, first.session_id)
        assert (run.state_code, run.error, run.controller_session) == (
            SessionState.STARTING,
            None,
            None,
        )
        assert (second.seq, second.words, second.author_user_id) == (
            2,
            "Two",
            service_user.id,
        )
        assert second.message == container.brief_service().conversation(
            opened,
            session.get_one(Environment, CALLER),
            CALLER_SESSION,
            "Two",
            second.started_at,
        )
        assert run.turns == 2
        assert _sends(session, run.id) == [(1, "One"), (2, "Two")]
        assert "_LoopStart" in _callbacks()
        assert len(_rows(session, opened)) == 1

    def test_one_stopped_before_its_brief_went_out_starts_afresh_and_reaches_the_brain(
        self,
        session: DbSession,
        conversations: ConversationService,
        services: tuple[SessionStartService, RelayService],
        fake: _Sent,
        opened: Project,
        person: User,
        service_user: User,
    ) -> None:
        first = _open(conversations, opened, service_user, "One")
        clear_after_commit_callbacks()
        services[0].stop_chat(session, first.session_id, person, "stop Pilot")
        clear_after_commit_callbacks()
        assert _read(session, first.session_id).state_code == SessionState.STOPPED

        second = conversations.send(first.session_id, service_user, "Two")

        assert (second.session_id, second.seq, second.error) == (
            first.session_id,
            2,
            None,
        )
        assert second.message.startswith(KIND)
        clear_after_commit_callbacks()
        run = _up(services, session, first.session_id)
        assert (run.state_code, run.environment_id) == (
            SessionState.RUNNING,
            STORE_ENVIRONMENT_ID,
        )
        assert fake.sent == [second.message]
        assert _sends(session, run.id) == [(1, "One"), (2, "Two")]

    def test_each_conversation_takes_its_own_turns(
        self,
        session: DbSession,
        conversations: ConversationService,
        services: tuple[SessionStartService, RelayService],
        fake: _Sent,
        opened: Project,
        service_user: User,
    ) -> None:
        """A turn in flight in one refuses no message to another."""
        idle = _idle(services, conversations, session, fake, opened, service_user)
        busy = _open(conversations, opened, service_user, "Another")
        clear_after_commit_callbacks()
        _up(services, session, busy.session_id)

        turn = conversations.send(idle.id, service_user, "Two")

        assert (turn.session_id, turn.seq, turn.error) == (idle.id, 2, None)
        assert _sends(session, busy.session_id) == [(1, "Another")]


class TestSendRefused:
    def test_a_closed_conversation_takes_no_turn(
        self,
        session: DbSession,
        conversations: ConversationService,
        services: tuple[SessionStartService, RelayService],
        fake: _Sent,
        opened: Project,
        service_user: User,
    ) -> None:
        """DB 334."""
        run = _idle(services, conversations, session, fake, opened, service_user)
        conversation = session.get_one(Conversation, run.id)
        conversation.closed_at = datetime.now(UTC)
        conversation.close_cause_code = CloseCause.ENDED
        session.flush()

        with pytest.raises(
            InvalidOperationException,
            match="Cannot send a message to Pilot in Soup club because its"
            " conversation is closed",
        ):
            conversations.send(run.id, service_user, "Two")

        assert fake.sent == []
        assert _turns(session) == 1

    def test_a_closed_conversation_whose_start_failed_starts_no_more(
        self,
        session: DbSession,
        conversations: ConversationService,
        opened: Project,
        service_user: User,
    ) -> None:
        first = _open(conversations, opened, service_user, "One")
        run = _read(session, first.session_id)
        run.state_code = SessionState.FAILED
        first.ended_at = run.turn_ended_at = datetime.now(UTC)
        conversation = session.get_one(Conversation, run.id)
        conversation.closed_at = datetime.now(UTC)
        conversation.close_cause_code = CloseCause.TIMEOUT
        session.flush()

        with pytest.raises(
            InvalidOperationException, match="its conversation is closed"
        ):
            conversations.send(run.id, service_user, "Two")

        assert _turns(session) == 1

    def test_an_archived_projects_conversation_takes_no_turn(
        self,
        session: DbSession,
        conversations: ConversationService,
        services: tuple[SessionStartService, RelayService],
        fake: _Sent,
        opened: Project,
        service_user: User,
    ) -> None:
        run = _idle(services, conversations, session, fake, opened, service_user)
        opened.archived = True
        session.flush()

        with pytest.raises(InvalidOperationException, match="its project is archived"):
            conversations.send(run.id, service_user, "Two")

        assert fake.sent == []

    def test_no_conversation_has_the_id(
        self,
        session: DbSession,
        conversations: ConversationService,
        opened: Project,
        service_user: User,
    ) -> None:
        """A chat's id among them: a Chat is no Conversation."""
        chat = open_chat(session, opened)

        for unknown in (uuid.uuid4(), chat.id):
            with pytest.raises(RecordNotFoundException):
                conversations.send(unknown, service_user, "Two")


class TestHandbookNotice:
    """A conversation's turn takes the notice as a chat's does (design 3
    §5.3, §6.3; D052)."""

    def test_a_turn_after_the_handbook_changed_opens_with_the_notice_counted(
        self,
        session: DbSession,
        container: ServiceContainer,
        conversations: ConversationService,
        services: tuple[SessionStartService, RelayService],
        fake: _Sent,
        opened: Project,
        service_user: User,
    ) -> None:
        run = _idle(services, conversations, session, fake, opened, service_user)
        container.document_service().bear_handbook(opened, "# Handbook\n")
        counted = metric_value(HANDBOOK_CHANGED_TOTAL, project=str(opened.id))

        turn = conversations.send(run.id, service_user, "Two")

        assert (turn.message, turn.words) == (f"{STORE_NOTIFICATION}\n\nTwo", "Two")
        assert fake.sent == [turn.message]
        assert metric_value(HANDBOOK_CHANGED_TOTAL, project=str(opened.id)) == (
            counted + 1
        )

    def test_the_notice_comes_once_per_change(
        self,
        session: DbSession,
        container: ServiceContainer,
        conversations: ConversationService,
        services: tuple[SessionStartService, RelayService],
        fake: _Sent,
        opened: Project,
        service_user: User,
    ) -> None:
        run = _idle(services, conversations, session, fake, opened, service_user)
        container.document_service().bear_handbook(opened, "# Handbook\n")
        conversations.send(run.id, service_user, "Two")
        clear_after_commit_callbacks()
        run = _read(session, run.id)
        assert run.controller_session is not None
        fake.finish(STORE_ENVIRONMENT_ID, run.controller_session, "success", "Done.")
        services[1].relay(run.id, LoopHandle(f"relay:{run.id}"))
        clear_after_commit_callbacks()

        turn = conversations.send(run.id, service_user, "Three")

        assert turn.message == "Three"

    def test_a_handbook_unchanged_since_its_last_turn_brings_none(
        self,
        session: DbSession,
        container: ServiceContainer,
        conversations: ConversationService,
        services: tuple[SessionStartService, RelayService],
        fake: _Sent,
        opened: Project,
        service_user: User,
    ) -> None:
        container.document_service().bear_handbook(opened, "# Handbook\n")
        run = _idle(services, conversations, session, fake, opened, service_user)

        turn = conversations.send(run.id, service_user, "Two")

        assert turn.message == "Two"


class TestInAPausedProject:
    def test_its_brief_says_the_project_is_paused(
        self,
        session: DbSession,
        conversations: ConversationService,
        opened: Project,
        person: User,
        service_user: User,
    ) -> None:
        opened.paused = True
        session.add(
            ProjectTransition(
                project_id=opened.id,
                kind_code=TransitionKind.PAUSED,
                at=datetime.now(UTC),
                by_user_id=person.id,
            )
        )
        session.flush()

        turn = _open(conversations, opened, service_user)

        assert "\nThe project is paused since " in turn.message

    def test_its_start_and_its_next_message_go_on_under_the_pause(
        self,
        session: DbSession,
        conversations: ConversationService,
        services: tuple[SessionStartService, RelayService],
        fake: _Sent,
        opened: Project,
        person: User,
        service_user: User,
    ) -> None:
        """DB 335: never held by the pause."""
        opened.paused = True
        session.add(
            ProjectTransition(
                project_id=opened.id,
                kind_code=TransitionKind.PAUSED,
                at=datetime.now(UTC),
                by_user_id=person.id,
            )
        )
        session.flush()

        run = _idle(services, conversations, session, fake, opened, service_user)
        other = _open(conversations, opened, service_user, "Another")

        assert _read(session, other.session_id).state_code == SessionState.STARTING
        assert "_LoopStart" in _callbacks()
        turn = conversations.send(run.id, service_user, "Two")
        assert turn.error is None
        assert fake.sent == ["Two"]


class TestUnderTheStoresUpdate:
    """While a Store Update is unlifted no message is taken, the opening's
    included, and a start that passed that read is held at the gate, as a
    chat's (F144.2; DB 282, 335)."""

    def test_no_conversation_opens(
        self,
        session: DbSession,
        conversations: ConversationService,
        opened: Project,
        service_user: User,
    ) -> None:
        hold(session)

        with pytest.raises(
            InvalidOperationException,
            match="Cannot open a conversation with Pilot in Soup club because Pilot"
            " is updating",
        ):
            _open(conversations, opened, service_user)

        assert _rows(session, opened) == []
        assert _turns(session) == 0
        assert session.get(Environment, CALLER) is None

    def test_no_message_is_taken(
        self,
        session: DbSession,
        conversations: ConversationService,
        services: tuple[SessionStartService, RelayService],
        fake: _Sent,
        opened: Project,
        service_user: User,
    ) -> None:
        run = _idle(services, conversations, session, fake, opened, service_user)
        update = hold(session)

        with pytest.raises(
            InvalidOperationException,
            match="Cannot send a message to Pilot in Soup club because Pilot is"
            " updating",
        ):
            conversations.send(run.id, service_user, "Two")

        assert fake.sent == []
        assert _turns(session) == 1
        lift(session, update)
        assert conversations.send(run.id, service_user, "Two").seq == 2

    def test_one_stopped_before_its_brief_went_out_starts_no_more_until_the_lift(
        self,
        session: DbSession,
        conversations: ConversationService,
        services: tuple[SessionStartService, RelayService],
        opened: Project,
        service_user: User,
    ) -> None:
        first = _open(conversations, opened, service_user, "One")
        clear_after_commit_callbacks()
        update = hold(session)
        services[0].stop_for_update(session, first.session_id)
        clear_after_commit_callbacks()
        assert _read(session, first.session_id).state_code == SessionState.STOPPED

        with pytest.raises(InvalidOperationException, match="Pilot is updating"):
            conversations.send(first.session_id, service_user, "Two")

        assert _turns(session) == 1
        assert _row(session, first.session_id).closed_at is None
        lift(session, update)
        again = conversations.send(first.session_id, service_user, "Two")
        assert (again.session_id, again.seq) == (first.session_id, 2)
        assert again.message.startswith(KIND)

    def test_a_start_the_update_caught_is_held_and_goes_on_at_the_lift(
        self,
        session: DbSession,
        conversations: ConversationService,
        services: tuple[SessionStartService, RelayService],
        opened: Project,
        service_user: User,
    ) -> None:
        """An opening whose read of the update came before its commit meets
        it at the gate."""
        first = _open(conversations, opened, service_user, "One")
        clear_after_commit_callbacks()
        run = _read(session, first.session_id)
        update = hold(session)

        services[0].start_brain(session, run, "open a conversation")

        assert run.state_code == SessionState.HELD
        assert services[0].held(session, run) == Held(HeldReason.STORE_UPDATE)
        clear_after_commit_callbacks()
        lift(session, update)
        services[0].release(LoopHandle("start:held"))
        assert _read(session, run.id).state_code == SessionState.STARTING


class TestTwoMessages:
    def test_of_two_messages_at_once_one_is_its_turn_and_the_other_is_refused(
        self, committed_app: Flask, supervise: Supervise
    ) -> None:
        """DB 336: the second waits on the conversation's Session, which the
        first holds to its commit, then finds its Turn in flight."""
        container = committed_app.container
        fake = _Sent(keepalive_seconds=0.2)
        try:
            fake.add_environment(
                STORE_ENVIRONMENT_ID, name="PilotProjects", status="running"
            )
            caller_id, conversation_id, _, _ = _committed_idle(container, fake)
            services = _starts(container, supervise)
            written, proceed = threading.Event(), threading.Event()

            def send(words: str) -> int:
                with scoped_session(container) as db:
                    turn = _conversations(container, *services).send(
                        conversation_id, db.get_one(User, caller_id), words
                    )
                    if words == "Two":
                        written.set()
                        assert proceed.wait(WAIT_SECONDS)
                    return turn.seq

            first = in_thread(lambda: send("Two"))
            assert written.wait(WAIT_SECONDS)
            second = in_thread(lambda: send("Three"))
            wait_until(lambda: lock_waits(container) == 1, "the second send waiting")
            proceed.set()

            assert first.result() == 2
            with pytest.raises(
                InvalidOperationException,
                match="a turn of its conversation is in flight",
            ):
                second.result()
            assert fake.sent == ["Two"]
            with scoped_session(container) as db:
                assert db.scalars(select(Turn.words).order_by(Turn.seq)).all() == [
                    "One",
                    "Two",
                ]
        finally:
            fake.close()
