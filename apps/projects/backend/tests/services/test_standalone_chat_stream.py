"""A chat's views and their runs (F182.10; design 7 §3): a view follows its
chat into each new run, and one closed while a new run starts follows
nothing, whichever of the close and the follow comes first."""

import json
import uuid
from collections.abc import Callable, Iterator
from queue import Empty
from typing import Any

import pytest
from flask import Flask
from sqlalchemy.orm import Session as DbSession

from app import models
from app.database import scoped_session
from app.exceptions import AuthorizationException
from app.models import StandaloneChat
from app.models.reference import RecordKind
from app.services.container import ServiceContainer
from app.services.session_stream_service import STREAM_VIEWS, SessionStreamService
from app.services.sse_connection_manager import SSEConnection, SSEConnectionManager
from app.services.standalone_chat_service import _Followed
from app.services.standalone_chat_stream import StandaloneChatStreams
from app.services.standalone_chat_use import _Told
from app.utils.after_commit import after_commit, clear_after_commit_callbacks
from tests.api.standalone_chats.support import BEA, SUBJECT, _ago, _chat, _run
from tests.support.supervisor import metric_value

REQUEST = "req-ada"

VIEW = "chat"

type Connect = Callable[[str, str], SSEConnection]


@pytest.fixture(autouse=True)
def _no_callbacks() -> Iterator[None]:
    clear_after_commit_callbacks()
    yield
    clear_after_commit_callbacks()


@pytest.fixture
def streams(container: ServiceContainer) -> StandaloneChatStreams:
    return container.standalone_chat_streams()


@pytest.fixture
def hubs(container: ServiceContainer) -> SessionStreamService:
    """The hubs the chat's views are views on, the streams' own."""
    return container.session_stream_service()


@pytest.fixture
def connect(container: ServiceContainer) -> Iterator[Connect]:
    """Opens a test connection of the subject's; the teardown ends every one
    still open."""
    manager: SSEConnectionManager = container.sse_connection_manager()
    opened: list[SSEConnection] = []

    def open_one(request_id: str, subject: str) -> SSEConnection:
        connection = manager.on_connect(request_id, subject, local_admin=False)
        opened.append(connection)
        return connection

    yield open_one
    for connection in opened:
        manager.on_disconnect(connection)


def _runs(connection: SSEConnection) -> list[str]:
    """The runs of the `session` frames queued on the connection, in order."""
    runs = []
    while True:
        try:
            frame = connection.next_frame(timeout=0)
        except Empty:
            return runs
        assert frame is not None
        event: dict[str, Any] = json.loads(frame.removeprefix("data: "))
        if event["type"] == "session":
            runs.append(event["payload"]["session"])


def _write(container: ServiceContainer, run_id: uuid.UUID) -> None:
    """A `server` record of the run, committed, which wakes its hub."""
    with scoped_session(container):
        container.session_record_service().append(
            run_id, RecordKind.SERVER, payload={"text": "Reading the badge"}
        )


def _viewed(
    session: DbSession, streams: StandaloneChatStreams
) -> tuple[StandaloneChat, models.Session]:
    """A chat whose view is open on `REQUEST`, and its next run, made after
    the view opened once the one before closed."""
    chat = _chat(session)
    _run(session, chat, at=_ago(10), closed=_ago(5))
    streams.subscribe(session, chat.id, REQUEST, VIEW, SUBJECT)
    return chat, _run(session, chat, at=_ago(1))


class TestStandaloneChatStreams:
    def test_a_view_takes_its_chats_next_run(
        self,
        container: ServiceContainer,
        session: DbSession,
        streams: StandaloneChatStreams,
        connect: Connect,
    ) -> None:
        connection = connect(REQUEST, SUBJECT)
        chat, later = _viewed(session, streams)

        streams.follow(chat.id, later.id)
        _write(container, later.id)

        assert _runs(connection) == [str(later.id)]

    def test_a_closed_view_takes_no_run(
        self,
        container: ServiceContainer,
        session: DbSession,
        streams: StandaloneChatStreams,
        connect: Connect,
    ) -> None:
        connection = connect(REQUEST, SUBJECT)
        chat, later = _viewed(session, streams)

        streams.unsubscribe(chat.id, REQUEST, VIEW, SUBJECT)
        streams.follow(chat.id, later.id)
        _write(container, later.id)

        assert _runs(connection) == []
        assert metric_value(STREAM_VIEWS) == 0

    def test_a_close_on_another_users_connection_is_refused_and_drops_nothing(
        self,
        container: ServiceContainer,
        session: DbSession,
        streams: StandaloneChatStreams,
        connect: Connect,
    ) -> None:
        connection = connect(REQUEST, SUBJECT)
        chat, later = _viewed(session, streams)

        with pytest.raises(AuthorizationException):
            streams.unsubscribe(chat.id, REQUEST, VIEW, BEA)
        streams.follow(chat.id, later.id)
        _write(container, later.id)

        assert _runs(connection) == [str(later.id)]


class TestACloseMeetingAFollow:
    """P-572: the close and a new run's follow exclude each other, and no
    hub is left following a closed view."""

    def test_a_close_while_the_follow_subscribes_leaves_no_hub(
        self,
        monkeypatch: pytest.MonkeyPatch,
        container: ServiceContainer,
        session: DbSession,
        streams: StandaloneChatStreams,
        hubs: SessionStreamService,
        connect: Connect,
    ) -> None:
        """The close comes between the follow's take of the run and its
        subscribe on the run's hub."""
        connection = connect(REQUEST, SUBJECT)
        chat, later = _viewed(session, streams)
        subscribe = hubs.subscribe

        def closed_first(
            run_id: uuid.UUID, request_id: str, view: str, subject: str | None
        ) -> None:
            if run_id == later.id:
                streams.unsubscribe(chat.id, REQUEST, VIEW, SUBJECT)
            subscribe(run_id, request_id, view, subject)

        monkeypatch.setattr(hubs, "subscribe", closed_first)

        streams.follow(chat.id, later.id)
        _write(container, later.id)

        assert _runs(connection) == []
        assert metric_value(STREAM_VIEWS) == 0

    def test_a_follow_while_the_close_lets_go_takes_nothing(
        self,
        monkeypatch: pytest.MonkeyPatch,
        container: ServiceContainer,
        session: DbSession,
        streams: StandaloneChatStreams,
        hubs: SessionStreamService,
        connect: Connect,
    ) -> None:
        """The follow comes between the close's read of the view's runs and
        its unsubscribe from their hubs."""
        connection = connect(REQUEST, SUBJECT)
        chat, later = _viewed(session, streams)
        unsubscribe = hubs.unsubscribe
        followed: list[uuid.UUID] = []

        def followed_first(
            run_id: uuid.UUID, request_id: str, view: str, subject: str | None
        ) -> None:
            if not followed:
                followed.append(later.id)
                streams.follow(chat.id, later.id)
            unsubscribe(run_id, request_id, view, subject)

        monkeypatch.setattr(hubs, "unsubscribe", followed_first)

        streams.unsubscribe(chat.id, REQUEST, VIEW, SUBJECT)
        _write(container, later.id)

        assert followed == [later.id]
        assert _runs(connection) == []
        assert metric_value(STREAM_VIEWS) == 0


class TestAFollowAfterItsCommit:
    def test_a_new_hubs_read_gives_its_connection_back_before_the_next_callback(
        self, committed_app: Flask
    ) -> None:
        """A new run's follow runs once its transaction has committed, as
        the next callback does, the chat's change told every person: the new
        hub reads the run's last record on a session it closes before that
        callback takes a connection (the pool guard)."""
        container = committed_app.container
        manager = container.sse_connection_manager()
        connection = manager.on_connect(REQUEST, SUBJECT, local_admin=False)
        try:
            with scoped_session(container) as db:
                chat, later = _viewed(db, container.standalone_chat_streams())
                after_commit(_Followed(container, chat.id, later.id))
                after_commit(_Told(container, chat.id, "turn_began", later.id))
            _write(container, later.id)

            assert _runs(connection) == [str(later.id)]
        finally:
            manager.on_disconnect(connection)
