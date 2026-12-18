"""A Pilot chat: Pilot's brain in the store on no project, reading only (DB 670, 673, 674, 677; F181.2 to F181.5, F181.8); and a message to a chat in the store under a Store Update unlifted (F181.6, F183.10; DB 282)."""

import re
import uuid
from datetime import datetime

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.engine.views import utc_time
from app.exceptions import InvalidOperationException
from app.models import Environment, Turn, User
from app.models.reference import (
    ModelFamily,
    ReasoningEffort,
    SessionState,
    StandaloneChatKind,
)
from app.services.chat_close_service import ChatCloseService
from app.services.container import ServiceContainer
from app.services.fake_controller_records import Issue
from app.services.pilot_server import unheld_token_hash
from app.services.relay_service import RelayService
from app.services.session_start_held import START_FAILED
from app.services.session_start_service import SessionStartService
from app.services.standalone_chat_service import StandaloneChatService
from app.services.standalone_chat_title import StandaloneChatTitles
from app.utils.after_commit import clear_after_commit_callbacks
from tests.services.standalone_chat.support import (
    ASKED,
    ENV,
    ENV_NAME,
    POD_FAILED,
    STORE_ROOT,
    THREAD,
    _answered,
    _chat_id,
    _chat_of,
    _Chats,
    _chats,
    _closed_on_the_timer,
    _counts,
    _due,
    _first,
    _idle,
    _in_the_fleet,
    _last,
    _read,
    _title,
    _to_pilot,
    _told,
    _up,
)
from tests.support.environments import store_environment
from tests.support.store_updates import hold as store_hold

PILOT_CHAT_READS_ONLY = (
    "You read only — no `pilot-store`, nothing under `/work` you can write. Answer"
    " from the tree, the records and the fleet tools; what you would change, say so"
    " and name where it is done, the project's chat or the person."
)


"""The line that a Pilot chat reads only, as PilotProjects' chat skill reads
it (`tests/test_map.py` `PILOT_CHAT_READS_ONLY`)."""


STAGE_ADDRESS = "The stage's address: http://localhost:3500/projects/"


"""The line of a brief on no project with the stage's address, the suite's
stage's (F185.4)."""


def _brief(at: datetime, message: str) -> str:
    return "\n\n".join(
        [
            "/chat",
            f"Pilot's brief · a chat with Pilot · {utc_time(at)}\n{STAGE_ADDRESS}",
            PILOT_CHAT_READS_ONLY,
            message,
        ]
    )


def _brief_as_reported(brief: Turn) -> str:
    """The title KubeCoder reports for a Pilot chat's session sent `brief`:
    the brief as Claude Code records a slash command, `/chat`, a space and the
    rest, its lines joined, cut at 200 UTF-16 units and ended with "…". The
    stamp is the one the brief carries, the send's time: the Turn's own
    `started_at` moves on when the controller accepts it."""
    stamp = re.search(r"· (\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ)\n", brief.message)
    assert stamp is not None
    return (
        f"/chat Pilot's brief · a chat with Pilot · {stamp.group(1)} {STAGE_ADDRESS}"
        "  You read only — no `pilot-store`, nothing under `/work` you can write."
        " Answer from…"
    )


def _brief_turn(db: DbSession, run_id: uuid.UUID) -> Turn:
    """The run's first Turn, a Pilot chat's brief."""
    return db.scalars(
        select(Turn).where(Turn.session_id == run_id, Turn.seq == 1)
    ).one()


def _pilot_idle(
    services: tuple[SessionStartService, RelayService],
    chats: StandaloneChatService,
    db: DbSession,
    fake: _Chats,
    person: User,
) -> models.Session:
    """A Pilot chat made with `ASKED`, its first turn ended: its run idle in
    the store on its headless session, which holds `THREAD`."""
    first = _to_pilot(chats, person)
    clear_after_commit_callbacks()
    _up(services, db, first.session_id)
    run = _answered(services, db, fake, first.session_id)
    clear_after_commit_callbacks()
    assert (run.state_code, run.conversation_id) == (SessionState.IDLE, THREAD)
    fake.sent.clear()
    fake.create_bodies.clear()
    return run


class TestChatWithPilot:
    """A Pilot chat: Pilot's brain in the store on no project, reading only,
    its brief its first message, everyone's and resumed after a close (DB
    670, 673, 674, 677; F181.2 to F181.5, F181.8)."""

    def test_its_first_send_writes_a_chat_bound_to_nothing_and_a_run_in_the_store_root(
        self,
        session: DbSession,
        chats: StandaloneChatService,
        person: User,
        the_store: Environment,
    ) -> None:
        """DB 670, 671, 673: the run's Session holds no Environment until its
        start takes the store."""
        turn = _to_pilot(
            chats, person, model="sonnet", reasoning_effort=ReasoningEffort.HIGH
        )

        run = _read(session, turn.session_id)
        chat = _chat_of(session, run.id)
        assert (chat.kind_code, chat.environment_id, chat.cwd) == (
            StandaloneChatKind.PILOT,
            None,
            None,
        )
        assert (chat.model_code, chat.reasoning_effort_code, chat.title) == (
            ModelFamily.SONNET,
            ReasoningEffort.HIGH,
            ASKED,
        )
        assert (run.kind_code, run.project_id, run.environment_id, run.cwd) == (
            "standalone",
            None,
            None,
            STORE_ROOT,
        )
        assert (run.model, run.reasoning_effort, run.state_code) == (
            "sonnet",
            "high",
            SessionState.STARTING,
        )
        assert (turn.author_user_id, turn.words) == (person.id, ASKED)
        assert _counts(session) == (1, 1, 1, 1)
        assert _told() == [(chat.id, "made")]

    def test_its_first_message_is_its_brief_then_the_senders_line_and_the_words(
        self, chats: StandaloneChatService, person: User, the_store: Environment
    ) -> None:
        """DB 677; F181.3: the frame PilotProjects' chat skill reads, each
        line of its own."""
        turn = _to_pilot(chats, person)

        assert turn.message == _brief(
            turn.started_at, f"The message, from ada:\n{ASKED}"
        )

    def test_its_model_and_effort_are_the_brains_where_none_is_picked(
        self,
        session: DbSession,
        chats: StandaloneChatService,
        person: User,
        the_store: Environment,
    ) -> None:
        """F181.5; ruling D1."""
        chat = _chat_of(session, _to_pilot(chats, person).session_id)

        assert (chat.model_code, chat.reasoning_effort_code) == (
            ModelFamily.OPUS,
            ReasoningEffort.XHIGH,
        )

    def test_a_model_off_its_list_is_refused_with_nothing_written(
        self,
        session: DbSession,
        chats: StandaloneChatService,
        person: User,
        the_store: Environment,
    ) -> None:
        with pytest.raises(InvalidOperationException) as refused:
            _to_pilot(chats, person, model="haiku")

        assert str(refused.value) == (
            "Cannot send a message to Pilot because 'haiku' is no model on the list"
        )
        assert _counts(session) == (0, 0, 0, 0)

    def test_with_no_store_configured_it_is_refused_with_nothing_written(
        self, session: DbSession, chats: StandaloneChatService, person: User
    ) -> None:
        """F181.4: as a project chat's Send is refused."""
        with pytest.raises(InvalidOperationException) as refused:
            _to_pilot(chats, person)

        assert str(refused.value) == (
            "Cannot send a message to Pilot because Pilot has no store environment"
        )
        assert _counts(session) == (0, 0, 0, 0)

    def test_without_a_controller_configured_it_is_refused_with_nothing_written(
        self,
        session: DbSession,
        container: ServiceContainer,
        services: tuple[SessionStartService, RelayService],
        person: User,
        the_store: Environment,
    ) -> None:
        chats = _chats(container, services, controller_configured=False)

        with pytest.raises(InvalidOperationException) as refused:
            _to_pilot(chats, person)

        assert str(refused.value) == (
            "Cannot send a message to Pilot because no controller is configured"
        )
        assert _counts(session) == (0, 0, 0, 0)

    def test_its_run_starts_the_store_and_is_created_there_reading_only(
        self,
        session: DbSession,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        fake: _Chats,
        person: User,
        the_store: Environment,
    ) -> None:
        """F181.2, F181.4: the store started where it is stopped, under
        Pilot's claim as a project chat's start starts it; the create boxed
        with nothing under `/work` it writes, no surface, and its env naming
        its Session and no project."""
        turn = _to_pilot(chats, person)
        clear_after_commit_callbacks()

        run = _up(services, session, turn.session_id)

        assert (run.state_code, run.environment_id) == (
            SessionState.RUNNING,
            the_store.id,
        )
        assert fake.environment(the_store.id).status == "running"
        assert fake.create_bodies == [
            {
                "cwd": STORE_ROOT,
                "model": "opus",
                "reasoningEffort": "xhigh",
                "sandboxReadOnlyCwd": True,
                "env": [f"PILOT_SESSION={run.id}"],
            }
        ]
        assert fake.sent == [turn.message]
        assert run.token_hash != unheld_token_hash()

    def test_a_store_that_cannot_start_fails_its_turn_in_the_controllers_words(
        self,
        session: DbSession,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        fake: _Chats,
        person: User,
        the_store: Environment,
    ) -> None:
        """F180.4, F183.4: the title of the store's newest error issue."""
        fake.settle_starts(
            the_store.id, "error", Issue(severity="error", title=POD_FAILED)
        )
        turn = _to_pilot(chats, person)
        clear_after_commit_callbacks()

        run = _up(services, session, turn.session_id)

        assert run.state_code == SessionState.FAILED
        assert session.get_one(Turn, turn.id).error == POD_FAILED
        assert _last(session, run.id) == {"type": START_FAILED, "reason": POD_FAILED}

    def test_anyone_sends_in_it(
        self,
        session: DbSession,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        fake: _Chats,
        person: User,
        other: User,
        the_store: Environment,
    ) -> None:
        """F181.8: everyone's; a later message is the words after the
        sender's line, with no brief."""
        run = _pilot_idle(services, chats, session, fake, person)

        turn = chats.send(_chat_id(session, run.id), other, "And mine?")

        assert (turn.session_id, turn.seq, turn.error) == (run.id, 2, None)
        assert fake.sent == ["The message, from bo:\nAnd mine?"]

    def test_a_resume_after_a_close_sends_no_brief_in_the_store_the_record_names(
        self,
        session: DbSession,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        closes: ChatCloseService,
        fake: _Chats,
        person: User,
        other: User,
        the_store: Environment,
    ) -> None:
        """F181.4; DB 674: each run takes the store as the record names it at
        its start, and resumes the chat's conversation there."""
        run = _pilot_idle(services, chats, session, fake, person)
        chat_id = _chat_id(session, run.id)
        _due(session, run)
        closes.run_close_timer(session)
        clear_after_commit_callbacks()
        the_store.last_state = "gone"
        session.flush()
        later = store_environment(session, "example-pilot-store-2", name="pilot-store")
        _in_the_fleet(fake, later.id, "stopped")

        turn = chats.send(chat_id, other, "Still waiting?")
        clear_after_commit_callbacks()
        resumed = _up(services, session, turn.session_id)

        assert resumed.id != run.id
        assert (resumed.environment_id, resumed.conversation_id) == (later.id, THREAD)
        assert turn.message == "The message, from bo:\nStill waiting?"
        assert [body.get("resume") for body in fake.create_bodies] == [THREAD]
        assert fake.sent == [turn.message]

    def test_a_run_that_starts_afresh_sends_the_brief_again(
        self,
        session: DbSession,
        container: ServiceContainer,
        chats: StandaloneChatService,
        person: User,
        the_store: Environment,
    ) -> None:
        """DB 168, 677, D333: its first run never came up, so the chat has no
        conversation to resume, and the brief names its sender, the same
        person's included."""
        container.controller_outage().call_unanswered()
        first = _to_pilot(chats, person)
        chat_id = _chat_id(session, first.session_id)
        chats.stop(chat_id, person)
        container.controller_outage().probe_answered()
        clear_after_commit_callbacks()

        turn = chats.send(chat_id, person, "Again")

        assert _read(session, turn.session_id).conversation_id is None
        assert turn.message == _brief(turn.started_at, "The message, from ada:\nAgain")

    def test_its_title_never_reads_its_brief(
        self,
        session: DbSession,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        titles: StandaloneChatTitles,
        fake: _Chats,
        person: User,
        the_store: Environment,
    ) -> None:
        """F179.6: KubeCoder's last prompt, the brief as Claude Code records a
        slash command, is the person's words; the brief's command alone, as
        KubeCoder titles a slash command, keeps the title shown."""
        run = _pilot_idle(services, chats, session, fake, person)
        chat_id = _chat_id(session, run.id)
        assert run.controller_session is not None
        brief = _brief_turn(session, run.id)
        assert fake.session(the_store.id, run.controller_session).title == (
            _brief_as_reported(brief)
        )
        _chat_of(session, run.id).title = "Retitled meanwhile"
        session.flush()

        assert _title(titles, session, chat_id) == ASKED

        _chat_of(session, run.id).title = "Retitled meanwhile"
        session.flush()
        fake.title_session(the_store.id, run.controller_session, "/chat")

        assert _title(titles, session, chat_id) == "Retitled meanwhile"

    def test_its_title_stays_the_persons_words_after_a_resume(
        self,
        session: DbSession,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        titles: StandaloneChatTitles,
        closes: ChatCloseService,
        fake: _Chats,
        person: User,
        other: User,
        the_store: Environment,
    ) -> None:
        """F179.6, F181.4: the resume's prompt, and the brief where KubeCoder
        still reports it, are each their person's words."""
        run = _pilot_idle(services, chats, session, fake, person)
        brief = _brief_turn(session, run.id)
        chat_id = _closed_on_the_timer(session, closes, run)
        clear_after_commit_callbacks()
        turn = chats.send(chat_id, other, "Still\nwaiting?")
        clear_after_commit_callbacks()
        _up(services, session, turn.session_id)
        resumed = _answered(services, session, fake, turn.session_id)
        clear_after_commit_callbacks()
        assert resumed.controller_session is not None

        assert _title(titles, session, chat_id) == "Still waiting?"

        fake.title_session(
            the_store.id,
            resumed.controller_session,
            _brief_as_reported(brief),
        )

        assert _title(titles, session, chat_id) == ASKED


class TestTheStoresUpdate:
    """Under a Store Update unlifted, a message to a chat in the store is
    refused with nothing written, a first Send included; chats in every
    other environment go on (F181.6, F183.10; DB 282)."""

    def test_a_pilot_chats_first_send_is_refused(
        self,
        session: DbSession,
        chats: StandaloneChatService,
        person: User,
        the_store: Environment,
    ) -> None:
        store_hold(session)

        with pytest.raises(InvalidOperationException) as refused:
            _to_pilot(chats, person)

        assert str(refused.value) == (
            "Cannot send a message to Pilot because Pilot is updating"
        )
        assert _counts(session) == (0, 0, 0, 0)

    def test_a_first_send_in_the_stores_environment_is_refused(
        self,
        session: DbSession,
        chats: StandaloneChatService,
        person: User,
    ) -> None:
        store_environment(session, ENV)
        store_hold(session)

        with pytest.raises(InvalidOperationException) as refused:
            _first(chats, person)

        assert str(refused.value) == (
            "Cannot send a message because Pilot is updating its store"
        )
        assert _counts(session) == (0, 0, 0, 0)

    def test_a_pilot_chats_later_message_is_refused_with_nothing_written(
        self,
        session: DbSession,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        fake: _Chats,
        person: User,
        the_store: Environment,
    ) -> None:
        run = _pilot_idle(services, chats, session, fake, person)
        store_hold(session)
        counted = _counts(session)

        with pytest.raises(InvalidOperationException) as refused:
            chats.send(_chat_id(session, run.id), person, "Still there?")

        assert str(refused.value) == (
            "Cannot send a message to Pilot because Pilot is updating"
        )
        assert _counts(session) == counted
        assert fake.sent == []

    def test_a_later_message_in_the_stores_environment_is_refused_with_nothing_written(
        self,
        session: DbSession,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        fake: _Chats,
        person: User,
    ) -> None:
        store_environment(session, ENV, name=ENV_NAME)
        run = _idle(services, chats, session, fake, person)
        store_hold(session)
        counted = _counts(session)

        with pytest.raises(InvalidOperationException) as refused:
            chats.send(_chat_id(session, run.id), person, "Still there?")

        assert str(refused.value) == (
            "Cannot send a message because Pilot is updating its store"
        )
        assert _counts(session) == counted
        assert fake.sent == []

    def test_a_chat_in_another_environment_goes_on(
        self,
        session: DbSession,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        fake: _Chats,
        person: User,
        the_store: Environment,
    ) -> None:
        run = _idle(services, chats, session, fake, person)
        store_hold(session)

        turn = chats.send(_chat_id(session, run.id), person, "Still there?")

        assert (turn.session_id, turn.error) == (run.id, None)
        assert fake.sent == ["Still there?"]
