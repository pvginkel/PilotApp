"""A person's message to a project's brain: the project's chat started in the
store, briefed, or a turn of the chat open; a draft's definition chat; a
finished project's chat reading only, the chat the project's state closed,
the handbook's notice, and the line naming a later message's author (design 3
§5.1, §5.3; F38.3, F46.1, F130, F130.2, F5.5, F128.1, F128.5; D052; DB
decisions 60, 61, 62, assertions 159, 229, 243, 244, 245, 251; V02, V05, V06,
V12, V13, V16, V25, V27, V28)."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.engine.bus import EngineEvent, ProjectChanged, TreeHashMoved, _Delivery
from app.exceptions import InvalidOperationException, RecordNotFoundException
from app.models import Block, Item, Project, ProjectTransition, Turn, User
from app.models.reference import (
    ChatKind,
    CloseCause,
    SessionState,
    TransitionKind,
    TurnCause,
)
from app.services.brief_service import Call
from app.services.chat_service import ChatService
from app.services.container import ServiceContainer
from app.services.controller_outage import ControllerOutage
from app.services.controller_session_shapes import HeadlessCreateRequest
from app.services.relay_service import RelayService
from app.services.session_start_service import SessionStartService
from app.services.supervisor import LoopHandle
from app.utils import after_commit as after_commit_module
from app.utils.after_commit import clear_after_commit_callbacks
from tests.services.chat_service.support import (
    CONVERSATION,
    DECISION,
    FOLDER,
    SOUP,
    STORE_REPO,
    WORDS,
    _badge,
    _before_the_chat,
    _callbacks,
    _chat_rows,
    _closed,
    _idle_chat,
    _quoting,
    _read,
    _send,
    _sends,
    _Sent,
    _up,
)
from tests.support.chats import close_chat, open_chat
from tests.support.fake_sidecar import STORE_ENVIRONMENT_ID

pytestmark = pytest.mark.usefixtures("store")


def _emitted() -> list[EngineEvent]:
    """The engine's events the transaction holds for its commit."""
    return [
        callback.event
        for callback in after_commit_module._callbacks.get()
        if isinstance(callback, _Delivery)
    ]


class TestSendStartsTheChat:
    def test_its_opening_is_told_to_the_browsers_and_to_chat_md(
        self,
        container: ServiceContainer,
        chats: ChatService,
        opened: Project,
        person: User,
    ) -> None:
        _send(chats, opened, person)

        chat = container.view_service().chat(opened)
        assert ProjectChanged(opened.id) in _emitted()
        assert [
            event.hash
            for event in _emitted()
            if isinstance(event, TreeHashMoved) and event.path == "soup-club/chat.md"
        ][-1] == chat.hash
        assert "\n\n**ada** · " in chat.text
        assert chat.text.endswith(f"\n\n{WORDS}\n\nOpen\n")

    def test_with_no_chat_open_it_starts_the_projects_chat_briefed(
        self,
        session: DbSession,
        container: ServiceContainer,
        chats: ChatService,
        fake: _Sent,
        opened: Project,
        person: User,
    ) -> None:
        turn = _send(chats, opened, person)

        (chat,) = _chat_rows(session, opened)
        assert (chat.id, chat.kind_code, chat.closed_at) == (
            turn.session_id,
            ChatKind.PROJECT,
            None,
        )
        run = _read(session, chat.id)
        assert (run.kind_code, run.cwd, run.model, run.reasoning_effort) == (
            "chat",
            STORE_REPO,
            "opus",
            "xhigh",
        )
        assert (run.state_code, run.environment_id, run.controller_session) == (
            SessionState.STARTING,
            None,
            None,
        )
        assert (turn.seq, turn.author_user_id, turn.words) == (1, person.id, WORDS)
        assert turn.cause_code is TurnCause.PERSON
        assert turn.message == container.brief_service().project_chat(
            opened, person, WORDS, turn.started_at
        )
        assert turn.message.startswith("/chat\n\n")
        assert turn.message.endswith(f"\n{WORDS}")
        assert (run.turns, run.turn_started_at, run.turn_ended_at) == (
            1,
            turn.started_at,
            None,
        )
        assert _sends(session, run.id) == [(1, WORDS)]
        assert "_LoopStart" in _callbacks()
        assert fake.calls == []

    def test_a_quote_in_its_opening_message_rides_in_its_brief(
        self,
        container: ServiceContainer,
        chats: ChatService,
        fake: _Sent,
        opened: Project,
        person: User,
        item: Item,
    ) -> None:
        words = f'<quoted_item id="{item.id}">Badge</quoted_item id="{item.id}"> Blue.'

        turn = _send(chats, opened, person, words)

        assert turn.message == container.brief_service().project_chat(
            opened, person, words, turn.started_at, quote_item_id=item.id
        )
        assert turn.message.endswith(
            f"{_badge(item)}\n\nThe message, from ada (not a member):\n{words}"
        )

    def test_a_link_in_its_opening_message_rides_in_its_brief_as_its_quote(
        self,
        container: ServiceContainer,
        chats: ChatService,
        fake: _Sent,
        opened: Project,
        person: User,
        item: Item,
    ) -> None:
        """A pasted link brings the item as Discuss does (DB 698)."""
        words = f"Is {SOUP}/items/1 still open?"

        turn = _send(chats, opened, person, words)

        assert (turn.quote_item_id, turn.quote_block_id) == (item.id, None)
        assert turn.message.endswith(
            f"{_badge(item)}\n\nThe message, from ada (not a member):\n{words}"
        )

    def test_a_block_quote_in_its_opening_message_rides_in_its_brief(
        self,
        session: DbSession,
        container: ServiceContainer,
        chats: ChatService,
        fake: _Sent,
        opened: Project,
        person: User,
        project_session: models.Session,
    ) -> None:
        """A block's quote rides in as the item that holds it, the block named
        (V02)."""
        decision, block = _stock(session, container, opened, project_session)
        words = f"{_quoting('block', f'{decision.id}/D1')} Leek."

        turn = _send(chats, opened, person, words)

        assert turn.message == container.brief_service().project_chat(
            opened, person, words, turn.started_at, quote_block_id=block.id
        )
        assert turn.message.endswith(
            "\n".join(_stock_quote(session, decision))
            + f"\n\nThe message, from ada (not a member):\n{words}"
        )

    def test_a_calls_brief_starts_its_drafts_definition_chat_as_the_service_users_turn(
        self,
        session: DbSession,
        container: ServiceContainer,
        chats: ChatService,
        service_user: User,
        person: User,
    ) -> None:
        """F150.9; DB 339: the call's brief is the definition chat's first
        Turn, the service user its author, under the brief by a call."""
        draft = container.project_service().create_by_call(service_user, None, "ada")
        call = Call(environment="Automation", for_handle="ada")

        turn = chats.send(draft.id, service_user, WORDS, call)

        (chat,) = _chat_rows(session, draft)
        assert (chat.id, chat.kind_code) == (turn.session_id, ChatKind.DEFINITION)
        assert (turn.seq, turn.author_user_id, turn.words) == (
            1,
            service_user.id,
            WORDS,
        )
        assert turn.message == container.brief_service().definition_chat(
            draft, service_user, WORDS, turn.started_at, call
        )
        assert "\nThe draft: project.md, empty. Started by a call from Automation," in (
            turn.message
        )
        assert _read(session, chat.id).state_code is SessionState.STARTING

    def test_its_start_reaches_the_brain_in_the_store_with_the_brief(
        self,
        session: DbSession,
        chats: ChatService,
        services: tuple[SessionStartService, RelayService],
        fake: _Sent,
        opened: Project,
        person: User,
    ) -> None:
        turn = _send(chats, opened, person)
        clear_after_commit_callbacks()

        run = _up(services, session, turn.session_id)

        assert (run.state_code, run.environment_id) == (
            SessionState.RUNNING,
            STORE_ENVIRONMENT_ID,
        )
        assert fake.sent == [turn.message]
        (created,) = fake.sessions(STORE_ENVIRONMENT_ID)
        body = created.create_body
        assert (
            body["cwd"],
            body["sandboxReadOnlyCwd"],
            body["sandboxWritableDirs"],
        ) == (
            STORE_REPO,
            True,
            [FOLDER],
        )
        assert body["env"][:2] == [f"PILOT_PROJECT={FOLDER}", f"PILOT_SESSION={run.id}"]
        assert _sends(session, run.id) == [(1, WORDS)]

    def test_while_the_controller_is_unreachable_its_start_is_held(
        self,
        session: DbSession,
        chats: ChatService,
        opened: Project,
        person: User,
        controller_outage: ControllerOutage,
    ) -> None:
        controller_outage.call_unanswered()

        turn = _send(chats, opened, person)

        assert _read(session, turn.session_id).state_code == SessionState.HELD
        assert "_HeldWritten" in _callbacks()

    def test_in_a_paused_project_its_start_is_not_held(
        self, session: DbSession, chats: ChatService, opened: Project, person: User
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

        turn = _send(chats, opened, person)

        assert _read(session, turn.session_id).state_code == SessionState.STARTING

    def test_a_chat_whose_start_failed_starts_afresh_in_the_same_chat(
        self,
        session: DbSession,
        container: ServiceContainer,
        chats: ChatService,
        fake: _Sent,
        opened: Project,
        person: User,
    ) -> None:
        first = _send(chats, opened, person, "One")
        clear_after_commit_callbacks()
        container.environment_service().ensure_environment(
            session, STORE_ENVIRONMENT_ID
        )
        run = _read(session, first.session_id)
        run.environment_id = STORE_ENVIRONMENT_ID
        run.controller_session, run.token_hash = "claude-1", "a" * 64
        run.state_code, run.error = SessionState.FAILED, "the create was refused"
        first.ended_at = datetime.now(UTC)
        session.flush()

        second = _send(chats, opened, person, "Two")

        assert second.session_id == first.session_id
        (chat,) = _chat_rows(session, opened)
        assert chat.closed_at is None
        run = _read(session, first.session_id)
        assert (run.state_code, run.error, run.controller_session) == (
            SessionState.STARTING,
            None,
            None,
        )
        assert (second.seq, second.words) == (2, "Two")
        assert second.message == container.brief_service().project_chat(
            opened, person, "Two", second.started_at
        )
        assert run.turns == 2
        assert _sends(session, run.id) == [(1, "One"), (2, "Two")]
        assert "_LoopStart" in _callbacks()

    @pytest.mark.parametrize("cut", ["held", "in the store", "created"])
    def test_a_chat_whose_start_was_stopped_starts_afresh_in_the_same_chat(
        self,
        session: DbSession,
        container: ServiceContainer,
        chats: ChatService,
        services: tuple[SessionStartService, RelayService],
        fake: _Sent,
        opened: Project,
        person: User,
        cut: str,
    ) -> None:
        """The chat's Stop of its start before the brief went out, wherever
        it was, leaves the chat open: the next message reaches the brain,
        briefed."""
        first = _send(chats, opened, person, "One")
        clear_after_commit_callbacks()
        run = _read(session, first.session_id)
        if cut != "held":
            container.environment_service().ensure_environment(
                session, STORE_ENVIRONMENT_ID
            )
            run.environment_id = STORE_ENVIRONMENT_ID
        if cut == "created":
            run.controller_session, run.token_hash = "claude-0", "a" * 64
        session.flush()
        chats.stop(opened.id, person)
        clear_after_commit_callbacks()
        assert _read(session, first.session_id).state_code == SessionState.STOPPED

        second = _send(chats, opened, person, "Two")

        assert (second.session_id, second.seq, second.error) == (
            first.session_id,
            2,
            None,
        )
        assert second.message == container.brief_service().project_chat(
            opened, person, "Two", second.started_at
        )
        assert len(_chat_rows(session, opened)) == 1
        clear_after_commit_callbacks()
        run = _up(services, session, first.session_id)
        assert (run.state_code, run.environment_id) == (
            SessionState.RUNNING,
            STORE_ENVIRONMENT_ID,
        )
        assert run.controller_session != "claude-0"
        assert fake.sent == [second.message]
        assert _sends(session, run.id) == [(1, "One"), (2, "Two")]

    def test_a_stopped_chat_with_its_conversation_is_sent_its_words_alone(
        self,
        session: DbSession,
        chats: ChatService,
        services: tuple[SessionStartService, RelayService],
        fake: _Sent,
        opened: Project,
        person: User,
    ) -> None:
        run = _idle_chat(services, chats, session, fake, opened, person)
        run.state_code = SessionState.STOPPED
        session.flush()

        turn = _send(chats, opened, person, "Two")

        assert (turn.session_id, turn.seq, turn.message) == (run.id, 2, "Two")
        assert fake.sent == ["Two"]

    def test_a_stopped_turn_still_ending_with_no_conversation_is_refused(
        self,
        session: DbSession,
        chats: ChatService,
        opened: Project,
        person: User,
    ) -> None:
        first = _send(chats, opened, person, "One")
        _read(session, first.session_id).state_code = SessionState.STOPPED
        session.flush()

        with pytest.raises(
            InvalidOperationException, match="a turn of its chat is in flight"
        ):
            _send(chats, opened, person, "Two")

        assert len(session.scalars(select(Turn)).all()) == 1

    @pytest.mark.parametrize("state", [SessionState.HELD, SessionState.STARTING])
    def test_a_message_while_its_start_is_under_way_is_refused(
        self,
        session: DbSession,
        chats: ChatService,
        opened: Project,
        person: User,
        state: SessionState,
    ) -> None:
        first = _send(chats, opened, person)
        _read(session, first.session_id).state_code = state
        session.flush()

        with pytest.raises(
            InvalidOperationException,
            match="Cannot send a message to Pilot in Soup club because its chat is starting",
        ):
            _send(chats, opened, person, "Again")

        assert len(session.scalars(select(Turn)).all()) == 1


class TestSendToTheOpenChat:
    def test_a_message_to_its_idle_chat_is_a_turn_of_it_its_words_alone(
        self,
        session: DbSession,
        chats: ChatService,
        services: tuple[SessionStartService, RelayService],
        fake: _Sent,
        opened: Project,
        person: User,
    ) -> None:
        run = _idle_chat(services, chats, session, fake, opened, person)

        turn = _send(chats, opened, person, "Two")

        assert (turn.session_id, turn.seq, turn.message, turn.words) == (
            run.id,
            2,
            "Two",
            "Two",
        )
        assert turn.cause_code is TurnCause.PERSON
        assert turn.error is None
        assert fake.sent == ["Two"]
        assert _read(session, run.id).state_code == SessionState.RUNNING
        assert _sends(session, run.id) == [(1, "One"), (2, "Two")]
        assert len(_chat_rows(session, opened)) == 1

    def test_a_message_after_a_jobs_session_took_its_name_reaches_its_conversation(
        self,
        session: DbSession,
        container: ServiceContainer,
        chats: ChatService,
        services: tuple[SessionStartService, RelayService],
        fake: _Sent,
        opened: Project,
        person: User,
    ) -> None:
        """P-180: the store restarted under the idle chat, and a job's
        session took its controller session's name, the store's latest. The
        message reaches the chat's conversation, carried on in a session of
        its own, and nothing of it the job's (F59.2)."""
        run = _idle_chat(services, chats, session, fake, opened, person)
        name = run.controller_session
        fake.restart(STORE_ENVIRONMENT_ID)
        fake.set_status(STORE_ENVIRONMENT_ID, "running")
        job = container.controller_sessions().create_headless_session(
            STORE_ENVIRONMENT_ID, HeadlessCreateRequest(resume="conversation-of-a-job")
        )
        assert job.name == name
        fake.answering = True

        turn = _send(chats, opened, person, "Two")
        services[1].relay(run.id, LoopHandle(f"relay:{run.id}"))

        assert fake.reached == [(CONVERSATION, "Two")]
        run = _read(session, run.id)
        assert run.controller_session != name
        assert (run.state_code, run.conversation_id) == (
            SessionState.IDLE,
            CONVERSATION,
        )
        assert session.get_one(Turn, turn.id).ended_at is not None
        held = fake.session(STORE_ENVIRONMENT_ID, name)
        assert (held.session_id, held.status, held.turn) == (
            "conversation-of-a-job",
            "idle",
            0,
        )

    def test_a_message_while_a_turn_of_it_runs_is_refused(
        self,
        session: DbSession,
        chats: ChatService,
        services: tuple[SessionStartService, RelayService],
        fake: _Sent,
        opened: Project,
        person: User,
    ) -> None:
        first = _send(chats, opened, person, "One")
        clear_after_commit_callbacks()
        _up(services, session, first.session_id)

        with pytest.raises(InvalidOperationException, match="a turn is in flight"):
            _send(chats, opened, person, "Two")

        assert _sends(session, first.session_id) == [(1, "One")]
        assert len(session.scalars(select(Turn)).all()) == 1

    def test_a_quote_travels_into_its_turn(
        self,
        session: DbSession,
        chats: ChatService,
        services: tuple[SessionStartService, RelayService],
        fake: _Sent,
        opened: Project,
        person: User,
        item: Item,
    ) -> None:
        """The item it quotes rides before its words, as it stands now."""
        _before_the_chat(session, item)
        _idle_chat(services, chats, session, fake, opened, person)
        words = f'<quoted_item id="{item.id}">Badge</quoted_item id="{item.id}"> Blue.'

        turn = _send(chats, opened, person, words)

        assert (turn.quote_item_id, turn.quote_block_id, turn.words) == (
            item.id,
            None,
            words,
        )
        assert turn.message == f"{_badge(item)}\n\n{words}"
        assert fake.sent == [turn.message]

    def test_a_block_quote_travels_into_its_turn(
        self,
        session: DbSession,
        container: ServiceContainer,
        chats: ChatService,
        services: tuple[SessionStartService, RelayService],
        fake: _Sent,
        opened: Project,
        person: User,
        project_session: models.Session,
    ) -> None:
        """The item whose block it quotes rides before its words, the block
        named, as it stands now (V02)."""
        decision, block = _stock(session, container, opened, project_session)
        _before_the_chat(session, decision)
        _idle_chat(services, chats, session, fake, opened, person)
        words = f"{_quoting('block', f'{decision.id}/D1')} Leek."

        turn = _send(chats, opened, person, words)

        assert (turn.quote_item_id, turn.quote_block_id, turn.words) == (
            None,
            block.id,
            words,
        )
        assert turn.message == "\n".join([*_stock_quote(session, decision), "", words])
        assert fake.sent == [turn.message]

    def test_a_blocks_link_travels_into_its_turn_as_its_quote(
        self,
        session: DbSession,
        container: ServiceContainer,
        chats: ChatService,
        services: tuple[SessionStartService, RelayService],
        fake: _Sent,
        opened: Project,
        person: User,
        project_session: models.Session,
    ) -> None:
        decision, block = _stock(session, container, opened, project_session)
        _before_the_chat(session, decision)
        _idle_chat(services, chats, session, fake, opened, person)
        words = f"{SOUP}/items/{decision.seq}-which-stock/blocks/D1-which-stock Leek."

        turn = _send(chats, opened, person, words)

        assert (turn.quote_item_id, turn.quote_block_id, turn.words) == (
            None,
            block.id,
            words,
        )
        assert turn.message == "\n".join([*_stock_quote(session, decision), "", words])
        assert fake.sent == [turn.message]


def _stopped_turn_ends(
    services: tuple[SessionStartService, RelayService],
    db: DbSession,
    fake: _Sent,
    run_id: uuid.UUID,
) -> models.Session:
    """The stopped chat's turn in flight ended by the controller's interrupt,
    relayed to its `result` as its loop relays it."""
    run = _read(db, run_id)
    assert run.controller_session is not None
    fake.finish(STORE_ENVIRONMENT_ID, run.controller_session, "interrupted")
    services[1].relay(run.id, LoopHandle(f"relay:{run.id}"))
    clear_after_commit_callbacks()
    return _read(db, run_id)


class TestStop:
    """The chat's Stop (F44): Pilot's answer stopped where it is, as a work
    item's Stop stops one, by any person, whoever sent the message."""

    def test_a_running_turn_is_stopped_by_another_person_interrupted_once_it_commits(
        self,
        session: DbSession,
        chats: ChatService,
        services: tuple[SessionStartService, RelayService],
        fake: _Sent,
        opened: Project,
        person: User,
        bea: User,
    ) -> None:
        run = _idle_chat(services, chats, session, fake, opened, person)
        _send(chats, opened, person, "Two")
        clear_after_commit_callbacks()
        before = datetime.now(UTC)

        stopped = chats.stop(opened.id, bea)

        assert (stopped.chat.id, stopped.state) == (run.id, SessionState.STOPPED)
        assert stopped.chat.closed_at is None
        run = _read(session, run.id)
        assert (run.state_code, run.stopped_by_user_id, run.current_line) == (
            SessionState.STOPPED,
            bea.id,
            None,
        )
        assert run.stopped_at is not None and run.stopped_at >= before
        # The turn stays in flight for its relay; the interrupt follows the commit.
        assert run.turn_ended_at is None
        assert "_InterruptStart" in _callbacks()
        assert ProjectChanged(opened.id) in _emitted()

    def test_after_its_interrupted_turn_the_next_message_continues_the_conversation(
        self,
        session: DbSession,
        chats: ChatService,
        services: tuple[SessionStartService, RelayService],
        fake: _Sent,
        opened: Project,
        person: User,
    ) -> None:
        run = _idle_chat(services, chats, session, fake, opened, person)
        _send(chats, opened, person, "Two")
        chats.stop(opened.id, person)
        clear_after_commit_callbacks()
        run = _stopped_turn_ends(services, session, fake, run.id)
        assert (run.state_code, run.turn_ended_at is not None) == (
            SessionState.STOPPED,
            True,
        )
        fake.sent.clear()

        turn = _send(chats, opened, person, "Three")

        assert (turn.session_id, turn.seq, turn.message) == (run.id, 3, "Three")
        assert fake.sent == ["Three"]
        assert _read(session, run.id).state_code == SessionState.RUNNING

    @pytest.mark.parametrize("state", [SessionState.HELD, SessionState.STARTING])
    def test_a_start_held_or_under_way_ends_its_turn_unsent(
        self,
        session: DbSession,
        chats: ChatService,
        opened: Project,
        person: User,
        state: SessionState,
    ) -> None:
        first = _send(chats, opened, person, "One")
        _read(session, first.session_id).state_code = state
        session.flush()
        clear_after_commit_callbacks()

        chats.stop(opened.id, person)

        run = _read(session, first.session_id)
        assert run.state_code == SessionState.STOPPED
        turn = session.get_one(Turn, first.id, populate_existing=True)
        assert turn.ended_at == run.stopped_at == run.turn_ended_at
        assert "_InterruptStart" not in _callbacks()

    @pytest.mark.parametrize("cut", ["running", "starting"])
    def test_a_stopped_chat_closes_on_its_timeout(
        self,
        session: DbSession,
        chats: ChatService,
        services: tuple[SessionStartService, RelayService],
        fake: _Sent,
        opened: Project,
        person: User,
        cut: str,
    ) -> None:
        if cut == "running":
            run = _idle_chat(services, chats, session, fake, opened, person)
            _send(chats, opened, person, "Two")
            chats.stop(opened.id, person)
            clear_after_commit_callbacks()
            run = _stopped_turn_ends(services, session, fake, run.id)
        else:
            run = _read(session, _send(chats, opened, person, "One").session_id)
            chats.stop(opened.id, person)
            clear_after_commit_callbacks()
        assert run.turn_ended_at is not None
        run.turn_ended_at -= timedelta(seconds=3301)
        session.flush()

        services[1]._closes.run_close_timer(session)

        assert _closed(session, run.id) is CloseCause.TIMEOUT

    def test_with_no_chat_open_nothing_is_stopped(
        self,
        session: DbSession,
        chats: ChatService,
        opened: Project,
        person: User,
    ) -> None:
        close_chat(
            session, open_chat(session, opened), datetime.now(UTC), CloseCause.TIMEOUT
        )

        with pytest.raises(
            InvalidOperationException,
            match="Cannot stop Pilot in Soup club because no chat is open",
        ):
            chats.stop(opened.id, person)

    @pytest.mark.parametrize(
        ("state", "refusal"),
        [
            (SessionState.IDLE, "it is not answering"),
            (SessionState.STOPPED, "it was stopped already"),
            (SessionState.FAILED, "its session failed to start"),
        ],
    )
    def test_a_chat_pilot_is_not_answering_in_is_refused(
        self,
        session: DbSession,
        chats: ChatService,
        opened: Project,
        person: User,
        state: SessionState,
        refusal: str,
    ) -> None:
        run = open_chat(session, opened)
        run.state_code = state
        session.flush()

        with pytest.raises(InvalidOperationException) as raised:
            chats.stop(opened.id, person)

        assert (
            raised.value.message == f"Cannot stop Pilot in Soup club because {refusal}"
        )
        assert _read(session, run.id).stopped_at is None

    def test_no_project_has_the_id(self, chats: ChatService, person: User) -> None:
        unknown = uuid.uuid4()

        with pytest.raises(RecordNotFoundException, match=str(unknown)):
            chats.stop(unknown, person)


def _stock(
    db: DbSession, container: ServiceContainer, project: Project, run: models.Session
) -> tuple[Item, Block]:
    """`DECISION` borne as an item of `project`, and its block D1."""
    decision = container.document_service().bear_item(
        project, "decision", "Which stock?", run, DECISION
    )
    block = db.scalars(
        select(Block).where(Block.document_id == decision.id, Block.local_id == "D1")
    ).one()
    return decision, block


def _stock_quote(db: DbSession, decision: Item) -> list[str]:
    """The quote of `_stock`'s block D1, as it stands: open, unanswered."""
    path = db.get_one(models.Document, decision.id).path
    return [
        "The item whose block D1 the message quotes, as it stands now:",
        f"{decision.seq} · decision · Which stock? · open · {path} · {decision.id}",
        "D1 · decision · no answer",
    ]
