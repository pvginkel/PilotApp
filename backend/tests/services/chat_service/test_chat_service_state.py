"""A message by its project's state: one its standing refuses, or a Store Update holds (design 5 D5; F144.2; DB 282); a finished project's chat reading only, and the chat the project's state closed (F5.5, F130); and a draft's definition chat (design 3 §5.1, §5.3; F46.1, F50, F130.2; DB decision 60), a call's draft's started again (F150.9; DB decision 77)."""

import json
import uuid
from datetime import UTC, datetime
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app.engine.views import utc_time
from app.exceptions import InvalidOperationException, RecordNotFoundException
from app.models import Item, Project, Turn, User
from app.models.reference import (
    ChatKind,
    CloseCause,
    ProjectState,
    RecordKind,
    SessionState,
    StoreUpdateAct,
    TransitionKind,
    TurnCause,
)
from app.schemas.timeline_work import HeldReason
from app.services.auth_service import AuthContext
from app.services.brief_service import Call
from app.services.chat_close_service import CLOSED
from app.services.chat_service import ChatService
from app.services.container import ServiceContainer
from app.services.relay_send import Words
from app.services.relay_service import RelayService
from app.services.session_start_service import SessionStartService
from app.services.start_gate import Held
from app.services.supervisor import LoopHandle
from app.utils.after_commit import clear_after_commit_callbacks
from tests.services.chat_service.support import (
    CONVERSATION,
    FOLDER,
    MCP_URL,
    STORE_REPO,
    WORDS,
    _callbacks,
    _chat_rows,
    _chats,
    _closed,
    _idle_chat,
    _last,
    _read,
    _records,
    _send,
    _sends,
    _Sent,
    _starts,
    _up,
)
from tests.support.fake_sidecar import STORE_ENVIRONMENT_ID
from tests.support.store_updates import hold, lift
from tests.support.supervisor import Supervise

pytestmark = pytest.mark.usefixtures("store")


class TestRefusals:
    @pytest.mark.parametrize(
        "standing",
        [
            {"archived": True},
            {"state_code": ProjectState.FINISHED, "archived": True},
            {"state_code": ProjectState.DRAFT, "slug": None, "archived": True},
        ],
    )
    def test_an_archived_project_takes_no_message(
        self,
        session: DbSession,
        chats: ChatService,
        fake: _Sent,
        opened: Project,
        person: User,
        standing: dict[str, Any],
    ) -> None:
        for column, value in standing.items():
            setattr(opened, column, value)
        session.flush()

        with pytest.raises(
            InvalidOperationException,
            match="Cannot send a message to Pilot in Soup club because its project"
            " is archived",
        ):
            _send(chats, opened, person)

        assert _chat_rows(session, opened) == []
        assert fake.calls == []

    def test_an_archived_projects_open_chat_takes_no_message(
        self,
        session: DbSession,
        chats: ChatService,
        services: tuple[SessionStartService, RelayService],
        fake: _Sent,
        opened: Project,
        person: User,
    ) -> None:
        run = _idle_chat(services, chats, session, fake, opened, person)
        opened.archived = True
        session.flush()

        with pytest.raises(InvalidOperationException, match="its project is archived"):
            _send(chats, opened, person, "Two")

        assert fake.sent == []
        assert _sends(session, run.id) == [(1, "One")]

    def test_no_project_has_the_id(self, chats: ChatService, person: User) -> None:
        with pytest.raises(RecordNotFoundException):
            chats.send(uuid.uuid4(), person, WORDS)

    def test_without_a_controller_configured_no_chat_starts(
        self,
        container: ServiceContainer,
        supervise: Supervise,
        fake: _Sent,
        opened: Project,
        person: User,
    ) -> None:
        chats = _chats(
            container, *_starts(container, supervise, controller_configured=False)
        )

        with pytest.raises(
            InvalidOperationException, match="no controller is configured"
        ):
            _send(chats, opened, person)


class TestUnderTheStoresUpdate:
    """While a Store Update is unlifted a message to a chat is refused, no
    Turn written, and the gate is the net under the check (design 5 D5; Q1;
    F144.2; DB 282)."""

    def test_a_message_starting_the_chat_is_refused_and_nothing_written(
        self,
        session: DbSession,
        chats: ChatService,
        fake: _Sent,
        opened: Project,
        person: User,
    ) -> None:
        hold(session)

        with pytest.raises(InvalidOperationException) as refused:
            _send(chats, opened, person)

        assert str(refused.value) == (
            "Cannot send a message to Pilot in Soup club because Pilot is updating"
        )
        assert _chat_rows(session, opened) == []
        assert session.scalars(select(Turn)).all() == []
        assert fake.calls == []

    @pytest.mark.parametrize("act", list(StoreUpdateAct))
    def test_a_message_to_the_open_chat_is_refused_and_nothing_sent(
        self,
        session: DbSession,
        chats: ChatService,
        services: tuple[SessionStartService, RelayService],
        fake: _Sent,
        opened: Project,
        person: User,
        act: StoreUpdateAct,
    ) -> None:
        """Whatever the act: a restart holds as an update does (F172.3)."""
        run = _idle_chat(services, chats, session, fake, opened, person)
        hold(session, act)

        with pytest.raises(
            InvalidOperationException, match="because Pilot is updating"
        ):
            _send(chats, opened, person, "Two")

        assert fake.sent == []
        assert _sends(session, run.id) == [(1, "One")]
        assert session.scalars(
            select(Turn.seq).where(Turn.session_id == run.id)
        ).all() == [1]
        assert _read(session, run.id).state_code == SessionState.IDLE

    def test_a_message_to_a_draft_is_refused(
        self,
        session: DbSession,
        chats: ChatService,
        fake: _Sent,
        draft: Project,
        person: User,
    ) -> None:
        hold(session)

        with pytest.raises(
            InvalidOperationException, match="because Pilot is updating"
        ):
            _send(chats, draft, person)

        assert _chat_rows(session, draft) == []

    def test_the_lift_lets_the_next_message_through(
        self,
        session: DbSession,
        chats: ChatService,
        fake: _Sent,
        opened: Project,
        person: User,
    ) -> None:
        update = hold(session)
        with pytest.raises(InvalidOperationException):
            _send(chats, opened, person)
        lift(session, update)

        turn = _send(chats, opened, person)

        assert _read(session, turn.session_id).state_code == SessionState.STARTING

    def test_a_send_begun_before_the_update_was_made_lands_its_chat_held(
        self,
        session: DbSession,
        chats: ChatService,
        services: tuple[SessionStartService, RelayService],
        fake: _Sent,
        opened: Project,
        person: User,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        quote = chats._quote

        def made_meanwhile(project: Project, by: User, words: str) -> Words:
            hold(session)
            return quote(project, by, words)

        monkeypatch.setattr(chats, "_quote", made_meanwhile)

        turn = _send(chats, opened, person)

        run = _read(session, turn.session_id)
        assert run.state_code == SessionState.HELD
        assert services[0].held(session, run) == Held(HeldReason.STORE_UPDATE)
        assert fake.calls == []


def _transition(
    container: ServiceContainer, project: Project, person: User, kind: TransitionKind
) -> None:
    container.project_service().transition_as(person, project.id, kind)
    clear_after_commit_callbacks()


class TestFinishedProjectChat:
    def test_a_message_starts_it_reading_only_with_no_surface(
        self,
        session: DbSession,
        container: ServiceContainer,
        chats: ChatService,
        services: tuple[SessionStartService, RelayService],
        fake: _Sent,
        opened: Project,
        person: User,
    ) -> None:
        _transition(container, opened, person, TransitionKind.FINISHED)

        turn = _send(chats, opened, person, "What was settled?")

        assert turn.message == container.brief_service().project_chat(
            opened, person, "What was settled?", turn.started_at
        )
        assert turn.message.startswith(
            "/chat\n\nPilot's brief · a finished project's chat ·"
        )
        clear_after_commit_callbacks()
        run = _up(services, session, turn.session_id)
        assert run.state_code == SessionState.RUNNING
        assert fake.sent == [turn.message]
        (created,) = fake.sessions(STORE_ENVIRONMENT_ID)
        body = created.create_body
        assert (body["cwd"], body["sandboxReadOnlyCwd"]) == (STORE_REPO, True)
        assert "sandboxWritableDirs" not in body
        assert "mcpConfig" not in body
        assert body["env"] == [f"PILOT_PROJECT={FOLDER}", f"PILOT_SESSION={run.id}"]
        assert _sends(session, run.id) == [(1, "What was settled?")]

    def test_its_create_refused_422_fails_its_start_at_once(
        self,
        session: DbSession,
        container: ServiceContainer,
        chats: ChatService,
        services: tuple[SessionStartService, RelayService],
        fake: _Sent,
        opened: Project,
        person: User,
    ) -> None:
        """No folder to wait for: the store repo's root missing is no wait
        `pilot-sync` ends (V25)."""
        _transition(container, opened, person, TransitionKind.FINISHED)
        fake.remove_file(STORE_ENVIRONMENT_ID, f"{STORE_REPO}/CLAUDE.md")
        turn = _send(chats, opened, person)
        clear_after_commit_callbacks()

        run = _up(services, session, turn.session_id)

        assert run.state_code == SessionState.FAILED
        assert run.error is not None
        assert f'the cwd "{STORE_REPO}" does not exist' in run.error
        creates = f"POST /environments/{STORE_ENVIRONMENT_ID}/sessions/headless"
        assert fake.calls.count(creates) == 1


class TestTheProjectsStateClosesItsChat:
    def test_after_finish_the_next_message_starts_a_chat_reading_only(
        self,
        session: DbSession,
        container: ServiceContainer,
        chats: ChatService,
        services: tuple[SessionStartService, RelayService],
        fake: _Sent,
        opened: Project,
        person: User,
    ) -> None:
        run = _idle_chat(services, chats, session, fake, opened, person)
        _transition(container, opened, person, TransitionKind.FINISHED)

        turn = _send(chats, opened, person, "Two")

        assert turn.session_id != run.id
        assert _closed(session, run.id) is CloseCause.FINISHED
        assert _last(session, run.id) == (
            RecordKind.SERVER,
            {"type": CLOSED, "cause": "finished"},
        )
        assert fake.sent == []
        new = _up(services, session, turn.session_id)
        assert new.controller_session is not None
        body = fake.session(STORE_ENVIRONMENT_ID, new.controller_session).create_body
        assert "sandboxWritableDirs" not in body
        assert "mcpConfig" not in body

    def test_after_reopen_the_next_message_starts_a_writable_chat(
        self,
        session: DbSession,
        container: ServiceContainer,
        chats: ChatService,
        services: tuple[SessionStartService, RelayService],
        fake: _Sent,
        opened: Project,
        person: User,
    ) -> None:
        _transition(container, opened, person, TransitionKind.FINISHED)
        run = _idle_chat(services, chats, session, fake, opened, person)
        _transition(container, opened, person, TransitionKind.REOPENED)

        turn = _send(chats, opened, person, "Two")

        assert turn.session_id != run.id
        assert _closed(session, run.id) is CloseCause.REOPENED
        assert turn.message == container.brief_service().project_chat(
            opened, person, "Two", turn.started_at
        )
        new = _up(services, session, turn.session_id)
        assert new.controller_session is not None
        body = fake.session(STORE_ENVIRONMENT_ID, new.controller_session).create_body
        assert body["sandboxWritableDirs"] == [FOLDER]
        assert json.loads(body["mcpConfig"][0])["mcpServers"]["pilot"]["url"] == (
            f"{MCP_URL}/store"
        )

    def test_reopen_stops_a_turn_of_the_read_only_chat_its_close_after_its_end(
        self,
        session: DbSession,
        container: ServiceContainer,
        chats: ChatService,
        services: tuple[SessionStartService, RelayService],
        fake: _Sent,
        opened: Project,
        person: User,
    ) -> None:
        _transition(container, opened, person, TransitionKind.FINISHED)
        first = _send(chats, opened, person, "One")
        clear_after_commit_callbacks()
        run = _up(services, session, first.session_id)
        assert run.controller_session is not None

        _transition(container, opened, person, TransitionKind.REOPENED)

        assert _closed(session, run.id) is CloseCause.REOPENED
        assert _read(session, run.id).state_code == SessionState.STOPPED
        fake.finish(STORE_ENVIRONMENT_ID, run.controller_session, "interrupted")
        services[1].relay(run.id, LoopHandle(f"relay:{run.id}"))
        clear_after_commit_callbacks()
        records = _records(session, run.id)
        assert records[-2].record.kind_code == RecordKind.RESULT
        assert _last(session, run.id) == (
            RecordKind.SERVER,
            {"type": CLOSED, "cause": "reopened"},
        )

    def test_archive_closes_the_chat_and_after_bring_back_a_message_starts_one(
        self,
        session: DbSession,
        container: ServiceContainer,
        chats: ChatService,
        services: tuple[SessionStartService, RelayService],
        fake: _Sent,
        opened: Project,
        person: User,
    ) -> None:
        """Archive closes the chat open then, `archived`; the archived project
        takes no message; Bring back starts no chat, and the next message
        starts one, briefed (F128.1, F128.5; DB decision 60)."""
        run = _idle_chat(services, chats, session, fake, opened, person)
        _transition(container, opened, person, TransitionKind.ARCHIVED)

        assert _closed(session, run.id) is CloseCause.ARCHIVED
        assert _last(session, run.id) == (
            RecordKind.SERVER,
            {"type": CLOSED, "cause": "archived"},
        )
        with pytest.raises(InvalidOperationException, match="its project is archived"):
            _send(chats, opened, person, "Two")
        _transition(container, opened, person, TransitionKind.BROUGHT_BACK)
        assert [chat.id for chat in _chat_rows(session, opened)] == [run.id]

        turn = _send(chats, opened, person, "Two")

        assert turn.session_id != run.id
        assert turn.message == container.brief_service().project_chat(
            opened, person, "Two", turn.started_at
        )
        assert fake.sent == []


ADA = AuthContext(
    subject="subject-ada", email=None, name="Ada Example", roles={"editor"}
)


"""The `person` fixture, signed in."""


@pytest.fixture
def draft(container: ServiceContainer, person: User) -> Project:
    """A draft from the plus, `person`'s, its draft born empty."""
    made = container.project_service().create(ADA)
    clear_after_commit_callbacks()
    return made


def _draft_folder(draft: Project) -> str:
    return f"/work/Projects/draft-{draft.number}"


def _on_disk(fake: _Sent, draft: Project) -> None:
    """The draft's folder written into the store's tree, as `pilot-sync`
    writes it once the draft's manifest commits."""
    fake.put_file(STORE_ENVIRONMENT_ID, f"{_draft_folder(draft)}/project.md", b"")


class TestDefinitionChat:
    """A draft's chat, its definition chat, from the plus (design 3 §5.1,
    §5.3; F46.1, F50, F130.2; DB decision 60)."""

    def test_a_message_to_a_draft_starts_its_definition_chat_briefed(
        self,
        session: DbSession,
        container: ServiceContainer,
        chats: ChatService,
        fake: _Sent,
        draft: Project,
        person: User,
    ) -> None:
        turn = _send(chats, draft, person)

        (chat,) = _chat_rows(session, draft)
        assert (chat.id, chat.kind_code, chat.closed_at) == (
            turn.session_id,
            ChatKind.DEFINITION,
            None,
        )
        run = _read(session, chat.id)
        assert (run.kind_code, run.cwd, run.state_code) == (
            "chat",
            STORE_REPO,
            SessionState.STARTING,
        )
        assert (turn.seq, turn.author_user_id, turn.words) == (1, person.id, WORDS)
        assert turn.cause_code is TurnCause.PERSON
        assert turn.message == container.brief_service().definition_chat(
            draft, person, WORDS, turn.started_at
        )
        assert turn.message.startswith(
            "/create\n\nPilot's brief · the definition chat ·"
            f" {_draft_folder(draft)} · "
        )
        assert turn.message.endswith(f"\n\nThe message:\n{WORDS}")
        assert _sends(session, run.id) == [(1, WORDS)]
        assert "_LoopStart" in _callbacks()
        assert fake.calls == []

    def test_its_session_is_created_boxed_in_its_folder_once_that_is_on_disk(
        self,
        session: DbSession,
        chats: ChatService,
        services: tuple[SessionStartService, RelayService],
        fake: _Sent,
        draft: Project,
        person: User,
    ) -> None:
        """Its first create refused `422`, the folder not yet written, is made
        again once it is (F50, TD §4.2)."""
        services[0]._folder_wait, services[0]._folder_retry = 2.0, 0.05

        def refused_once() -> None:
            fake.during_create = lambda: _on_disk(fake, draft)

        fake.during_create = refused_once
        turn = _send(chats, draft, person)
        clear_after_commit_callbacks()

        run = _up(services, session, turn.session_id)

        assert (run.state_code, run.environment_id) == (
            SessionState.RUNNING,
            STORE_ENVIRONMENT_ID,
        )
        creates = f"POST /environments/{STORE_ENVIRONMENT_ID}/sessions/headless"
        assert fake.calls.count(creates) == 2
        (created,) = fake.sessions(STORE_ENVIRONMENT_ID)
        body = created.create_body
        assert (
            body["cwd"],
            body["sandboxReadOnlyCwd"],
            body["sandboxWritableDirs"],
            body["env"][:2],
        ) == (
            STORE_REPO,
            True,
            [_draft_folder(draft)],
            [f"PILOT_PROJECT={_draft_folder(draft)}", f"PILOT_SESSION={run.id}"],
        )
        assert fake.sent == [turn.message]

    def test_a_later_message_is_a_turn_of_it_its_words_alone(
        self,
        session: DbSession,
        chats: ChatService,
        services: tuple[SessionStartService, RelayService],
        fake: _Sent,
        draft: Project,
        person: User,
    ) -> None:
        _on_disk(fake, draft)
        run = _idle_chat(services, chats, session, fake, draft, person)

        turn = _send(chats, draft, person, "Two")

        assert (turn.session_id, turn.seq, turn.message, turn.words) == (
            run.id,
            2,
            "Two",
            "Two",
        )
        assert turn.cause_code is TurnCause.PERSON
        assert fake.sent == ["Two"]
        assert [chat.kind_code for chat in _chat_rows(session, draft)] == [
            ChatKind.DEFINITION
        ]

    def test_a_later_message_quoting_an_item_is_its_words_alone(
        self,
        session: DbSession,
        chats: ChatService,
        services: tuple[SessionStartService, RelayService],
        fake: _Sent,
        draft: Project,
        person: User,
    ) -> None:
        """A quoted item rides in a project's chat alone, and so does what
        changed in the record, the item added since the message before
        (F38.5)."""
        _on_disk(fake, draft)
        run = _idle_chat(services, chats, session, fake, draft, person)
        quoted = Item(
            project_id=draft.id,
            seq=1,
            kind_code="decision",
            title="Which name?",
            created_by_session_id=run.id,
        )
        session.add(quoted)
        session.flush()
        words = (
            f'<quoted_item id="{quoted.id}">Name</quoted_item id="{quoted.id}"> Soup.'
        )

        turn = _send(chats, draft, person, words)

        assert (turn.quote_item_id, turn.message) == (quoted.id, words)
        assert fake.sent[-1] == words

    def test_after_archive_and_bring_back_a_message_starts_a_fresh_one(
        self,
        session: DbSession,
        container: ServiceContainer,
        chats: ChatService,
        services: tuple[SessionStartService, RelayService],
        fake: _Sent,
        draft: Project,
        person: User,
    ) -> None:
        """Archive closes the definition chat, `archived`; the archived draft
        takes no message; once brought back, its next message starts a
        definition chat afresh, briefed (F130.2; DB decision 60)."""
        _on_disk(fake, draft)
        run = _idle_chat(services, chats, session, fake, draft, person)
        _transition(container, draft, person, TransitionKind.ARCHIVED)

        assert _closed(session, run.id) is CloseCause.ARCHIVED
        with pytest.raises(InvalidOperationException, match="its project is archived"):
            _send(chats, draft, person, "Two")
        _transition(container, draft, person, TransitionKind.BROUGHT_BACK)

        turn = _send(chats, draft, person, "Two")

        assert turn.session_id != run.id
        assert [
            (chat.id, chat.kind_code, chat.close_cause_code)
            for chat in sorted(
                _chat_rows(session, draft), key=lambda chat: chat.id != run.id
            )
        ] == [
            (run.id, ChatKind.DEFINITION, CloseCause.ARCHIVED),
            (turn.session_id, ChatKind.DEFINITION, None),
        ]
        assert turn.message == container.brief_service().definition_chat(
            draft, person, "Two", turn.started_at
        )


CALL = Call(environment="Automation", for_handle="ada")


@pytest.fixture
def called(
    container: ServiceContainer, chats: ChatService, service_user: User, person: User
) -> Turn:
    """The first Turn of a call's draft, for `person`: the call's brief, its
    definition chat's start under way."""
    made = container.project_service().create_by_call(service_user, None, "ada")
    turn = chats.send(made.id, service_user, "Sort the inbox.", CALL)
    clear_after_commit_callbacks()
    return turn


class TestACallsDraftStartedAgain:
    """A person's message to a call's draft whose definition chat's start
    never reached Pilot (design 3 §5.3; F150.9; DB decision 77; P-286)."""

    @pytest.mark.parametrize("cut", ["failed", "stopped"])
    def test_while_no_turn_reached_pilot_the_restart_is_briefed_with_the_call(
        self,
        session: DbSession,
        container: ServiceContainer,
        chats: ChatService,
        services: tuple[SessionStartService, RelayService],
        fake: _Sent,
        called: Turn,
        person: User,
        cut: str,
    ) -> None:
        """The start that failed and the one a member stopped before the
        brief went out: the next message's brief names the call, carries its
        brief as the call's message and the person's words after it, and
        reaches the brain."""
        run = _read(session, called.session_id)
        draft = session.get_one(Project, run.project_id)
        if cut == "failed":
            run.state_code, run.error = SessionState.FAILED, "the create was refused"
            called.ended_at = datetime.now(UTC)
            session.flush()
        else:
            chats.stop(draft.id, person)
            clear_after_commit_callbacks()
            assert _read(session, run.id).state_code == SessionState.STOPPED

        turn = _send(chats, draft, person, "Go on.")

        assert (turn.session_id, turn.seq, turn.author_user_id, turn.words) == (
            run.id,
            2,
            person.id,
            "Go on.",
        )
        assert turn.message == (
            "/create\n\n"
            "Pilot's brief · the definition chat ·"
            f" {_draft_folder(draft)} · {utc_time(turn.started_at)}\n"
            "The project's link:"
            f" http://localhost:3500/projects/draft-{draft.number}/\n\n"
            "The draft: project.md, empty. Started by a call from Automation,"
            " for ada.\n"
            "Attachments so far: none.\n\n"
            "The message:\n"
            "Sort the inbox.\n\n"
            "The message, from ada (member):\n"
            "Go on."
        )
        assert len(_chat_rows(session, draft)) == 1
        assert _sends(session, run.id) == [(1, "Sort the inbox."), (2, "Go on.")]
        clear_after_commit_callbacks()
        _on_disk(fake, draft)
        run = _up(services, session, run.id)
        assert run.state_code == SessionState.RUNNING
        assert fake.sent == [turn.message]

    def test_a_second_restart_carries_the_calls_brief_and_no_earlier_message(
        self,
        session: DbSession,
        chats: ChatService,
        called: Turn,
        person: User,
    ) -> None:
        """A person's message whose start failed too is theirs to send
        again, as from the plus."""
        run = _read(session, called.session_id)
        draft = session.get_one(Project, run.project_id)
        run.state_code = SessionState.FAILED
        session.flush()
        _send(chats, draft, person, "Go on.")
        clear_after_commit_callbacks()
        _read(session, run.id).state_code = SessionState.FAILED
        session.flush()

        turn = _send(chats, draft, person, "Once more.")

        assert turn.seq == 3
        assert turn.message.endswith(
            "The draft: project.md, empty. Started by a call from Automation,"
            " for ada.\n"
            "Attachments so far: none.\n\n"
            "The message:\n"
            "Sort the inbox.\n\n"
            "The message, from ada (member):\n"
            "Once more."
        )

    def test_once_a_turn_reached_pilot_a_restart_says_only_that_a_call_started_it(
        self,
        session: DbSession,
        chats: ChatService,
        called: Turn,
        person: User,
    ) -> None:
        """A chat that failed with its conversation is started afresh as
        before: the call's details were in the brief Pilot read."""
        run = _read(session, called.session_id)
        draft = session.get_one(Project, run.project_id)
        run.state_code, run.conversation_id = SessionState.FAILED, CONVERSATION
        session.flush()

        turn = _send(chats, draft, person, "Go on.")

        assert turn.seq == 2
        assert turn.message.endswith(
            "The draft: project.md, empty. Started by a call.\n"
            "Attachments so far: none.\n\n"
            "The message, from ada (member):\n"
            "Go on."
        )
