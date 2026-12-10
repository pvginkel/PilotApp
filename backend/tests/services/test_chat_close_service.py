"""A project chat's close: at Finish and Reopen, the close's record kept last
when a turn of the chat still runs, and on the close timer's tick (F130,
F130.1, F130.2, F5.5; DB decision 57; design 2 §13; V05, V28); a
conversation's, as a chat's (F150.12; DB 334); and any use's the timer
closes, through its answers (design 7 decision 3)."""

import threading
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from flask import Flask
from sqlalchemy import ColumnElement, select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.database import scoped_session
from app.engine.bus import EngineEvent, ProjectChanged, TreeHashMoved
from app.engine.views import utc_time
from app.models import Chat, Conversation, Environment, Project, Turn, User
from app.models.reference import (
    ChatKind,
    CloseCause,
    ProjectState,
    RecordKind,
    SessionState,
    TurnCause,
    UserKind,
)
from app.services.chat_close_service import CLOSED, ChatCloseService
from app.services.container import ServiceContainer
from app.services.controller_client import (
    ControllerClient,
    ControllerUnreachable,
    HeadlessCreateRequest,
)
from app.services.session_record_service import SessionRecordService, read_records
from app.utils.after_commit import clear_after_commit_callbacks
from tests.support.fake_controller import ServedFakeController
from tests.support.fake_sidecar import STORE_ENVIRONMENT_ID
from tests.support.locks import in_thread
from tests.support.supervisor import WAIT_SECONDS, Supervise
from tests.support.uses import PROBE_KIND, ProbeUse, plug_in

CLOSE_AFTER = timedelta(minutes=55)
CONVERSATION = "conversation-1"
"""The conversation of a chat with a controller session."""


@pytest.fixture(autouse=True)
def _no_callbacks() -> Iterator[None]:
    clear_after_commit_callbacks()
    yield
    clear_after_commit_callbacks()


def _service(container: ServiceContainer, supervise: Supervise) -> ChatCloseService:
    supervisor, _ = supervise(container)
    return ChatCloseService(
        container=container,
        supervisor=supervisor,
        session_streams=container.session_stream_service(),
        close_after_seconds=CLOSE_AFTER.total_seconds(),
    )


@pytest.fixture
def closes(container: ServiceContainer, supervise: Supervise) -> ChatCloseService:
    return _service(container, supervise)


@pytest.fixture
def opened(session: DbSession, project: Project, environment: Environment) -> Project:
    """`project` open, the store's row Pilot's."""
    project.state_code = ProjectState.OPEN
    project.slug, project.name = "soup-club", "Soup club"
    session.flush()
    return project


@pytest.fixture
def running_store(
    fake_controller: ServedFakeController,
    controller_client: ControllerClient,
    environment: Environment,
) -> ServedFakeController:
    """The store running in the fake, its row Pilot's."""
    fake_controller.add_environment(
        STORE_ENVIRONMENT_ID, name="PilotProjects", status="running", exempt=True
    )
    return fake_controller


def _headless(client: ControllerClient, conversation: str = CONVERSATION) -> str:
    """An idle headless session in the store holding `conversation`; its name."""
    return client.create_headless_session(
        STORE_ENVIRONMENT_ID, HeadlessCreateRequest(resume=conversation)
    ).name


def _chat(
    db: DbSession,
    project: Project,
    ended: datetime,
    *,
    state: SessionState = SessionState.IDLE,
    controller_session: str | None = None,
    kind: ChatKind = ChatKind.PROJECT,
    in_flight: bool = False,
) -> models.Session:
    """A chat of the project in the store whose latest Turn ended at `ended`;
    with `in_flight`, an earlier one still in flight, as a send that failed
    after a turn the controller has leaves it."""
    run = _run(db, project, ended, "chat", state, controller_session, in_flight)
    db.add(
        Chat(id=run.id, project_id=project.id, session_kind_code="chat", kind_code=kind)
    )
    db.flush()
    return run


def _conversation(
    db: DbSession,
    project: Project,
    ended: datetime,
    *,
    state: SessionState = SessionState.IDLE,
    controller_session: str | None = None,
    in_flight: bool = False,
) -> models.Session:
    """A conversation of the project, opened from the store's environment,
    its Session and its Turns as `_chat` makes a chat's."""
    run = _run(db, project, ended, "conversation", state, controller_session, in_flight)
    db.add(
        Conversation(
            id=run.id,
            project_id=project.id,
            session_kind_code="conversation",
            caller_environment_id=STORE_ENVIRONMENT_ID,
        )
    )
    db.flush()
    return run


def _run(
    db: DbSession,
    project: Project,
    ended: datetime,
    kind_code: str,
    state: SessionState,
    controller_session: str | None,
    in_flight: bool,
) -> models.Session:
    """A Session of `kind_code` in the store and its Turns, the latest ended
    at `ended`."""
    run = models.Session(
        project_id=project.id,
        environment_id=STORE_ENVIRONMENT_ID,
        kind_code=kind_code,
        cwd="/work/PilotProjects",
        conversation_id=None if controller_session is None else CONVERSATION,
        controller_session=controller_session,
        token_hash=uuid.uuid4().hex * 2,
        state_code=state,
    )
    db.add(run)
    db.flush()
    started = ended - timedelta(minutes=1)
    db.add(
        Turn(
            session_id=run.id,
            seq=1,
            message="/chat",
            started_at=started,
            ended_at=None if in_flight else ended,
            cause_code=TurnCause.BRIEF,
        )
    )
    if in_flight:
        db.add(
            Turn(
                session_id=run.id,
                seq=2,
                message="Again",
                started_at=ended,
                ended_at=ended,
                error="the send failed",
                cause_code=TurnCause.CARRY_ON,
            )
        )
    run.turns = 2 if in_flight else 1
    run.turn_started_at = ended if in_flight else started
    run.turn_ended_at = ended
    db.flush()
    return run


def _chat_row(db: DbSession, run: models.Session) -> Chat:
    return db.get_one(Chat, run.id, populate_existing=True)


def _conversation_row(db: DbSession, run: models.Session) -> Conversation:
    return db.get_one(Conversation, run.id, populate_existing=True)


def _servers(db: DbSession, run_id: uuid.UUID) -> list[tuple[int | None, Any]]:
    """The Session's `server` records: each one's Turn and its payload."""
    return [
        (stored.turn, stored.record.payload)
        for stored in read_records(db, run_id, limit=1000)
        if stored.record.kind_code == RecordKind.SERVER
    ]


def _last(db: DbSession, run_id: uuid.UUID) -> Any:
    (last,) = read_records(db, run_id, limit=1, newest_first=True)
    return last.record.payload


def _end_turn(container: ServiceContainer, db: DbSession, run: models.Session) -> None:
    """The Turn in flight ended with a `result`, as the relay ends it."""
    turn = db.scalars(
        select(Turn).where(Turn.session_id == run.id, Turn.ended_at.is_(None))
    ).one()
    SessionRecordService(
        db,
        container.session_stream_service(),
        container.session_uses(),
    ).append(
        run.id,
        RecordKind.RESULT,
        payload={"type": "result", "interrupted": True},
        turn_id=turn.id,
        raw_offset=10,
        controller_session="session-1",
    )
    turn.ended_at = datetime.now(UTC)
    db.flush()


def _ago(delta: timedelta) -> datetime:
    return datetime.now(UTC) - delta


class TestCloseOpen:
    def test_an_idle_chat_closes_with_its_cause_its_record_last(
        self, session: DbSession, closes: ChatCloseService, opened: Project
    ) -> None:
        run = _chat(session, opened, _ago(timedelta(minutes=2)))
        at = datetime.now(UTC)

        closes.close_open(session, opened, CloseCause.FINISHED, at)

        chat = _chat_row(session, run)
        assert (chat.closed_at, chat.close_cause_code) == (at, CloseCause.FINISHED)
        assert _servers(session, run.id) == [
            (None, {"type": CLOSED, "cause": "finished"})
        ]
        assert _last(session, run.id) == {"type": CLOSED, "cause": "finished"}
        # A transition's close ends no controller session: the Session stays.
        assert (run.state_code, run.ended_at) == (SessionState.IDLE, None)

    def test_the_close_is_told_to_the_browsers_and_to_chat_md(
        self,
        session: DbSession,
        container: ServiceContainer,
        closes: ChatCloseService,
        engine_events: list[EngineEvent],
        opened: Project,
    ) -> None:
        _chat(session, opened, _ago(timedelta(minutes=2)))
        clear_after_commit_callbacks()
        at = datetime.now(UTC)

        with scoped_session(container) as db:
            closes.close_open(db, opened, CloseCause.FINISHED, at)

        chat = container.view_service().chat(opened)
        assert chat.text.endswith(f"\n\nClosed {utc_time(at)}\n")
        assert engine_events == [
            TreeHashMoved("soup-club/chat.md", chat.hash),
            ProjectChanged(opened.id),
        ]

    def test_one_with_a_turn_in_flight_leaves_its_record_to_the_turns_end(
        self, session: DbSession, closes: ChatCloseService, opened: Project
    ) -> None:
        run = _chat(
            session,
            opened,
            _ago(timedelta(minutes=2)),
            state=SessionState.STOPPED,
            in_flight=True,
        )
        at = datetime.now(UTC)

        closes.close_open(session, opened, CloseCause.REOPENED, at)

        chat = _chat_row(session, run)
        assert (chat.closed_at, chat.close_cause_code) == (at, CloseCause.REOPENED)
        assert _servers(session, run.id) == []

    def test_with_no_chat_open_nothing_closes(
        self, session: DbSession, closes: ChatCloseService, opened: Project
    ) -> None:
        run = _chat(session, opened, _ago(timedelta(days=1)))
        earlier = _ago(timedelta(hours=20))
        chat = _chat_row(session, run)
        chat.closed_at, chat.close_cause_code = earlier, CloseCause.TIMEOUT
        session.flush()

        closes.close_open(session, opened, CloseCause.FINISHED, datetime.now(UTC))

        chat = _chat_row(session, run)
        assert (chat.closed_at, chat.close_cause_code) == (earlier, CloseCause.TIMEOUT)
        assert _servers(session, run.id) == []


class TestCloseConversations:
    """Finish's, Reopen's and Archive's close of the project's open
    conversations (DB 334)."""

    def test_every_open_one_closes_with_the_cause_its_record_last(
        self, session: DbSession, closes: ChatCloseService, opened: Project
    ) -> None:
        first = _conversation(session, opened, _ago(timedelta(minutes=2)))
        second = _conversation(session, opened, _ago(timedelta(minutes=1)))
        chat = _chat(session, opened, _ago(timedelta(minutes=2)))
        at = datetime.now(UTC)

        closes.close_conversations(session, opened, CloseCause.ARCHIVED, at)

        for run in (first, second):
            closed = _conversation_row(session, run)
            assert (closed.closed_at, closed.close_cause_code) == (
                at,
                CloseCause.ARCHIVED,
            )
            assert _last(session, run.id) == {"type": CLOSED, "cause": "archived"}
            assert run.state_code is SessionState.IDLE
        assert _chat_row(session, chat).closed_at is None

    def test_one_with_a_turn_in_flight_leaves_its_record_to_the_turns_end(
        self,
        session: DbSession,
        container: ServiceContainer,
        closes: ChatCloseService,
        opened: Project,
    ) -> None:
        run = _conversation(
            session,
            opened,
            _ago(timedelta(minutes=2)),
            state=SessionState.STOPPED,
            in_flight=True,
        )
        closes.close_conversations(
            session, opened, CloseCause.FINISHED, datetime.now(UTC)
        )
        assert _servers(session, run.id) == []
        _end_turn(container, session, run)

        closes.turn_ended(session, run)
        closes.turn_ended(session, run)

        assert _servers(session, run.id) == [
            (None, {"type": CLOSED, "cause": "finished"})
        ]
        assert _last(session, run.id) == {"type": CLOSED, "cause": "finished"}

    def test_one_closed_already_and_another_projects_are_left(
        self,
        session: DbSession,
        closes: ChatCloseService,
        opened: Project,
        person: User,
    ) -> None:
        earlier = _ago(timedelta(hours=20))
        ended = _conversation(session, opened, _ago(timedelta(days=1)))
        row = _conversation_row(session, ended)
        row.closed_at, row.close_cause_code = earlier, CloseCause.ENDED
        other = Project(
            created_by_user_id=person.id,
            state_code=ProjectState.OPEN,
            slug="camp",
            name="Camp",
        )
        session.add(other)
        session.flush()
        theirs = _conversation(session, other, _ago(timedelta(minutes=2)))

        closes.close_conversations(
            session, opened, CloseCause.FINISHED, datetime.now(UTC)
        )

        row = _conversation_row(session, ended)
        assert (row.closed_at, row.close_cause_code) == (earlier, CloseCause.ENDED)
        assert _servers(session, ended.id) == []
        assert _conversation_row(session, theirs).closed_at is None

    def test_the_close_is_told_to_the_browsers(
        self,
        session: DbSession,
        container: ServiceContainer,
        closes: ChatCloseService,
        engine_events: list[EngineEvent],
        opened: Project,
    ) -> None:
        _conversation(session, opened, _ago(timedelta(minutes=2)))
        clear_after_commit_callbacks()

        with scoped_session(container) as db:
            closes.close_conversations(
                db, opened, CloseCause.FINISHED, datetime.now(UTC)
            )

        assert ProjectChanged(opened.id) in engine_events


class TestTurnEnded:
    def test_the_end_of_a_closed_chats_last_turn_writes_the_close_after_it_once(
        self,
        session: DbSession,
        container: ServiceContainer,
        closes: ChatCloseService,
        opened: Project,
    ) -> None:
        run = _chat(
            session,
            opened,
            _ago(timedelta(minutes=2)),
            state=SessionState.STOPPED,
            in_flight=True,
        )
        closes.close_open(session, opened, CloseCause.FINISHED, datetime.now(UTC))
        _end_turn(container, session, run)

        closes.turn_ended(session, run)
        closes.turn_ended(session, run)

        assert _servers(session, run.id) == [
            (None, {"type": CLOSED, "cause": "finished"})
        ]
        assert _last(session, run.id) == {"type": CLOSED, "cause": "finished"}

    def test_while_a_turn_of_it_is_in_flight_it_writes_nothing(
        self, session: DbSession, closes: ChatCloseService, opened: Project
    ) -> None:
        run = _chat(
            session,
            opened,
            _ago(timedelta(minutes=2)),
            state=SessionState.STOPPED,
            in_flight=True,
        )
        closes.close_open(session, opened, CloseCause.FINISHED, datetime.now(UTC))

        closes.turn_ended(session, run)

        assert _servers(session, run.id) == []

    def test_an_open_chat_and_a_work_item_get_no_close(
        self,
        session: DbSession,
        closes: ChatCloseService,
        opened: Project,
        project_session: models.Session,
    ) -> None:
        run = _chat(session, opened, _ago(timedelta(minutes=2)))

        closes.turn_ended(session, run)
        closes.turn_ended(session, project_session)

        assert _servers(session, run.id) == []
        assert _servers(session, project_session.id) == []


class TestCloseTimer:
    def test_an_idle_chat_past_the_timeout_closes_its_controller_session_ended(
        self,
        session: DbSession,
        closes: ChatCloseService,
        running_store: ServedFakeController,
        controller_client: ControllerClient,
        opened: Project,
    ) -> None:
        name = _headless(controller_client)
        run = _chat(
            session,
            opened,
            _ago(CLOSE_AFTER + timedelta(seconds=5)),
            controller_session=name,
        )
        before = datetime.now(UTC)

        closes.run_close_timer(session)

        chat = _chat_row(session, run)
        assert chat.close_cause_code is CloseCause.TIMEOUT
        assert chat.closed_at is not None
        assert before <= chat.closed_at <= datetime.now(UTC)
        assert _last(session, run.id) == {"type": CLOSED, "cause": "timeout"}
        assert (run.state_code, run.current_line, run.controller_session) == (
            SessionState.ENDED,
            None,
            name,
        )
        # The move to `ended` writes the Session's end, the close's instant.
        assert run.ended_at == chat.closed_at
        assert running_store.sessions(STORE_ENVIRONMENT_ID) == []

    def test_an_idle_conversation_past_the_timeout_closes_as_a_chat_does(
        self,
        session: DbSession,
        closes: ChatCloseService,
        running_store: ServedFakeController,
        controller_client: ControllerClient,
        opened: Project,
    ) -> None:
        """F150.12; DB 334."""
        name = _headless(controller_client)
        run = _conversation(
            session,
            opened,
            _ago(CLOSE_AFTER + timedelta(seconds=5)),
            controller_session=name,
        )
        before = datetime.now(UTC)

        closes.run_close_timer(session)

        closed = _conversation_row(session, run)
        assert closed.close_cause_code is CloseCause.TIMEOUT
        assert closed.closed_at is not None
        assert before <= closed.closed_at <= datetime.now(UTC)
        assert _last(session, run.id) == {"type": CLOSED, "cause": "timeout"}
        assert (run.state_code, run.current_line, run.controller_session) == (
            SessionState.ENDED,
            None,
            name,
        )
        assert running_store.sessions(STORE_ENVIRONMENT_ID) == []

    @pytest.mark.parametrize("in_flight", [False, True])
    def test_a_conversation_short_of_the_timeout_or_with_a_turn_in_flight_stays_open(
        self,
        session: DbSession,
        closes: ChatCloseService,
        running_store: ServedFakeController,
        controller_client: ControllerClient,
        opened: Project,
        in_flight: bool,
    ) -> None:
        name = _headless(controller_client)
        run = _conversation(
            session,
            opened,
            _ago(CLOSE_AFTER * 2 if in_flight else CLOSE_AFTER - timedelta(minutes=1)),
            state=SessionState.RUNNING if in_flight else SessionState.IDLE,
            controller_session=name,
            in_flight=in_flight,
        )

        closes.run_close_timer(session)

        assert _conversation_row(session, run).closed_at is None
        assert _servers(session, run.id) == []
        assert [s.name for s in running_store.sessions(STORE_ENVIRONMENT_ID)] == [name]

    def test_a_closed_conversation_is_left_as_it_closed(
        self,
        session: DbSession,
        closes: ChatCloseService,
        running_store: ServedFakeController,
        opened: Project,
    ) -> None:
        run = _conversation(session, opened, _ago(CLOSE_AFTER * 2))
        earlier = _ago(CLOSE_AFTER)
        row = _conversation_row(session, run)
        row.closed_at, row.close_cause_code = earlier, CloseCause.ENDED
        session.flush()

        closes.run_close_timer(session)

        row = _conversation_row(session, run)
        assert (row.closed_at, row.close_cause_code) == (earlier, CloseCause.ENDED)
        assert _servers(session, run.id) == []

    def test_a_name_another_conversation_holds_is_left_to_it(
        self,
        session: DbSession,
        closes: ChatCloseService,
        running_store: ServedFakeController,
        controller_client: ControllerClient,
        opened: Project,
    ) -> None:
        """The store restarted under the idle chat, and a job's session took
        its controller session's name: the close ends nothing of the job's
        (F59.2)."""
        name = _headless(controller_client)
        run = _chat(
            session,
            opened,
            _ago(CLOSE_AFTER + timedelta(seconds=5)),
            controller_session=name,
        )
        running_store.restart(STORE_ENVIRONMENT_ID)
        running_store.set_status(STORE_ENVIRONMENT_ID, "running")
        assert _headless(controller_client, "conversation-of-a-job") == name
        before = len(running_store.calls)

        closes.run_close_timer(session)

        assert _chat_row(session, run).close_cause_code is CloseCause.TIMEOUT
        assert run.state_code is SessionState.ENDED
        [held] = running_store.sessions(STORE_ENVIRONMENT_ID)
        assert (held.name, held.session_id) == (name, "conversation-of-a-job")
        assert running_store.calls[before:] == [
            f"GET /environments/{STORE_ENVIRONMENT_ID}/sessions/{name}"
        ]

    def test_a_chat_short_of_the_timeout_stays_open(
        self,
        session: DbSession,
        closes: ChatCloseService,
        running_store: ServedFakeController,
        controller_client: ControllerClient,
        opened: Project,
    ) -> None:
        name = _headless(controller_client)
        run = _chat(
            session,
            opened,
            _ago(CLOSE_AFTER - timedelta(minutes=1)),
            controller_session=name,
        )

        closes.run_close_timer(session)

        assert _chat_row(session, run).closed_at is None
        assert run.state_code is SessionState.IDLE
        assert [s.name for s in running_store.sessions(STORE_ENVIRONMENT_ID)] == [name]

    def test_a_chat_with_a_turn_in_flight_stays_open(
        self,
        session: DbSession,
        closes: ChatCloseService,
        running_store: ServedFakeController,
        controller_client: ControllerClient,
        opened: Project,
    ) -> None:
        run = _chat(
            session,
            opened,
            _ago(CLOSE_AFTER * 2),
            state=SessionState.RUNNING,
            controller_session=_headless(controller_client),
            in_flight=True,
        )

        closes.run_close_timer(session)

        assert _chat_row(session, run).closed_at is None
        assert _servers(session, run.id) == []

    def test_the_definition_chat_never_closes_by_timeout(
        self,
        session: DbSession,
        closes: ChatCloseService,
        running_store: ServedFakeController,
        controller_client: ControllerClient,
        project: Project,
    ) -> None:
        run = _chat(
            session,
            project,
            _ago(CLOSE_AFTER * 10),
            controller_session=_headless(controller_client),
            kind=ChatKind.DEFINITION,
        )

        closes.run_close_timer(session)

        assert _chat_row(session, run).closed_at is None

    @pytest.mark.parametrize("gone", ["stopped", "removed"])
    def test_a_chat_whose_store_runs_no_session_closes_with_nothing_to_end(
        self,
        session: DbSession,
        closes: ChatCloseService,
        running_store: ServedFakeController,
        controller_client: ControllerClient,
        opened: Project,
        gone: str,
    ) -> None:
        run = _chat(
            session,
            opened,
            _ago(CLOSE_AFTER * 2),
            controller_session=_headless(controller_client),
        )
        if gone == "stopped":
            running_store.set_status(STORE_ENVIRONMENT_ID, "stopped")
        else:
            running_store.remove_environment(STORE_ENVIRONMENT_ID)

        closes.run_close_timer(session)

        chat = _chat_row(session, run)
        assert chat.close_cause_code is CloseCause.TIMEOUT
        assert run.state_code is SessionState.ENDED
        assert run.ended_at is not None and run.ended_at == chat.closed_at

    def test_a_controller_that_does_not_answer_leaves_the_chat_open(
        self,
        session: DbSession,
        closes: ChatCloseService,
        running_store: ServedFakeController,
        controller_client: ControllerClient,
        opened: Project,
    ) -> None:
        run = _chat(
            session,
            opened,
            _ago(CLOSE_AFTER * 2),
            controller_session=_headless(controller_client),
        )
        running_store.outage()

        with pytest.raises(ControllerUnreachable):
            closes.run_close_timer(session)

        assert _chat_row(session, run).closed_at is None

    def test_a_chat_with_no_controller_session_closes_keeping_its_state(
        self,
        session: DbSession,
        closes: ChatCloseService,
        running_store: ServedFakeController,
        opened: Project,
    ) -> None:
        run = _chat(session, opened, _ago(CLOSE_AFTER * 2), state=SessionState.FAILED)

        closes.run_close_timer(session)

        assert _chat_row(session, run).close_cause_code is CloseCause.TIMEOUT
        assert run.state_code is SessionState.FAILED
        # Only the move to `ended` writes the Session's end.
        assert run.ended_at is None
        assert _last(session, run.id) == {"type": CLOSED, "cause": "timeout"}
        assert running_store.calls == []

    def test_a_closed_chat_is_left_as_it_closed(
        self,
        session: DbSession,
        closes: ChatCloseService,
        running_store: ServedFakeController,
        opened: Project,
    ) -> None:
        run = _chat(session, opened, _ago(CLOSE_AFTER * 2))
        closes.close_open(session, opened, CloseCause.FINISHED, _ago(CLOSE_AFTER))

        closes.run_close_timer(session)

        assert _chat_row(session, run).close_cause_code is CloseCause.FINISHED
        assert len(_servers(session, run.id)) == 1
        assert run.state_code is SessionState.IDLE


def _committed_chat(container: ServiceContainer, ended: datetime) -> uuid.UUID:
    """An open project's idle chat, its turn ended at `ended`, committed; its
    id."""
    with scoped_session(container) as db:
        person = User(
            kind_code=UserKind.PERSON,
            subject="subject-ada",
            handle="ada",
            name="Ada Example",
            avatar_slot=1,
        )
        db.add(person)
        db.add(Environment(id=STORE_ENVIRONMENT_ID, name="Example-1", exempt=True))
        db.flush()
        project = Project(
            created_by_user_id=person.id,
            state_code=ProjectState.OPEN,
            slug="soup-club",
            name="Soup club",
        )
        db.add(project)
        db.flush()
        return _chat(db, project, ended).id


class _Closing(ProbeUse):
    """The tests' own use on no project, which the timer closes while it is
    open: each close noted with its cause."""

    def __init__(self) -> None:
        super().__init__()
        self.closes: dict[uuid.UUID, CloseCause] = {}
        """Each Session closed, by its id, and its cause."""

    def timed_close(self) -> ColumnElement[bool]:
        return models.Session.id.not_in(list(self.closes))

    def closed(self, db: DbSession, session: models.Session) -> CloseCause | None:
        return self.closes.get(session.id)

    def close(
        self,
        db: DbSession,
        session: models.Session,
        cause: CloseCause,
        at: datetime,
    ) -> None:
        self.closes[session.id] = cause


@pytest.fixture
def closing(container: ServiceContainer, session: DbSession) -> Iterator[_Closing]:
    use = _Closing()
    plug_in(container, session, use)
    try:
        yield use
    finally:
        container.session_uses.reset_last_overriding()


class TestAUsesClose:
    """Which of a use's Sessions the timer closes, how one closed and what
    its close writes are its use's; the controller session's end, the
    Session's `ended` and the close's record are the core's, for a use on no
    project as for a chat (design 7 decision 3; V15, V16)."""

    def test_the_timer_closes_a_session_of_a_use_on_no_project_through_it(
        self,
        session: DbSession,
        container: ServiceContainer,
        closes: ChatCloseService,
        running_store: ServedFakeController,
        controller_client: ControllerClient,
        engine_events: list[EngineEvent],
        opened: Project,
        closing: _Closing,
    ) -> None:
        """Its Session still names a project, which its use never reads: a
        chat of another project closes on the same tick and tells that
        project alone."""
        other = Project(
            created_by_user_id=opened.created_by_user_id,
            state_code=ProjectState.OPEN,
            slug="tea-club",
        )
        session.add(other)
        session.flush()
        ended = _ago(CLOSE_AFTER + timedelta(seconds=5))
        name = _headless(controller_client)
        run = _run(session, other, ended, PROBE_KIND, SessionState.IDLE, name, False)
        chat = _chat(session, opened, ended)

        with scoped_session(container) as db:
            closes.run_close_timer(db)

        assert closing.closes == {run.id: CloseCause.TIMEOUT}
        assert _last(session, run.id) == {"type": CLOSED, "cause": "timeout"}
        probe = session.get_one(models.Session, run.id, populate_existing=True)
        assert (probe.state_code, probe.controller_session) == (
            SessionState.ENDED,
            name,
        )
        assert probe.ended_at is not None
        assert running_store.sessions(STORE_ENVIRONMENT_ID) == []
        assert _chat_row(session, chat).close_cause_code is CloseCause.TIMEOUT
        assert ProjectChanged(opened.id) in engine_events
        assert ProjectChanged(other.id) not in engine_events

    def test_its_condition_closes_none_of_another_uses_sessions(
        self,
        session: DbSession,
        closes: ChatCloseService,
        running_store: ServedFakeController,
        controller_client: ControllerClient,
        opened: Project,
        closing: _Closing,
    ) -> None:
        """A use's condition is read on its own Sessions alone: the probe's,
        which names no kind, leaves a work item's run past the timeout as it
        is, beside the probe's Session it closes."""
        ended = _ago(CLOSE_AFTER + timedelta(seconds=5))
        name = _headless(controller_client)
        work = _run(session, opened, ended, "work", SessionState.IDLE, name, False)
        run = _run(session, opened, ended, PROBE_KIND, SessionState.IDLE, None, False)

        closes.run_close_timer(session)

        assert closing.closes == {run.id: CloseCause.TIMEOUT}
        assert _servers(session, work.id) == []
        left = session.get_one(models.Session, work.id, populate_existing=True)
        assert (left.state_code, left.ended_at) == (SessionState.IDLE, None)
        assert [held.name for held in running_store.sessions(STORE_ENVIRONMENT_ID)] == [
            name
        ]

    def test_one_it_says_is_closed_is_left_to_it(
        self,
        session: DbSession,
        closes: ChatCloseService,
        opened: Project,
        closing: _Closing,
    ) -> None:
        run = _run(
            session,
            opened,
            _ago(CLOSE_AFTER * 2),
            PROBE_KIND,
            SessionState.IDLE,
            None,
            False,
        )
        closing.closes[run.id] = CloseCause.FINISHED

        closes.run_close_timer(session)

        assert closing.closes == {run.id: CloseCause.FINISHED}
        assert _servers(session, run.id) == []

    def test_a_turns_end_writes_the_close_its_use_says_once(
        self,
        session: DbSession,
        container: ServiceContainer,
        closes: ChatCloseService,
        opened: Project,
        closing: _Closing,
    ) -> None:
        run = _run(
            session,
            opened,
            _ago(timedelta(minutes=2)),
            PROBE_KIND,
            SessionState.STOPPED,
            None,
            True,
        )
        closing.closes[run.id] = CloseCause.FINISHED
        _end_turn(container, session, run)

        closes.turn_ended(session, run)
        closes.turn_ended(session, run)

        assert _servers(session, run.id) == [
            (None, {"type": CLOSED, "cause": "finished"})
        ]


class TestCloseTimerLocks:
    def test_a_chat_whose_session_another_transaction_holds_is_skipped(
        self, committed_app: Flask, supervise: Supervise
    ) -> None:
        container = committed_app.container
        chat_id = _committed_chat(container, _ago(CLOSE_AFTER * 2))
        closes = _service(container, supervise)
        held, release = threading.Event(), threading.Event()

        def hold() -> None:
            with scoped_session(container) as db:
                db.get_one(models.Session, chat_id, with_for_update=True)
                held.set()
                assert release.wait(WAIT_SECONDS)

        holder = in_thread(hold)
        assert held.wait(WAIT_SECONDS)
        try:
            with scoped_session(container) as db:
                closes.run_close_timer(db)
            with scoped_session(container) as db:
                assert db.get_one(Chat, chat_id).closed_at is None
        finally:
            release.set()
        holder.result()

        with scoped_session(container) as db:
            closes.run_close_timer(db)
        with scoped_session(container) as db:
            assert db.get_one(Chat, chat_id).close_cause_code is CloseCause.TIMEOUT
