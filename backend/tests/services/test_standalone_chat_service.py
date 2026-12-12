"""A person's message in Chat, and a chat in an environment's run on the
session seam: the first Send makes the chat, its run, the run's Session and
its first Turn; a later message goes to the open run or makes the next; the
run's environment is started for a person; the controller's outage holds a
turn and never fails it; and what the browsers are told is Chat's own (DB
decision 93, assertions 671 to 679, 683; F179.4, F179.5, F182.11, F182.13,
F183.2)."""

import json
import threading
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from queue import Empty
from typing import Any

import pytest
from dependency_injector import providers
from flask import Flask
from sqlalchemy import func, select
from sqlalchemy.orm import Session as DbSession
from werkzeug.wrappers import Request, Response

from app import models
from app.database import scoped_session
from app.engine.bus import EngineEvent
from app.exceptions import InvalidOperationException, RecordNotFoundException
from app.models import (
    Environment,
    Hold,
    StandaloneChat,
    StandaloneChatRun,
    Turn,
    UsageReading,
    User,
    WindowShare,
)
from app.models.reference import (
    HoldKind,
    ModelFamily,
    ReasoningEffort,
    RecordKind,
    SessionState,
    StandaloneChatKind,
    TurnCause,
    UsageWindow,
    UserKind,
)
from app.services.chat_close_service import ChatCloseService
from app.services.container import ServiceContainer
from app.services.environment_person_start import PersonStart
from app.services.environment_pool import EnvironmentPool
from app.services.environment_service import EnvironmentService
from app.services.pilot_server import PilotServer, unheld_token_hash
from app.services.relay_service import RelayService
from app.services.session_record_service import read_records
from app.services.session_start_service import SessionStartService
from app.services.sse_connection_manager import SSEConnection
from app.services.standalone_chat_service import (
    StandaloneChatService,
    prompt_title,
)
from app.services.standalone_chat_use import EVENT_NAME, _Told
from app.services.start_gate import WorkSlots
from app.services.supervisor import LoopHandle
from app.services.turn_end_read_service import TurnEndReadService
from app.utils import after_commit as after_commit_module
from app.utils.after_commit import (
    clear_after_commit_callbacks,
    run_after_commit_callbacks,
)
from tests.support.environments import store_environment
from tests.support.fake_controller import ServedFakeController, client_of
from tests.support.locks import in_thread, lock_waits
from tests.support.store_updates import hold as store_hold
from tests.support.supervisor import WAIT_SECONDS, Supervise, wait_until

MCP_URL = "https://pilot-mcp.example.com/mcp"
ENV = "example-camp-1a2b3c"
ENV_NAME = "Camp-1"
REPO = "example/Camp"
CWD = "/work/Camp"
WORDS = "Why does the badge render twice?"
THREAD = "thread-1"
"""Claude Code's conversation a run's first turn named."""


class _Chats(ServedFakeController):
    """The fake, keeping each headless create's body and each send's
    message, and running `during_settle` once, as a bring-up's wait is
    answered."""

    def __init__(self, keepalive_seconds: float) -> None:
        super().__init__(keepalive_seconds)
        self.create_bodies: list[dict[str, Any]] = []
        self.sent: list[str] = []
        self.during_settle: Any = None

    def _create_session(self, request: Request, env_id: str) -> Response:
        self.create_bodies.append(request.get_json(silent=True) or {})
        return super()._create_session(request, env_id)

    def _send(self, request: Request, env_id: str, name: str) -> Response:
        self.sent.append((request.get_json(silent=True) or {}).get("message"))
        return super()._send(request, env_id, name)

    def _get_environment(self, request: Request, env_id: str) -> Response:
        if "wait" in request.args:
            hook, self.during_settle = self.during_settle, None
            if hook is not None:
                hook()
        return super()._get_environment(request, env_id)


@pytest.fixture(autouse=True)
def _no_callbacks() -> Iterator[None]:
    clear_after_commit_callbacks()
    yield
    clear_after_commit_callbacks()


@pytest.fixture
def fake(container: ServiceContainer) -> Iterator[_Chats]:
    """The fake controller, `container`'s client on it, with the chat's
    environment, stopped."""
    served = _Chats(keepalive_seconds=0.2)
    client_of(container, served)
    served.add_environment(ENV, name=ENV_NAME, repo=REPO, status="stopped")
    try:
        yield served
    finally:
        served.close()


def _person_start(container: ServiceContainer) -> PersonStart:
    """The start for a person on the test's outage, the container's for the
    test: its Singleton outlives the test, and the outage with it."""
    start = PersonStart(
        container=container,
        environment_service=container.environment_service(),
        outage=container.controller_outage(),
        sse_connection_manager=container.sse_connection_manager(),
    )
    container.environment_person_start.override(providers.Object(start))
    return start


def _services(
    container: ServiceContainer, supervise: Supervise
) -> tuple[SessionStartService, RelayService]:
    """The start and the relay on a supervisor of their own, whose loops never
    run, handing Pilot's server at `MCP_URL` to a create with a surface."""
    _person_start(container)
    supervisor, _ = supervise(container)
    environments = EnvironmentService(container=container, stop_after_seconds=1800)
    slots = WorkSlots(work_max=3, project_max=3)
    pilot_server = PilotServer(MCP_URL)
    container.turn_end_read_service.override(
        providers.Object(
            TurnEndReadService(
                container=container,
                supervisor=supervisor,
                session_streams=container.session_stream_service(),
            )
        )
    )
    relays = RelayService(
        container=container,
        supervisor=supervisor,
        session_streams=container.session_stream_service(),
        environment_service=environments,
        work_slots=slots,
        pilot_server=pilot_server,
        chat_closes=ChatCloseService(
            container=container,
            supervisor=supervisor,
            session_streams=container.session_stream_service(),
            close_after_seconds=3300,
        ),
    )
    starts = SessionStartService(
        container=container,
        supervisor=supervisor,
        session_streams=container.session_stream_service(),
        environment_service=environments,
        environment_pool=EnvironmentPool(
            container=container,
            supervisor=supervisor,
            environment_service=environments,
            delete_after_seconds=604800,
        ),
        relay_service=relays,
        controller_outage=container.controller_outage(),
        work_slots=slots,
        usage_halts=container.usage_halts(),
        pilot_server=pilot_server,
        controller_configured=True,
        environment_store=container.environment_store(),
    )
    return starts, relays


def _chats(
    container: ServiceContainer,
    services: tuple[SessionStartService, RelayService],
    *,
    controller_configured: bool = True,
) -> StandaloneChatService:
    """The service on the container's session of the calling thread, the
    brain's model and effort `opus` and `xhigh`."""
    return StandaloneChatService(
        db=container.db_session(),
        container=container,
        relay_service=services[1],
        session_start_service=services[0],
        session_record_service=container.session_record_service(),
        environment_service=EnvironmentService(
            container=container, stop_after_seconds=1800
        ),
        controller_configured=controller_configured,
        brain_model="opus",
        brain_reasoning_effort="xhigh",
    )


@pytest.fixture
def services(
    container: ServiceContainer, fake: _Chats, supervise: Supervise
) -> tuple[SessionStartService, RelayService]:
    return _services(container, supervise)


@pytest.fixture
def chats(
    container: ServiceContainer, services: tuple[SessionStartService, RelayService]
) -> StandaloneChatService:
    return _chats(container, services)


@pytest.fixture
def other(session: DbSession) -> User:
    """A second person who has signed in."""
    user = User(
        kind_code=UserKind.PERSON,
        subject="subject-bo",
        handle="bo",
        name="Bo Example",
        avatar_slot=2,
    )
    session.add(user)
    session.flush()
    return user


def _first(
    chats: StandaloneChatService, person: User, words: str = WORDS, **picked: Any
) -> Turn:
    return chats.first_send(person, words, ENV, CWD, **picked)


def _read(db: DbSession, run_id: uuid.UUID) -> models.Session:
    return db.get_one(models.Session, run_id, populate_existing=True)


def _chat_of(db: DbSession, run_id: uuid.UUID) -> StandaloneChat:
    run = db.get_one(StandaloneChatRun, run_id, populate_existing=True)
    return db.get_one(StandaloneChat, run.standalone_chat_id, populate_existing=True)


def _counts(db: DbSession) -> tuple[int, int, int, int]:
    """The chats, the runs, the Sessions and the Turns."""
    return tuple(  # type: ignore[return-value]
        db.scalar(select(func.count()).select_from(table)) or 0
        for table in (StandaloneChat, StandaloneChatRun, models.Session, Turn)
    )


def _told() -> list[tuple[uuid.UUID, str]]:
    """Chat's events the transaction holds for its commit."""
    return [
        (callback.chat_id, callback.change)
        for callback in after_commit_module._callbacks.get()
        if isinstance(callback, _Told)
    ]


def _up(
    services: tuple[SessionStartService, RelayService], db: DbSession, run_id: uuid.UUID
) -> models.Session:
    """The run's start loop run, as its loop calls it."""
    services[0].run(run_id, LoopHandle(f"start:{run_id}"))
    clear_after_commit_callbacks()
    return _read(db, run_id)


def _answered(
    services: tuple[SessionStartService, RelayService],
    db: DbSession,
    fake: _Chats,
    run_id: uuid.UUID,
    *,
    error: bool = False,
) -> models.Session:
    """The run's turn in flight answered to its end, naming `THREAD`, and
    relayed as its loop relays it."""
    run = _read(db, run_id)
    assert run.controller_session is not None
    fake.play(
        ENV,
        run.controller_session,
        [json.dumps({"type": "system", "subtype": "init", "session_id": THREAD})],
    )
    if error:
        fake.finish(ENV, run.controller_session, "error", "Claude's usage limit hit")
    else:
        fake.finish(ENV, run.controller_session, "success", "Twice, by the effect.")
    services[1].relay(run_id, LoopHandle(f"relay:{run_id}"))
    return _read(db, run_id)


def _idle(
    services: tuple[SessionStartService, RelayService],
    chats: StandaloneChatService,
    db: DbSession,
    fake: _Chats,
    person: User,
) -> models.Session:
    """A chat made with `WORDS`, its first turn ended: its run idle on its
    headless session, which holds `THREAD`."""
    first = _first(chats, person)
    clear_after_commit_callbacks()
    _up(services, db, first.session_id)
    run = _answered(services, db, fake, first.session_id)
    clear_after_commit_callbacks()
    assert (run.state_code, run.conversation_id) == (SessionState.IDLE, THREAD)
    fake.sent.clear()
    return run


class TestFirstSend:
    def test_one_transaction_writes_the_chat_its_run_the_session_and_the_turn(
        self,
        session: DbSession,
        chats: StandaloneChatService,
        person: User,
    ) -> None:
        """DB 671, 673: the run's Session is a `standalone` one on no project,
        in the chat's environment and folder, on its model and effort."""
        turn = _first(
            chats, person, model="sonnet", reasoning_effort=ReasoningEffort.HIGH
        )

        run = _read(session, turn.session_id)
        chat = _chat_of(session, run.id)
        assert (run.kind_code, run.project_id, run.environment_id, run.cwd) == (
            "standalone",
            None,
            ENV,
            CWD,
        )
        assert (run.model, run.reasoning_effort, run.conversation_id) == (
            "sonnet",
            "high",
            None,
        )
        assert (chat.kind_code, chat.environment_id, chat.cwd) == (
            StandaloneChatKind.ENVIRONMENT,
            ENV,
            CWD,
        )
        assert (chat.model_code, chat.reasoning_effort_code) == (
            ModelFamily.SONNET,
            ReasoningEffort.HIGH,
        )
        assert (chat.conversation_id, chat.title) == (None, WORDS)
        assert chat.created_at == chat.last_message_at == turn.started_at
        assert session.get_one(StandaloneChatRun, run.id).closed_at is None
        assert (turn.seq, turn.author_user_id, turn.words, turn.cause_code) == (
            1,
            person.id,
            WORDS,
            TurnCause.PERSON,
        )
        assert (turn.quote_item_id, turn.quote_block_id) == (None, None)
        assert [
            stored.record.kind_code
            for stored in read_records(session, run.id, limit=10)
        ] == [RecordKind.SEND, RecordKind.SERVER]
        assert _counts(session) == (1, 1, 1, 1)

    def test_its_message_is_the_words_after_the_senders_line(
        self, chats: StandaloneChatService, person: User
    ) -> None:
        """DB 677; F179.5: the line names no standing, and the words follow
        as they were written."""
        turn = _first(chats, person)

        assert turn.message == f"The message, from ada:\n{WORDS}"

    def test_its_model_and_effort_are_the_brains_where_none_is_picked(
        self, session: DbSession, chats: StandaloneChatService, person: User
    ) -> None:
        """Ruling D1: the brain's, as deployed."""
        turn = _first(chats, person)

        chat = _chat_of(session, turn.session_id)
        run = _read(session, turn.session_id)
        assert (chat.model_code, chat.reasoning_effort_code) == (
            ModelFamily.OPUS,
            ReasoningEffort.XHIGH,
        )
        assert (run.model, run.reasoning_effort) == ("opus", "xhigh")

    @pytest.mark.parametrize(
        ("picked", "refusal"),
        [
            ({"model": "haiku"}, "'haiku' is no model on the list"),
            ({"reasoning_effort": "extreme"}, "'extreme' is no effort on the list"),
        ],
    )
    def test_a_model_or_an_effort_off_its_list_is_refused_with_nothing_written(
        self,
        session: DbSession,
        chats: StandaloneChatService,
        fake: _Chats,
        person: User,
        picked: dict[str, str],
        refusal: str,
    ) -> None:
        with pytest.raises(
            InvalidOperationException, match=f"Cannot send a message because {refusal}"
        ):
            _first(chats, person, **picked)

        assert _counts(session) == (0, 0, 0, 0)
        assert fake.calls == []

    def test_a_default_off_its_list_is_refused_as_a_pick_is(
        self,
        session: DbSession,
        container: ServiceContainer,
        services: tuple[SessionStartService, RelayService],
        person: User,
    ) -> None:
        chats = _chats(container, services)
        chats.brain_model = "claude-opus-4"

        with pytest.raises(InvalidOperationException, match="no model on the list"):
            _first(chats, person)

        assert _counts(session) == (0, 0, 0, 0)

    def test_without_a_controller_configured_nothing_is_written(
        self,
        session: DbSession,
        container: ServiceContainer,
        services: tuple[SessionStartService, RelayService],
        fake: _Chats,
        person: User,
    ) -> None:
        chats = _chats(container, services, controller_configured=False)

        with pytest.raises(
            InvalidOperationException, match="no controller is configured"
        ):
            _first(chats, person)

        assert _counts(session) == (0, 0, 0, 0)
        assert fake.calls == []

    def test_an_environment_the_controller_does_not_have_is_not_found(
        self, session: DbSession, chats: StandaloneChatService, person: User
    ) -> None:
        with pytest.raises(RecordNotFoundException, match="example-gone"):
            chats.first_send(person, WORDS, "example-gone", CWD)

        assert _counts(session) == (0, 0, 0, 0)

    def test_the_first_touch_makes_the_environments_row_and_a_known_one_asks_nothing(
        self,
        session: DbSession,
        chats: StandaloneChatService,
        fake: _Chats,
        person: User,
    ) -> None:
        _first(chats, person)
        row = session.get_one(Environment, ENV)
        assert (row.name, row.repo, row.server_started_at) == (ENV_NAME, REPO, None)
        fake.calls.clear()

        _first(chats, person, "Another")

        assert fake.calls == []

    def test_it_is_told_made_and_raises_no_projects_event(
        self,
        session: DbSession,
        chats: StandaloneChatService,
        person: User,
        engine_events: list[EngineEvent],
    ) -> None:
        turn = _first(chats, person)

        assert _told() == [(_chat_of(session, turn.session_id).id, "made")]
        session.commit()
        assert engine_events == []

    def test_its_title_is_the_first_message_as_kubecoder_titles_a_prompt(
        self, session: DbSession, chats: StandaloneChatService, person: User
    ) -> None:
        """DB 681: lines joined and cut at 200 characters with "…"."""
        words = "Why\nthe badge " + "x" * 300

        turn = _first(chats, person, words)

        title = _chat_of(session, turn.session_id).title
        assert title.startswith("Why the badge x")
        assert (len(title), title[-1]) == (201, "…")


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


class TestTheGate:
    """A run's start is held for the controller alone, and for the store's
    update only where its run is in the store (DB 229); no pause, usage halt,
    slot or queue holds it, and it needs no store (F183.2)."""

    def test_with_the_gate_open_it_starts_with_no_store(
        self,
        session: DbSession,
        chats: StandaloneChatService,
        person: User,
    ) -> None:
        turn = _first(chats, person)

        run = _read(session, turn.session_id)
        assert run.state_code == SessionState.STARTING
        assert run.current_line is not None
        assert run.current_line["text"] == f"Starting {ENV_NAME}…"

    def test_the_outage_holds_it(
        self,
        session: DbSession,
        container: ServiceContainer,
        chats: StandaloneChatService,
        person: User,
    ) -> None:
        container.controller_outage().call_unanswered()

        turn = _first(chats, person)

        run = _read(session, turn.session_id)
        assert run.state_code == SessionState.HELD
        hold = session.scalars(select(Hold).where(Hold.session_id == run.id)).one()
        assert hold.kind_code == HoldKind.OUTAGE

    def test_a_usage_halt_and_a_store_update_hold_it_not(
        self,
        session: DbSession,
        container: ServiceContainer,
        chats: StandaloneChatService,
        person: User,
        store: Environment,
    ) -> None:
        now = datetime.now(UTC)
        reading = UsageReading(taken_at=now, received_at=now, stale=False)
        session.add(reading)
        session.flush()
        session.add_all(
            WindowShare(
                reading_id=reading.id,
                window_code=window,
                share=0.99,
                resets_at=now + timedelta(days=1),
            )
            for window in (UsageWindow.SEVEN_DAY, UsageWindow.FIVE_HOUR)
        )
        session.flush()
        assert container.usage_halts().halted(session) is not None
        store_hold(session)

        turn = _first(chats, person)

        assert _read(session, turn.session_id).state_code == SessionState.STARTING

    def test_a_store_update_holds_one_in_the_store(
        self,
        session: DbSession,
        container: ServiceContainer,
        fake: _Chats,
        chats: StandaloneChatService,
        person: User,
    ) -> None:
        store_environment(session, ENV)
        store_hold(session)

        turn = _first(chats, person)

        run = _read(session, turn.session_id)
        assert run.state_code == SessionState.HELD
        hold = session.scalars(select(Hold).where(Hold.session_id == run.id)).one()
        assert hold.kind_code == HoldKind.STORE_UPDATE


class TestTheRunsStart:
    """A run's environment is started for a person, its create carries no box
    and no surface, and its Turn goes out (F179.4; DB 679, 683)."""

    def test_its_environment_starts_for_a_person_with_no_claim(
        self,
        session: DbSession,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        fake: _Chats,
        person: User,
    ) -> None:
        turn = _first(chats, person)
        clear_after_commit_callbacks()
        asked = datetime.now(UTC)

        run = _up(services, session, turn.session_id)

        assert run.state_code == SessionState.RUNNING
        assert fake.environment(ENV).status == "running"
        row = session.get_one(Environment, ENV, populate_existing=True)
        assert row.started_for_person_at is not None
        assert row.started_for_person_at >= asked
        assert (row.server_started_at, row.stop_due_at, row.started_pod_at) == (
            None,
            None,
            None,
        )

    def test_its_create_is_unboxed_and_handed_nothing(
        self,
        session: DbSession,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        fake: _Chats,
        person: User,
    ) -> None:
        """F179.4; DB 679: no box, no surface, so no tool of Pilot's, and its
        token is minted for no one."""
        turn = _first(chats, person)
        clear_after_commit_callbacks()

        run = _up(services, session, turn.session_id)

        assert fake.create_bodies == [
            {"cwd": CWD, "model": "opus", "reasoningEffort": "xhigh"}
        ]
        assert fake.sent == [turn.message]
        assert run.token_hash != unheld_token_hash()

    def test_an_outage_beginning_while_its_environment_starts_holds_the_turn(
        self,
        session: DbSession,
        container: ServiceContainer,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        fake: _Chats,
        person: User,
    ) -> None:
        """F183.2: the start for a person fails a pick at once there; a turn
        waits on "Waiting for the controller" where its rows stand, and goes
        on once the controller answers."""
        turn = _first(chats, person)
        clear_after_commit_callbacks()
        fake.during_settle = fake.outage

        run = _up(services, session, turn.session_id)

        assert (run.state_code, run.error) == (SessionState.HELD, None)
        assert container.controller_outage().holds
        hold = session.scalars(
            select(Hold).where(Hold.session_id == run.id, Hold.ended_at.is_(None))
        ).one()
        assert hold.kind_code == HoldKind.OUTAGE
        assert session.get_one(Turn, turn.id).ended_at is None

        fake.outage(on=False)
        container.controller_outage().probe_answered()
        services[0].release(LoopHandle("start:held"))
        clear_after_commit_callbacks()
        run = _up(services, session, turn.session_id)

        assert run.state_code == SessionState.RUNNING
        assert fake.sent == [turn.message]

    def test_an_outage_on_when_its_start_is_asked_holds_the_turn(
        self,
        session: DbSession,
        container: ServiceContainer,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        person: User,
    ) -> None:
        turn = _first(chats, person)
        clear_after_commit_callbacks()
        container.controller_outage().call_unanswered()

        run = _up(services, session, turn.session_id)

        assert (run.state_code, run.error) == (SessionState.HELD, None)

    def test_a_held_turn_goes_on_from_the_record_after_a_restart(
        self,
        session: DbSession,
        container: ServiceContainer,
        supervise: Supervise,
        fake: _Chats,
        person: User,
    ) -> None:
        """A fresh process's start reads the held run as the record has it."""
        container.controller_outage().call_unanswered()
        turn = _first(_chats(container, _services(container, supervise)), person)
        clear_after_commit_callbacks()
        container.controller_outage().probe_answered()
        restarted = _services(container, supervise)

        restarted[0].release(LoopHandle("start:held"))
        clear_after_commit_callbacks()
        run = _up(restarted, session, turn.session_id)

        assert run.state_code == SessionState.RUNNING

    def test_a_turn_that_met_the_quota_wall_ends_with_claudes_reason_unnudged(
        self,
        session: DbSession,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        fake: _Chats,
        person: User,
    ) -> None:
        """F135.3 does not reach a chat: nothing nudges it."""
        turn = _first(chats, person)
        clear_after_commit_callbacks()
        _up(services, session, turn.session_id)

        run = _answered(services, session, fake, turn.session_id, error=True)

        assert (run.state_code, run.nudge_owed_at) == (SessionState.IDLE, None)
        assert session.get_one(Turn, turn.id).error == "Claude's usage limit hit"


class TestALaterSend:
    def test_a_message_to_the_idle_run_goes_through_the_relay(
        self,
        session: DbSession,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        fake: _Chats,
        person: User,
    ) -> None:
        run = _idle(services, chats, session, fake, person)
        chat = _chat_of(session, run.id)

        turn = chats.send(chat.id, person, "And the second time?")

        assert (turn.session_id, turn.seq, turn.message, turn.words) == (
            run.id,
            2,
            "And the second time?",
            "And the second time?",
        )
        assert fake.sent == ["And the second time?"]
        assert _read(session, run.id).state_code == SessionState.RUNNING
        assert _chat_of(session, run.id).last_message_at == turn.started_at
        assert _told() == [(chat.id, "turn_began")]

    def test_another_persons_message_carries_their_line(
        self,
        session: DbSession,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        fake: _Chats,
        person: User,
        other: User,
    ) -> None:
        run = _idle(services, chats, session, fake, person)

        turn = chats.send(_chat_of(session, run.id).id, other, "Seen it too.")

        assert turn.message == "The message, from bo:\nSeen it too."
        assert turn.author_user_id == other.id

    @pytest.mark.parametrize(
        "state", [SessionState.HELD, SessionState.STARTING, SessionState.RUNNING]
    )
    def test_a_message_while_a_turn_is_in_flight_is_refused_with_nothing_written(
        self,
        session: DbSession,
        chats: StandaloneChatService,
        fake: _Chats,
        person: User,
        state: SessionState,
    ) -> None:
        """DB 678; F182.11: no Turn written and none held."""
        first = _first(chats, person)
        _read(session, first.session_id).state_code = state
        session.flush()
        clear_after_commit_callbacks()
        fake.calls.clear()

        with pytest.raises(
            InvalidOperationException,
            match="Cannot send a message because a turn is in flight",
        ):
            chats.send(_chat_of(session, first.session_id).id, person, "Again")

        assert _counts(session) == (1, 1, 1, 1)
        assert fake.calls == []

    def test_a_stopped_turn_still_ending_is_in_flight(
        self,
        session: DbSession,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        fake: _Chats,
        person: User,
    ) -> None:
        first = _first(chats, person)
        clear_after_commit_callbacks()
        run = _up(services, session, first.session_id)
        run.state_code = SessionState.STOPPED
        session.flush()

        with pytest.raises(InvalidOperationException, match="a turn is in flight"):
            chats.send(_chat_of(session, run.id).id, person, "Again")

    def test_no_chat_has_the_id(
        self, chats: StandaloneChatService, person: User
    ) -> None:
        with pytest.raises(RecordNotFoundException):
            chats.send(uuid.uuid4(), person, WORDS)


class TestTheNextRun:
    """Once the open run has closed, a message makes the next run, its
    Session a copy of the chat's folder, model, effort and conversation (DB
    672, 673, 675)."""

    def test_it_resumes_the_chats_conversation_in_its_environment_and_folder(
        self,
        session: DbSession,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        fake: _Chats,
        person: User,
        other: User,
    ) -> None:
        first = _idle(services, chats, session, fake, person)
        chat = _chat_of(session, first.id)
        session.get_one(StandaloneChatRun, first.id).closed_at = datetime.now(UTC)
        session.flush()

        turn = chats.send(chat.id, other, "Picking this up.")

        run = _read(session, turn.session_id)
        assert run.id != first.id
        assert (run.kind_code, run.project_id, run.environment_id, run.cwd) == (
            "standalone",
            None,
            ENV,
            CWD,
        )
        assert (run.model, run.reasoning_effort, run.conversation_id) == (
            "opus",
            "xhigh",
            THREAD,
        )
        assert (turn.seq, turn.message) == (
            1,
            "The message, from bo:\nPicking this up.",
        )
        assert run.state_code == SessionState.STARTING
        assert session.get_one(StandaloneChatRun, run.id).standalone_chat_id == chat.id
        assert _told() == [(chat.id, "turn_began")]

    def test_the_same_persons_message_after_a_close_carries_no_line(
        self,
        session: DbSession,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        fake: _Chats,
        person: User,
    ) -> None:
        """DB 677: across runs."""
        first = _idle(services, chats, session, fake, person)
        session.get_one(StandaloneChatRun, first.id).closed_at = datetime.now(UTC)
        session.flush()

        turn = chats.send(_chat_of(session, first.id).id, person, "Back again.")

        assert turn.message == "Back again."

    def test_a_chat_whose_run_never_came_up_starts_afresh(
        self,
        session: DbSession,
        chats: StandaloneChatService,
        person: User,
    ) -> None:
        first = _first(chats, person)
        run = _read(session, first.session_id)
        run.state_code = SessionState.FAILED
        session.get_one(StandaloneChatRun, run.id).closed_at = datetime.now(UTC)
        session.flush()

        turn = chats.send(_chat_of(session, run.id).id, person, "Again")

        assert _read(session, turn.session_id).conversation_id is None


class TestTheChatsConversation:
    """The first of a chat's runs to come up gives it its conversation, once
    (DB 673)."""

    def test_its_first_runs_turn_end_sets_it(
        self,
        session: DbSession,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        fake: _Chats,
        person: User,
    ) -> None:
        run = _idle(services, chats, session, fake, person)

        assert _chat_of(session, run.id).conversation_id == THREAD

    def test_a_later_run_never_changes_it(
        self,
        session: DbSession,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        fake: _Chats,
        person: User,
    ) -> None:
        first = _idle(services, chats, session, fake, person)
        chat = _chat_of(session, first.id)
        session.get_one(StandaloneChatRun, first.id).closed_at = datetime.now(UTC)
        session.flush()
        turn = chats.send(chat.id, person, "Again")
        clear_after_commit_callbacks()
        _read(session, turn.session_id).conversation_id = "thread-2"
        session.flush()
        _up(services, session, turn.session_id)

        assert (
            _answered(services, session, fake, turn.session_id).conversation_id
            == "thread-2"
        )

        assert _chat_of(session, first.id).conversation_id == THREAD


class TestChatsEvents:
    """A chat made, a turn begun and a turn ended reach every person's open
    connections as Chat's own event, and raise no project's (F182.13)."""

    def test_each_reaches_every_persons_connections(
        self,
        session: DbSession,
        container: ServiceContainer,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        fake: _Chats,
        person: User,
        other: User,
        engine_events: list[EngineEvent],
    ) -> None:
        manager = container.sse_connection_manager()
        assert person.subject is not None and other.subject is not None
        connections = [
            manager.on_connect("ada-1", person.subject),
            manager.on_connect("bo-1", other.subject),
        ]
        try:
            first = _first(chats, person)
            chat_id = _chat_of(session, first.session_id).id
            run_after_commit_callbacks()
            _up(services, session, first.session_id)
            _answered(services, session, fake, first.session_id)
            chats.send(chat_id, other, "And again?")
            run_after_commit_callbacks()

            for connection in connections:
                assert _changes(connection) == [
                    (str(chat_id), "made"),
                    (str(chat_id), "turn_ended"),
                    (str(chat_id), "turn_began"),
                ]
            assert engine_events == []
        finally:
            for connection in connections:
                manager.on_disconnect(connection)


def _changes(connection: SSEConnection) -> list[tuple[str, str]]:
    """Chat's events the connection holds, each its chat and its change."""
    changes = []
    while True:
        try:
            frame = connection.next_frame(timeout=0)
        except Empty:
            return changes
        assert frame is not None
        event = json.loads(frame.removeprefix("data: "))
        if event["type"] == EVENT_NAME:
            changes.append((event["payload"]["chat_id"], event["payload"]["change"]))


class TestTwoSendsMeeting:
    def test_of_two_messages_at_once_the_first_is_taken_and_the_second_refused(
        self, committed_app: Flask, supervise: Supervise
    ) -> None:
        """DB 678: the second waits on the chat's row, which the first holds
        to its commit, then finds its turn in flight."""
        container = committed_app.container
        fake = _Chats(keepalive_seconds=0.2)
        client_of(container, fake)
        fake.add_environment(ENV, name=ENV_NAME, repo=REPO, status="running")
        try:
            services = _services(container, supervise)
            with scoped_session(container) as db:
                ada = User(
                    kind_code=UserKind.PERSON,
                    subject="subject-ada",
                    handle="ada",
                    name="Ada Example",
                    avatar_slot=1,
                )
                db.add(ada)
                db.flush()
                ada_id = ada.id
                first = _chats(container, services).first_send(ada, WORDS, ENV, CWD)
                run_id = first.session_id
            services[0].run(run_id, LoopHandle(f"start:{run_id}"))
            with scoped_session(container) as db:
                run = db.get_one(models.Session, run_id)
                assert run.controller_session is not None
                fake.finish(ENV, run.controller_session, "success", "Done.")
            services[1].relay(run_id, LoopHandle(f"relay:{run_id}"))
            with scoped_session(container) as db:
                chat_id = db.scalars(
                    select(StandaloneChatRun.standalone_chat_id).where(
                        StandaloneChatRun.id == run_id
                    )
                ).one()
            written, proceed = threading.Event(), threading.Event()

            def send(words: str) -> int:
                with scoped_session(container) as db:
                    turn = _chats(container, services).send(
                        chat_id, db.get_one(User, ada_id), words
                    )
                    if words == "Two":
                        written.set()
                        assert proceed.wait(WAIT_SECONDS)
                    return turn.seq

            first_send = in_thread(lambda: send("Two"))
            assert written.wait(WAIT_SECONDS)
            second = in_thread(lambda: send("Three"))
            wait_until(lambda: lock_waits(container) == 1, "the second send waiting")
            proceed.set()

            assert first_send.result() == 2
            with pytest.raises(InvalidOperationException, match="a turn is in flight"):
                second.result()
            with scoped_session(container) as db:
                assert db.scalars(select(Turn.words).order_by(Turn.id)).all() == [
                    WORDS,
                    "Two",
                ]
        finally:
            fake.close()
