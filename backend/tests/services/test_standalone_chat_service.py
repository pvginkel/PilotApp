"""A person's message in Chat, and a chat in an environment's run on the
session seam: the first Send makes the chat, its run, the run's Session and
its first Turn; a later message goes to the open run or makes the next; the
run's environment is started for a person; the controller's outage holds a
turn and never fails it; and what the browsers are told is Chat's own. A
chat's life: anyone's Stop, the close on the timer, the resume, a turn that
cannot start, and the title KubeCoder reports (DB decision 93, assertions
671 to 679, 681, 683; F179.4 to F179.6, F180.1 to F180.4, F182.6, F182.11,
F182.13, F183.2)."""

import json
import re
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
from app.engine.views import utc_time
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
from app.schemas.timeline_work import StopCause
from app.services.chat_close_service import CLOSED, ChatCloseService
from app.services.container import ServiceContainer
from app.services.controller_shapes import ControllerUnreachable, EnvironmentStatus
from app.services.environment_person_start import DELETED, PersonStart
from app.services.environment_pool import EnvironmentPool
from app.services.environment_service import GONE, EnvironmentService
from app.services.environment_store import STORE_REPOSITORY
from app.services.fake_controller_records import FakeControllerProblem, Issue
from app.services.pilot_server import PilotServer, unheld_token_hash
from app.services.relay_service import (
    RESTARTING,
    STOPPED_UNSENT,
    RelayService,
)
from app.services.session_record_service import read_records
from app.services.session_start_held import START_FAILED
from app.services.session_start_service import SessionStartService
from app.services.sse_connection_manager import SSEConnection
from app.services.standalone_chat_read_service import TranscriptPage
from app.services.standalone_chat_service import (
    ChatEnvironment,
    Offer,
    StandaloneChatService,
    _Followed,
    chat_environment,
    prompt_title,
)
from app.services.standalone_chat_title import StandaloneChatTitles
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

CLOSE_AFTER = 3300
"""`chat_close_timeout`, in seconds."""

POD_FAILED = "The environment's pod cannot start"
NO_FOLDER = "cwd /work/Camp does not exist"


class _Chats(ServedFakeController):
    """The fake, keeping each headless create's body and each send's
    message; running `during_settle` once, as a bring-up's wait is answered,
    and `during_create` once, as a headless create is; and refusing each
    create with `refusal` while it is set."""

    def __init__(self, keepalive_seconds: float) -> None:
        super().__init__(keepalive_seconds)
        self.create_bodies: list[dict[str, Any]] = []
        self.sent: list[str] = []
        self.during_settle: Any = None
        self.during_create: Any = None
        self.refusal: FakeControllerProblem | None = None

    def _create_session(self, request: Request, env_id: str) -> Response:
        self.create_bodies.append(request.get_json(silent=True) or {})
        hook, self.during_create = self.during_create, None
        if hook is not None:
            hook()
        if self.refusal is not None:
            raise self.refusal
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
    assert run.environment_id is not None and run.controller_session is not None
    env_id, name = run.environment_id, run.controller_session
    fake.play(
        env_id,
        name,
        [json.dumps({"type": "system", "subtype": "init", "session_id": THREAD})],
    )
    if error:
        fake.finish(env_id, name, "error", "Claude's usage limit hit")
    else:
        fake.finish(env_id, name, "success", "Twice, by the effect.")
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
        services: tuple[SessionStartService, RelayService],
        fake: _Chats,
        chats: StandaloneChatService,
        person: User,
    ) -> None:
        """One held before the update, released while it is unlifted: a
        message sent while it is unlifted is refused (`TestTheStoresUpdate`)."""
        store_environment(session, ENV)
        container.controller_outage().call_unanswered()
        turn = _first(chats, person)
        clear_after_commit_callbacks()
        store_hold(session)
        container.controller_outage().probe_answered()

        services[0].release(LoopHandle("start:held"))
        clear_after_commit_callbacks()

        run = _read(session, turn.session_id)
        assert run.state_code == SessionState.HELD
        hold = session.scalars(
            select(Hold).where(Hold.session_id == run.id, Hold.ended_at.is_(None))
        ).one()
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
        """D333: Claude never saw the message before, so the same person's
        is named again."""
        first = _first(chats, person)
        run = _read(session, first.session_id)
        run.state_code = SessionState.FAILED
        session.get_one(StandaloneChatRun, run.id).closed_at = datetime.now(UTC)
        session.flush()

        turn = chats.send(_chat_of(session, run.id).id, person, "Again")

        assert _read(session, turn.session_id).conversation_id is None
        assert turn.message == "The message, from ada:\nAgain"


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


def _chat_id(db: DbSession, run_id: uuid.UUID) -> uuid.UUID:
    return _chat_of(db, run_id).id


def _closed_at(db: DbSession, run_id: uuid.UUID) -> datetime | None:
    return db.get_one(StandaloneChatRun, run_id, populate_existing=True).closed_at


def _last(db: DbSession, run_id: uuid.UUID) -> Any:
    """The run's last record's payload."""
    return read_records(db, run_id, limit=1, newest_first=True)[0].record.payload


def _running(
    services: tuple[SessionStartService, RelayService],
    chats: StandaloneChatService,
    db: DbSession,
    fake: _Chats,
    person: User,
) -> models.Session:
    """A chat whose second turn runs on its run's headless session, which
    holds `THREAD`."""
    run = _idle(services, chats, db, fake, person)
    chats.send(_chat_id(db, run.id), person, "And the header?")
    clear_after_commit_callbacks()
    run = _read(db, run.id)
    assert run.state_code == SessionState.RUNNING
    return run


@pytest.fixture
def connection(container: ServiceContainer, person: User) -> Iterator[SSEConnection]:
    """An open connection of the person's, which hears Chat's events."""
    manager = container.sse_connection_manager()
    assert person.subject is not None
    opened = manager.on_connect("ada-1", person.subject)
    try:
        yield opened
    finally:
        manager.on_disconnect(opened)


class TestStop:
    """Anyone in the chat ends its turn where it is, whoever sent its
    message (F180.1; DB 672, 675)."""

    def test_a_running_turn_is_interrupted_and_its_run_stays_open(
        self,
        session: DbSession,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        fake: _Chats,
        person: User,
        other: User,
    ) -> None:
        run = _running(services, chats, session, fake, person)
        chat_id = _chat_id(session, run.id)

        chats.stop(chat_id, other)

        assert _told() == [(chat_id, "turn_ended")]
        clear_after_commit_callbacks()
        stopped = _read(session, run.id)
        assert (stopped.state_code, stopped.stopped_by_user_id) == (
            SessionState.STOPPED,
            other.id,
        )
        assert _closed_at(session, run.id) is None
        services[1].interrupt(run.id, LoopHandle(f"interrupt:{run.id}"))
        services[1].relay(run.id, LoopHandle(f"relay:{run.id}"))
        clear_after_commit_callbacks()
        assert _read(session, run.id).turn_ended_at is not None
        assert _chat_of(session, run.id).conversation_id == THREAD
        assert _closed_at(session, run.id) is None

        turn = chats.send(chat_id, person, "Go on.")

        assert turn.session_id == run.id
        assert turn.seq == 3

    def test_a_controller_that_does_not_answer_lets_the_turn_run_out(
        self,
        session: DbSession,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        fake: _Chats,
        person: User,
    ) -> None:
        run = _running(services, chats, session, fake, person)
        assert run.controller_session is not None
        chats.stop(_chat_id(session, run.id), person)
        clear_after_commit_callbacks()
        fake.outage()

        services[1].interrupt(run.id, LoopHandle(f"interrupt:{run.id}"))

        fake.outage(on=False)
        assert fake.session(ENV, run.controller_session).status == "busy"
        fake.finish(ENV, run.controller_session, "success", "The header too.")
        services[1].relay(run.id, LoopHandle(f"relay:{run.id}"))
        ended = _read(session, run.id)
        assert (ended.state_code, ended.turn_ended_at is not None) == (
            SessionState.STOPPED,
            True,
        )
        assert _closed_at(session, run.id) is None

    def test_a_held_start_ends_unsent_and_closes_its_run(
        self,
        session: DbSession,
        container: ServiceContainer,
        chats: StandaloneChatService,
        person: User,
    ) -> None:
        """DB 675: a Stop before the run's Session came up closes the run at
        its stopped Turn's end; the chat then reads stopped."""
        container.controller_outage().call_unanswered()
        turn = _first(chats, person)
        chat_id = _chat_id(session, turn.session_id)
        clear_after_commit_callbacks()

        chats.stop(chat_id, person)

        run = _read(session, turn.session_id)
        assert run.state_code == SessionState.STOPPED
        assert session.get_one(Turn, turn.id).ended_at == run.turn_ended_at
        assert _closed_at(session, run.id) == run.turn_ended_at
        assert _last(session, run.id) == {"type": STOPPED_UNSENT}
        assert (
            session.scalars(
                select(Hold).where(Hold.session_id == run.id, Hold.ended_at.is_(None))
            ).all()
            == []
        )
        assert _told() == [(chat_id, "turn_ended"), (chat_id, "closed")]

    def test_one_stopped_while_its_environment_starts_closes_as_the_start_goes_on(
        self,
        session: DbSession,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        fake: _Chats,
        person: User,
        other: User,
    ) -> None:
        turn = _first(chats, person)
        chat_id = _chat_id(session, turn.session_id)
        clear_after_commit_callbacks()
        fake.during_settle = lambda: chats.stop(chat_id, other)

        run = _up(services, session, turn.session_id)

        assert (run.state_code, run.controller_session) == (SessionState.STOPPED, None)
        assert _closed_at(session, run.id) == run.turn_ended_at
        assert fake.environment(ENV).status == "running"
        assert (fake.create_bodies, fake.sent) == ([], [])

    def test_one_stopped_while_its_session_is_created_closes_and_records_none(
        self,
        session: DbSession,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        fake: _Chats,
        person: User,
    ) -> None:
        """The session the create made is left to the controller's reaper."""
        turn = _first(chats, person)
        chat_id = _chat_id(session, turn.session_id)
        clear_after_commit_callbacks()
        fake.during_create = lambda: chats.stop(chat_id, person)

        run = _up(services, session, turn.session_id)

        assert (run.state_code, run.controller_session) == (SessionState.STOPPED, None)
        assert _closed_at(session, run.id) == run.turn_ended_at
        assert fake.sent == []

    def test_the_next_message_after_one_starts_afresh(
        self,
        session: DbSession,
        container: ServiceContainer,
        chats: StandaloneChatService,
        person: User,
    ) -> None:
        container.controller_outage().call_unanswered()
        first = _first(chats, person)
        chat_id = _chat_id(session, first.session_id)
        chats.stop(chat_id, person)
        container.controller_outage().probe_answered()
        clear_after_commit_callbacks()

        turn = chats.send(chat_id, person, "Again")

        run = _read(session, turn.session_id)
        assert run.id != first.session_id
        assert (run.state_code, run.conversation_id) == (SessionState.STARTING, None)

    def test_one_after_its_session_came_up_leaves_its_run_open(
        self,
        session: DbSession,
        container: ServiceContainer,
        chats: StandaloneChatService,
        person: User,
    ) -> None:
        """A start held after its create, its send unanswered, came up."""
        container.controller_outage().call_unanswered()
        turn = _first(chats, person)
        run = _read(session, turn.session_id)
        run.controller_session = "claude-1"
        session.flush()

        chats.stop(_chat_id(session, run.id), person)

        assert _read(session, run.id).state_code == SessionState.STOPPED
        assert _closed_at(session, run.id) is None

    @pytest.mark.parametrize("closed", [False, True])
    def test_with_no_turn_in_flight_it_is_refused_and_changes_nothing(
        self,
        session: DbSession,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        fake: _Chats,
        person: User,
        closed: bool,
    ) -> None:
        run = _idle(services, chats, session, fake, person)
        if closed:
            session.get_one(StandaloneChatRun, run.id).closed_at = datetime.now(UTC)
            session.flush()

        with pytest.raises(
            InvalidOperationException,
            match="Cannot stop Claude's answer because no turn is in flight",
        ):
            chats.stop(_chat_id(session, run.id), person)

        assert _read(session, run.id).state_code == SessionState.IDLE
        assert _told() == []

    def test_a_turn_stopped_already_and_still_ending_is_refused(
        self,
        session: DbSession,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        fake: _Chats,
        person: User,
        other: User,
    ) -> None:
        run = _running(services, chats, session, fake, person)
        chat_id = _chat_id(session, run.id)
        chats.stop(chat_id, person)
        clear_after_commit_callbacks()

        with pytest.raises(
            InvalidOperationException,
            match="Cannot stop Claude's answer because it was stopped already",
        ):
            chats.stop(chat_id, other)

        assert _read(session, run.id).stopped_by_user_id == person.id

    def test_no_chat_has_the_id(
        self, chats: StandaloneChatService, person: User
    ) -> None:
        with pytest.raises(RecordNotFoundException):
            chats.stop(uuid.uuid4(), person)


@pytest.fixture
def closes(container: ServiceContainer, supervise: Supervise) -> ChatCloseService:
    """The close timer, `chat_close_timeout` `CLOSE_AFTER`."""
    supervisor, _ = supervise(container)
    return ChatCloseService(
        container=container,
        supervisor=supervisor,
        session_streams=container.session_stream_service(),
        close_after_seconds=CLOSE_AFTER,
    )


def _due(db: DbSession, run: models.Session) -> None:
    """The run's last turn ended past the timeout."""
    run.turn_ended_at = datetime.now(UTC) - timedelta(seconds=CLOSE_AFTER + 60)
    db.flush()


class TestTheClose:
    """The close timer closes an open run `chat_close_timeout` after its last
    turn's end, ending its controller session, and the chat keeps everything
    else (F180.2; DB 675)."""

    def test_an_idle_run_past_the_timeout_closes_its_session_ended(
        self,
        session: DbSession,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        closes: ChatCloseService,
        fake: _Chats,
        person: User,
    ) -> None:
        run = _idle(services, chats, session, fake, person)
        chat_id = _chat_id(session, run.id)
        _due(session, run)
        clear_after_commit_callbacks()

        closes.run_close_timer(session)

        closed = _read(session, run.id)
        assert closed.state_code == SessionState.ENDED
        assert _closed_at(session, run.id) == closed.ended_at
        assert _last(session, run.id) == {"type": CLOSED, "cause": "timeout"}
        assert fake.sessions(ENV) == []
        chat = _chat_of(session, run.id)
        assert (chat.environment_id, chat.cwd, chat.conversation_id) == (
            ENV,
            CWD,
            THREAD,
        )
        assert (chat.model_code, chat.reasoning_effort_code) == (
            ModelFamily.OPUS,
            ReasoningEffort.XHIGH,
        )
        assert _told() == [(chat_id, "closed")]

    def test_a_run_short_of_the_timeout_or_with_a_turn_in_flight_stays_open(
        self,
        session: DbSession,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        closes: ChatCloseService,
        fake: _Chats,
        person: User,
    ) -> None:
        idle = _idle(services, chats, session, fake, person)
        running = _running(services, chats, session, fake, person)
        _due(session, running)

        closes.run_close_timer(session)

        assert _closed_at(session, idle.id) is None
        assert _read(session, running.id).state_code == SessionState.RUNNING

    def test_a_controller_that_does_not_answer_leaves_it_open_for_the_next_round(
        self,
        session: DbSession,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        closes: ChatCloseService,
        fake: _Chats,
        person: User,
    ) -> None:
        run = _idle(services, chats, session, fake, person)
        _due(session, run)
        fake.outage()

        with pytest.raises(ControllerUnreachable):
            closes.run_close_timer(session)

        assert _closed_at(session, run.id) is None
        fake.outage(on=False)
        closes.run_close_timer(session)
        assert _closed_at(session, run.id) is not None


class TestACloseOnDemand:
    """A chat's open run closed now as the close timer closes it, for the
    dev stage's checks (F180.2; DB 675)."""

    def test_an_idle_run_closes_as_the_timer_closes_it(
        self,
        session: DbSession,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        fake: _Chats,
        person: User,
    ) -> None:
        run = _idle(services, chats, session, fake, person)
        chat_id = _chat_id(session, run.id)

        chats.close(chat_id)

        closed = _read(session, run.id)
        assert closed.state_code == SessionState.ENDED
        assert _closed_at(session, run.id) == closed.ended_at
        assert _last(session, run.id) == {"type": CLOSED, "cause": "timeout"}
        assert fake.sessions(ENV) == []
        chat = _chat_of(session, run.id)
        assert (chat.environment_id, chat.cwd, chat.conversation_id) == (
            ENV,
            CWD,
            THREAD,
        )
        assert _told() == [(chat_id, "closed")]

    def test_its_next_message_resumes_it_in_a_run_its_views_take_first(
        self,
        session: DbSession,
        container: ServiceContainer,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        fake: _Chats,
        person: User,
    ) -> None:
        """F180.3, F182.10: the chat's open views take the new run before the
        browsers hear of the turn that began it."""
        run = _idle(services, chats, session, fake, person)
        chat_id = _chat_id(session, run.id)
        chats.close(chat_id)
        clear_after_commit_callbacks()

        turn = chats.send(chat_id, person, "And the header?")

        assert turn.session_id != run.id
        assert _read(session, turn.session_id).conversation_id == THREAD
        callbacks = list(after_commit_module._callbacks.get())
        assert callbacks.index(
            _Followed(container, chat_id, turn.session_id)
        ) < callbacks.index(_Told(container, chat_id, "turn_began"))

    def test_one_with_a_turn_in_flight_is_refused(
        self,
        session: DbSession,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        fake: _Chats,
        person: User,
    ) -> None:
        running = _running(services, chats, session, fake, person)

        with pytest.raises(
            InvalidOperationException,
            match="^Cannot close the chat because a turn is in flight$",
        ):
            chats.close(_chat_id(session, running.id))

        assert _closed_at(session, running.id) is None
        assert _read(session, running.id).state_code == SessionState.RUNNING

    def test_a_stopped_chat_is_refused(
        self,
        session: DbSession,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        fake: _Chats,
        person: User,
    ) -> None:
        run = _idle(services, chats, session, fake, person)
        chat_id = _chat_id(session, run.id)
        chats.close(chat_id)

        with pytest.raises(
            InvalidOperationException,
            match="^Cannot close the chat because it is stopped$",
        ):
            chats.close(chat_id)

    def test_a_controller_that_does_not_answer_leaves_it_open(
        self,
        session: DbSession,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        fake: _Chats,
        person: User,
    ) -> None:
        run = _idle(services, chats, session, fake, person)
        fake.outage()

        with pytest.raises(ControllerUnreachable):
            chats.close(_chat_id(session, run.id))

        assert _closed_at(session, run.id) is None

    def test_no_chat_has_the_id(self, chats: StandaloneChatService) -> None:
        with pytest.raises(RecordNotFoundException):
            chats.close(uuid.uuid4())


class TestTheOffer:
    def test_it_offers_the_two_lists_in_order_and_the_brains_defaults(
        self, chats: StandaloneChatService
    ) -> None:
        """F178.6, F181.5; ruling D1."""
        offer = chats.offer()

        assert offer == Offer(
            [ModelFamily.SONNET, ModelFamily.OPUS, ModelFamily.FABLE],
            [
                ReasoningEffort.LOW,
                ReasoningEffort.MEDIUM,
                ReasoningEffort.HIGH,
                ReasoningEffort.XHIGH,
                ReasoningEffort.MAX,
            ],
            "opus",
            "xhigh",
        )


class TestTheResume:
    """After a close, the next message, whoever sends it, makes a new run
    that resumes the chat's conversation in its environment and folder, on
    its model and effort (F180.3; DB 673)."""

    def test_the_next_message_resumes_the_conversation_in_a_new_run(
        self,
        session: DbSession,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        closes: ChatCloseService,
        fake: _Chats,
        person: User,
        other: User,
    ) -> None:
        first = _idle(services, chats, session, fake, person)
        _due(session, first)
        closes.run_close_timer(session)
        fake.create_bodies.clear()

        turn = chats.send(_chat_id(session, first.id), other, "Picking this up.")
        clear_after_commit_callbacks()
        run = _up(services, session, turn.session_id)

        assert run.id != first.id
        assert run.state_code == SessionState.RUNNING
        assert fake.create_bodies == [
            {
                "cwd": CWD,
                "resume": THREAD,
                "model": "opus",
                "reasoningEffort": "xhigh",
            }
        ]
        assert fake.sent == [turn.message]

    def test_a_resume_the_controller_refuses_fails_with_its_reason_and_no_fresh_one(
        self,
        session: DbSession,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        closes: ChatCloseService,
        fake: _Chats,
        person: User,
    ) -> None:
        first = _idle(services, chats, session, fake, person)
        _due(session, first)
        closes.run_close_timer(session)
        fake.create_bodies.clear()
        fake.refusal = FakeControllerProblem(422, "validation-error", NO_FOLDER)

        turn = chats.send(_chat_id(session, first.id), person, "Back again.")
        clear_after_commit_callbacks()
        run = _up(services, session, turn.session_id)

        assert run.state_code == SessionState.FAILED
        error = session.get_one(Turn, turn.id).error
        assert error is not None and NO_FOLDER in error
        assert _closed_at(session, run.id) is not None
        assert [body.get("resume") for body in fake.create_bodies] == [THREAD]

    def test_the_transcript_stands_the_resume_and_the_close_before_it(
        self,
        session: DbSession,
        container: ServiceContainer,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        closes: ChatCloseService,
        fake: _Chats,
        person: User,
        other: User,
    ) -> None:
        """F180.2, F180.3: the Resumed divider under the message, and the
        Stopped divider, the close's `closed` record, after the run before."""
        first = _idle(services, chats, session, fake, person)
        chat_id = _closed_on_the_timer(session, closes, first)

        turn = chats.send(chat_id, other, "Picking this up.")
        clear_after_commit_callbacks()
        _up(services, session, turn.session_id)

        page = _transcript(container, chat_id)
        assert [(each.id, each.resumes) for each in page.runs] == [
            (first.id, False),
            (turn.session_id, True),
        ]
        assert _dividers(page) == [first.id]

    @pytest.mark.parametrize("ending", ["refused", "stopped"])
    def test_a_resume_closed_before_it_came_up_stands_no_divider(
        self,
        session: DbSession,
        container: ServiceContainer,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        closes: ChatCloseService,
        fake: _Chats,
        person: User,
        ending: str,
    ) -> None:
        """F180.1, F180.4: a resume whose start failed, or that a Stop ended
        before its session came up, ends in its Turn, with no Resumed divider
        over it and no Stopped divider after it."""
        first = _idle(services, chats, session, fake, person)
        chat_id = _closed_on_the_timer(session, closes, first)
        if ending == "refused":
            fake.refusal = FakeControllerProblem(422, "validation-error", NO_FOLDER)
        else:
            fake.during_create = lambda: chats.stop(chat_id, person)

        turn = chats.send(chat_id, person, "Back again.")
        clear_after_commit_callbacks()
        run = _up(services, session, turn.session_id)

        assert (run.conversation_id, _closed_at(session, run.id) is not None) == (
            THREAD,
            True,
        )
        page = _transcript(container, chat_id)
        assert [(each.id, each.resumes) for each in page.runs] == [
            (first.id, False),
            (turn.session_id, False),
        ]
        assert _dividers(page) == [first.id]


def _closed_on_the_timer(
    db: DbSession, closes: ChatCloseService, run: models.Session
) -> uuid.UUID:
    """The run closed by the timer, its Session made an hour back, and its
    chat's id: the test's one transaction gives every Session it makes the
    same `created_at`, where each run's is its own transaction's."""
    run.created_at -= timedelta(hours=1)
    _due(db, run)
    closes.run_close_timer(db)
    return _chat_id(db, run.id)


def _transcript(container: ServiceContainer, chat_id: uuid.UUID) -> TranscriptPage:
    """Every run of the chat and every record of them."""
    return container.standalone_chat_read_service().transcript(chat_id, None, 0, 1000)


def _dividers(page: TranscriptPage) -> list[uuid.UUID]:
    """The runs whose close's `closed` record the page holds: the Stopped
    divider, which the face draws from it as a project chat's."""
    return [
        run_id
        for run_id, stored in page.records
        if stored.record.kind_code is RecordKind.SERVER
        and stored.record.payload.get("type") == CLOSED
    ]


class TestATurnThatCannotStart:
    """It ends at once as a failed Turn with its reason and closes its run;
    the message stays, and the next one tries again from the start (F180.4;
    DB 675)."""

    def test_an_environment_whose_start_fails_fails_it_with_the_reason(
        self,
        session: DbSession,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        fake: _Chats,
        person: User,
    ) -> None:
        """F183.4: an environment that settles in error, the title of its
        newest error issue. A new chat whose first start fails is made."""
        fake.settle_starts(ENV, "error", Issue(severity="error", title=POD_FAILED))
        turn = _first(chats, person)
        chat_id = _chat_id(session, turn.session_id)
        clear_after_commit_callbacks()

        run = _up(services, session, turn.session_id)

        failed = session.get_one(Turn, turn.id)
        assert run.state_code == SessionState.FAILED
        assert failed.error is not None and POD_FAILED in failed.error
        assert (failed.words, failed.ended_at) == (WORDS, run.turn_ended_at)
        assert _closed_at(session, run.id) == failed.ended_at
        assert _last(session, run.id)["type"] == START_FAILED
        assert session.get(StandaloneChat, chat_id) is not None

    def test_a_create_kubecoder_refuses_fails_it_with_kubecoders_reason(
        self,
        session: DbSession,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        fake: _Chats,
        person: User,
        connection: SSEConnection,
    ) -> None:
        """A folder no longer in the environment among them, with no repair."""
        fake.refusal = FakeControllerProblem(422, "validation-error", NO_FOLDER)
        turn = _first(chats, person)
        chat_id = _chat_id(session, turn.session_id)
        clear_after_commit_callbacks()
        _changes(connection)

        run = _up(services, session, turn.session_id)

        error = session.get_one(Turn, turn.id).error
        assert error is not None and NO_FOLDER in error
        assert _closed_at(session, run.id) is not None
        assert len(fake.create_bodies) == 1
        assert _changes(connection) == [
            (str(chat_id), "turn_ended"),
            (str(chat_id), "closed"),
        ]

    def test_the_next_message_tries_again_from_the_start(
        self,
        session: DbSession,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        fake: _Chats,
        person: User,
    ) -> None:
        fake.refusal = FakeControllerProblem(422, "validation-error", NO_FOLDER)
        first = _first(chats, person)
        clear_after_commit_callbacks()
        _up(services, session, first.session_id)
        fake.refusal = None

        turn = chats.send(_chat_id(session, first.session_id), person, "Again")
        clear_after_commit_callbacks()
        run = _up(services, session, turn.session_id)

        assert run.id != first.session_id
        assert (run.state_code, run.conversation_id) == (SessionState.RUNNING, None)
        assert fake.create_bodies[-1] == {
            "cwd": CWD,
            "model": "opus",
            "reasoningEffort": "xhigh",
        }

    def test_the_controllers_outage_holds_it_and_closes_nothing(
        self,
        session: DbSession,
        container: ServiceContainer,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        fake: _Chats,
        person: User,
    ) -> None:
        turn = _first(chats, person)
        clear_after_commit_callbacks()
        fake.during_settle = fake.outage

        run = _up(services, session, turn.session_id)

        assert run.state_code == SessionState.HELD
        assert _closed_at(session, run.id) is None
        assert session.get_one(Turn, turn.id).error is None


@pytest.fixture
def titles(container: ServiceContainer, supervise: Supervise) -> StandaloneChatTitles:
    supervisor, _ = supervise(container)
    return StandaloneChatTitles(container=container, supervisor=supervisor)


def _title(titles: StandaloneChatTitles, db: DbSession, chat_id: uuid.UUID) -> str:
    """The chat's title once its read has run, as its loop runs it."""
    titles.read(chat_id, LoopHandle(f"chat-title:{chat_id}"))
    return db.get_one(StandaloneChat, chat_id, populate_existing=True).title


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
        assert _changes(connection) == [(str(chat_id), "titled")]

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


class TestATimerCloseMeetingAMessage:
    def test_a_message_that_waited_on_a_run_the_timer_closed_makes_the_next_run(
        self, committed_app: Flask, supervise: Supervise
    ) -> None:
        """The timer takes no chat's row: the message reads the run anew under
        its Session's lock."""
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
                run_id = (
                    _chats(container, services)
                    .first_send(ada, WORDS, ENV, CWD)
                    .session_id
                )
            services[0].run(run_id, LoopHandle(f"start:{run_id}"))
            with scoped_session(container) as db:
                run = db.get_one(models.Session, run_id)
                assert run.controller_session is not None
                fake.finish(ENV, run.controller_session, "success", "Done.")
            services[1].relay(run_id, LoopHandle(f"relay:{run_id}"))
            with scoped_session(container) as db:
                chat_id = _chat_id(db, run_id)
            locked, proceed = threading.Event(), threading.Event()

            def close() -> None:
                with scoped_session(container) as db:
                    container.session_record_service().lock_session(run_id)
                    db.get_one(StandaloneChatRun, run_id).closed_at = datetime.now(UTC)
                    locked.set()
                    assert proceed.wait(WAIT_SECONDS)

            def send() -> uuid.UUID:
                with scoped_session(container) as db:
                    return (
                        _chats(container, services)
                        .send(chat_id, db.get_one(User, ada_id), "Two")
                        .session_id
                    )

            closing = in_thread(close)
            assert locked.wait(WAIT_SECONDS)
            sending = in_thread(send)
            wait_until(lambda: lock_waits(container) == 1, "the message waiting")
            proceed.set()
            closing.result()

            assert sending.result() != run_id
        finally:
            fake.close()


STORE_ROOT = "/work/PilotProjects"
"""The store repo's root, a Pilot chat's cwd."""

ASKED = "Which projects waited on me longest this week?"

PILOT_CHAT_READS_ONLY = (
    "You read only — no `pilot-store`, nothing under `/work` you can write. Answer"
    " from the tree, the records and the fleet tools; what you would change, say so"
    " and name where it is done, the project's chat or the person."
)
"""The line that a Pilot chat reads only, as PilotProjects' chat skill reads
it (`tests/test_map.py` `PILOT_CHAT_READS_ONLY`)."""


def _in_the_fleet(fake: _Chats, env_id: str, status: EnvironmentStatus) -> None:
    """A store in the fleet, `status`, its repo's root on its tree."""
    fake.add_environment(
        env_id, name="PilotProjects", repo=STORE_REPOSITORY, status=status, exempt=True
    )
    fake.put_file(env_id, f"{STORE_ROOT}/CLAUDE.md", b"# Pilot\n")


@pytest.fixture
def the_store(store: Environment, fake: _Chats) -> Environment:
    """The store the record names, stopped in the fleet."""
    _in_the_fleet(fake, store.id, "stopped")
    return store


def _to_pilot(
    chats: StandaloneChatService, person: User, words: str = ASKED, **picked: Any
) -> Turn:
    return chats.first_send_to_pilot(person, words, **picked)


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


ENV_2 = "example-camp-4d5e6f"
ENV_3 = "example-camp-7a8b9c"
"""Two more environments of the chat's repository."""


def _relayed(
    services: tuple[SessionStartService, RelayService], db: DbSession, run_id: uuid.UUID
) -> models.Session:
    """The run's relay run, as its loop calls it."""
    services[1].relay(run_id, LoopHandle(f"relay:{run_id}"))
    return _read(db, run_id)


def _latest_turn(db: DbSession, run_id: uuid.UUID) -> Turn:
    return db.scalars(
        select(Turn)
        .where(Turn.session_id == run_id)
        .order_by(Turn.seq.desc())
        .limit(1)
        .execution_options(populate_existing=True)
    ).one()


def _gone(
    services: tuple[SessionStartService, RelayService],
    chats: StandaloneChatService,
    db: DbSession,
    container: ServiceContainer,
    fake: _Chats,
    person: User,
) -> uuid.UUID:
    """A chat whose environment is gone, its first run come up there and
    closed at the fleet stream's report; and `ENV_2`, stopped, of its
    repository. Its id."""
    run = _idle(services, chats, db, fake, person)
    fake.remove_environment(ENV)
    db.get_one(Environment, ENV).last_state = GONE
    db.flush()
    container.session_uses().of(run).environment_stopped(
        db, run, StopCause.ENVIRONMENT_GONE, datetime.now(UTC), None
    )
    clear_after_commit_callbacks()
    fake.add_environment(ENV_2, name="Camp-2", repo=REPO, status="stopped")
    return _chat_id(db, run.id)


class TestItsEnvironmentStopped:
    """What happens to a chat's environment reaches the chat (F183.9; DB
    675): stopped, a turn in flight ends where it is and the run closes then;
    deleted, that turn fails, "It was deleted", and the chat stays bound to
    it; restarted, the turn carries on in a new session."""

    def test_under_a_turn_it_ends_the_turn_where_it_is_and_closes_the_run(
        self,
        session: DbSession,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        fake: _Chats,
        person: User,
        connection: SSEConnection,
    ) -> None:
        run = _running(services, chats, session, fake, person)
        chat_id = _chat_id(session, run.id)
        _changes(connection)
        fake.set_status(ENV, "stopped")

        run = _relayed(services, session, run.id)

        turn = _latest_turn(session, run.id)
        assert (run.state_code, run.stopped_by_user_id) == (SessionState.STOPPED, None)
        assert turn.ended_at is not None and turn.error is None
        assert _closed_at(session, run.id) == turn.ended_at
        assert _last(session, run.id) == {
            "type": CLOSED,
            "cause": "environment_stopped",
        }
        assert _changes(connection) == [
            (str(chat_id), "turn_ended"),
            (str(chat_id), "closed"),
        ]

    def test_its_next_message_starts_the_environment_and_resumes_the_chat(
        self,
        session: DbSession,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        fake: _Chats,
        person: User,
    ) -> None:
        run = _running(services, chats, session, fake, person)
        fake.set_status(ENV, "stopped")
        _relayed(services, session, run.id)
        clear_after_commit_callbacks()

        turn = chats.send(_chat_id(session, run.id), person, "Again")
        clear_after_commit_callbacks()
        resumed = _up(services, session, turn.session_id)

        assert resumed.id != run.id
        assert resumed.state_code == SessionState.RUNNING
        assert fake.environment(ENV).status == "running"
        assert fake.create_bodies[-1]["resume"] == THREAD

    def test_one_a_person_stopped_closes_at_that_turns_end(
        self,
        session: DbSession,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        fake: _Chats,
        person: User,
    ) -> None:
        run = _running(services, chats, session, fake, person)
        chats.stop(_chat_id(session, run.id), person)
        clear_after_commit_callbacks()
        fake.set_status(ENV, "stopped")

        run = _relayed(services, session, run.id)

        turn = _latest_turn(session, run.id)
        assert run.state_code == SessionState.STOPPED
        assert run.stopped_by_user_id == person.id
        assert _closed_at(session, run.id) == turn.ended_at
        assert _last(session, run.id)["cause"] == "environment_stopped"

    def test_deleted_under_a_turn_it_fails_the_turn_and_the_chat_stays_bound(
        self,
        session: DbSession,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        fake: _Chats,
        person: User,
    ) -> None:
        """F183.4: "It was deleted"; DB 670."""
        run = _running(services, chats, session, fake, person)
        fake.remove_environment(ENV)

        run = _relayed(services, session, run.id)

        turn = _latest_turn(session, run.id)
        assert turn.error == DELETED
        assert _closed_at(session, run.id) == turn.ended_at
        assert _last(session, run.id)["cause"] == "environment_stopped"
        assert _chat_of(session, run.id).environment_id == ENV

    def test_restarted_under_a_turn_it_carries_on_in_a_new_session_and_stays_open(
        self,
        session: DbSession,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        fake: _Chats,
        person: User,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """As a project chat's does (F71; DB 675)."""
        run = _running(services, chats, session, fake, person)
        fake.restart(ENV)
        fake.during_settle = lambda: fake.set_status(ENV, "running")
        handle = LoopHandle(f"relay:{run.id}")
        resume = services[1]._resume

        def resume_once(*args: Any) -> None:
            resume(*args)
            handle._request_stop()

        monkeypatch.setattr(services[1], "_resume", resume_once)

        services[1].relay(run.id, handle)

        run = _read(session, run.id)
        restarting = [
            stored.record.payload
            for stored in read_records(
                session, run.id, kind=RecordKind.SERVER, limit=50
            )
            if stored.record.payload["type"] == RESTARTING
        ]
        assert restarting == [
            {"type": RESTARTING, "text": f"{ENV_NAME} is restarting…"}
        ]
        assert run.state_code == SessionState.RUNNING
        assert _closed_at(session, run.id) is None
        # Its controller session created anew on the chat's conversation, its
        # Turn carried on there by the relay's next run.
        assert fake.create_bodies[-1]["resume"] == THREAD
        assert run.controller_session is not None
        assert _latest_turn(session, run.id).ended_at is None


class TestThePick:
    """A pick binds a chat whose environment is gone to another environment
    of its repository, in its own folder, for everyone; any other is refused
    (F180.5; DB 663, 670, 674)."""

    def test_it_binds_the_chat_there_in_its_own_folder_and_tells_it(
        self,
        session: DbSession,
        container: ServiceContainer,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        fake: _Chats,
        person: User,
        connection: SSEConnection,
    ) -> None:
        chat_id = _gone(services, chats, session, container, fake, person)
        _changes(connection)

        chat = chats.bind(chat_id, ENV_2)
        run_after_commit_callbacks()

        assert (chat.environment_id, chat.cwd) == (ENV_2, CWD)
        assert _changes(connection) == [(str(chat_id), "bound")]

    def test_the_next_message_resumes_the_conversation_there(
        self,
        session: DbSession,
        container: ServiceContainer,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        fake: _Chats,
        person: User,
    ) -> None:
        chat_id = _gone(services, chats, session, container, fake, person)
        chats.bind(chat_id, ENV_2)

        turn = chats.send(chat_id, person, "And now?")
        clear_after_commit_callbacks()
        run = _up(services, session, turn.session_id)

        assert (run.environment_id, run.state_code) == (ENV_2, SessionState.RUNNING)
        assert fake.create_bodies[-1] == {
            "cwd": CWD,
            "model": "opus",
            "reasoningEffort": "xhigh",
            "resume": THREAD,
        }

    def test_a_chat_whose_environment_is_not_gone_is_refused(
        self,
        session: DbSession,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        fake: _Chats,
        person: User,
    ) -> None:
        """A stopped environment is not gone."""
        run = _idle(services, chats, session, fake, person)
        fake.add_environment(ENV_2, repo=REPO)

        with pytest.raises(InvalidOperationException) as refused:
            chats.bind(_chat_id(session, run.id), ENV_2)

        assert refused.value.message == (
            "Cannot pick an environment because its environment is not gone"
        )
        assert _chat_of(session, run.id).environment_id == ENV

    def test_a_chat_still_running_is_refused(
        self,
        session: DbSession,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        fake: _Chats,
        person: User,
    ) -> None:
        """Its run's Session stays in its environment (DB 674): the report
        of the environment gone has not closed it yet."""
        run = _idle(services, chats, session, fake, person)
        session.get_one(Environment, ENV).last_state = GONE
        fake.add_environment(ENV_2, repo=REPO)

        with pytest.raises(InvalidOperationException) as refused:
            chats.bind(_chat_id(session, run.id), ENV_2)

        assert refused.value.message == (
            "Cannot pick an environment because it is still running"
        )

    def test_an_environment_of_another_repository_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        fake: _Chats,
        person: User,
    ) -> None:
        chat_id = _gone(services, chats, session, container, fake, person)
        fake.add_environment(ENV_3, name="Other-1", repo="example/Other")

        with pytest.raises(InvalidOperationException) as refused:
            chats.bind(chat_id, ENV_3)

        assert refused.value.message == (
            "Cannot pick an environment because Other-1 is not of the chat's repository"
        )
        assert session.get_one(StandaloneChat, chat_id).environment_id == ENV

    def test_an_environment_deleting_or_gone_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        fake: _Chats,
        person: User,
    ) -> None:
        chat_id = _gone(services, chats, session, container, fake, person)
        chats.environment_service.ensure_environment(session, ENV_2)
        session.get_one(Environment, ENV_2).last_state = GONE

        with pytest.raises(InvalidOperationException) as refused:
            chats.bind(chat_id, ENV_2)

        assert refused.value.message == (
            "Cannot pick an environment because Camp-2 is gone"
        )

    def test_one_the_controller_does_not_have_is_not_found(
        self,
        session: DbSession,
        container: ServiceContainer,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        fake: _Chats,
        person: User,
    ) -> None:
        chat_id = _gone(services, chats, session, container, fake, person)

        with pytest.raises(RecordNotFoundException):
            chats.bind(chat_id, "example-nowhere-000000")
        with pytest.raises(RecordNotFoundException):
            chats.bind(uuid.uuid4(), ENV_2)

    def test_a_pilot_chat_has_no_binding(
        self,
        session: DbSession,
        chats: StandaloneChatService,
        the_store: Environment,
        person: User,
    ) -> None:
        turn = _to_pilot(chats, person)

        with pytest.raises(InvalidOperationException) as refused:
            chats.bind(_chat_id(session, turn.session_id), ENV)

        assert refused.value.message == (
            "Cannot pick an environment because a chat with Pilot is bound to no "
            "environment"
        )
        assert chat_environment(session, _chat_of(session, turn.session_id)) is None


class TestTheBindBack:
    """A run whose start fails for its folder missing from the environment a
    pick bound its chat to binds the chat back, in that transaction, to the
    environment it ran in before (DB 676; F180.5)."""

    def test_its_chat_is_back_on_its_gone_environment_and_told(
        self,
        session: DbSession,
        container: ServiceContainer,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        fake: _Chats,
        person: User,
        connection: SSEConnection,
    ) -> None:
        chat_id = _gone(services, chats, session, container, fake, person)
        chats.bind(chat_id, ENV_2)
        turn = chats.send(chat_id, person, "And now?")
        clear_after_commit_callbacks()
        _changes(connection)
        fake.refusal = FakeControllerProblem(422, "validation-error", NO_FOLDER)

        run = _up(services, session, turn.session_id)

        error = session.get_one(Turn, turn.id).error
        assert error is not None and NO_FOLDER in error
        assert _closed_at(session, run.id) is not None
        assert run.environment_id == ENV_2
        assert session.get_one(StandaloneChat, chat_id).environment_id == ENV
        assert _changes(connection) == [
            (str(chat_id), "turn_ended"),
            (str(chat_id), "closed"),
            (str(chat_id), "bound"),
        ]

    def test_each_pick_that_misses_its_folder_is_undone_to_where_it_ran(
        self,
        session: DbSession,
        container: ServiceContainer,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        fake: _Chats,
        person: User,
    ) -> None:
        """A run that failed at its start ran nowhere: a second pick that
        misses its folder binds the chat back to its gone environment, never
        to the first pick's."""
        chat_id = _gone(services, chats, session, container, fake, person)
        fake.add_environment(ENV_3, repo=REPO)
        fake.refusal = FakeControllerProblem(422, "validation-error", NO_FOLDER)
        for picked in (ENV_2, ENV_3):
            chats.bind(chat_id, picked)
            turn = chats.send(chat_id, person, "And now?")
            clear_after_commit_callbacks()
            _up(services, session, turn.session_id)

            assert session.get_one(StandaloneChat, chat_id).environment_id == ENV

    def test_a_start_failing_otherwise_keeps_the_pick(
        self,
        session: DbSession,
        container: ServiceContainer,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        fake: _Chats,
        person: User,
    ) -> None:
        chat_id = _gone(services, chats, session, container, fake, person)
        chats.bind(chat_id, ENV_2)
        fake.settle_starts(ENV_2, "error", Issue(severity="error", title=POD_FAILED))
        turn = chats.send(chat_id, person, "And now?")
        clear_after_commit_callbacks()

        _up(services, session, turn.session_id)

        assert session.get_one(StandaloneChat, chat_id).environment_id == ENV_2

    def test_its_folder_missing_where_no_pick_bound_it_binds_nothing(
        self,
        session: DbSession,
        container: ServiceContainer,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        fake: _Chats,
        person: User,
        connection: SSEConnection,
    ) -> None:
        """Its run before ran in the same environment."""
        run = _idle(services, chats, session, fake, person)
        chat_id = _chat_id(session, run.id)
        fake.set_status(ENV, "stopped")
        container.session_uses().of(run).environment_stopped(
            session, run, StopCause.ENVIRONMENT_STOPPED, datetime.now(UTC), None
        )
        turn = chats.send(chat_id, person, "And now?")
        clear_after_commit_callbacks()
        _changes(connection)
        fake.refusal = FakeControllerProblem(422, "validation-error", NO_FOLDER)

        _up(services, session, turn.session_id)

        assert session.get_one(StandaloneChat, chat_id).environment_id == ENV
        assert (str(chat_id), "bound") not in _changes(connection)


class TestItsEnvironmentsName:
    """While its environment exists a chat names it as KubeCoder names it
    now; once it is gone, by its last name, keeping its repository (F182.7)."""

    def test_it_follows_a_rename_and_keeps_the_last_name_once_gone(
        self,
        session: DbSession,
        services: tuple[SessionStartService, RelayService],
        chats: StandaloneChatService,
        fake: _Chats,
        person: User,
    ) -> None:
        run = _idle(services, chats, session, fake, person)
        chat = _chat_of(session, run.id)
        assert chat_environment(session, chat) == ChatEnvironment(
            id=ENV, name=ENV_NAME, repo=REPO, gone=False
        )
        row = session.get_one(Environment, ENV)

        # The fleet consumer writes each report of the environment on its row.
        row.name = "Camp-renamed"
        renamed = chat_environment(session, chat)
        row.last_state = GONE
        gone = chat_environment(session, chat)

        assert renamed is not None and renamed.name == "Camp-renamed"
        assert gone == ChatEnvironment(
            id=ENV, name="Camp-renamed", repo=REPO, gone=True
        )

    def test_one_no_report_reached_is_named_by_its_id(
        self, session: DbSession, person: User
    ) -> None:
        """As a transcript's publication writes it (`reported_columns`)."""
        session.add(Environment(id=ENV, name=ENV, exempt=False))
        chat = StandaloneChat(
            kind_code=StandaloneChatKind.ENVIRONMENT,
            environment_id=ENV,
            cwd=CWD,
            model_code=ModelFamily.OPUS,
            reasoning_effort_code=ReasoningEffort.XHIGH,
            title=WORDS,
            last_message_at=datetime.now(UTC),
        )
        session.add(chat)
        session.flush()

        named = chat_environment(session, chat)

        assert named is not None and (named.name, named.gone) == (ENV, False)
