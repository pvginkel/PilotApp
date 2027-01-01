"""Chat's chats, on no project (F178, F179.1, F180.1, F180.5, F182; DB
decisions 93 and 94): the pick on a chat whose environment is gone; each
person's read mark; what a new chat offers to pick; and a chat's records and
live frames across its runs."""

import json
import uuid
from collections.abc import Callable, Iterator
from datetime import datetime
from queue import Empty
from typing import Any

import pytest
from flask.testing import FlaskClient
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.agents.calls import GONE
from app.database import scoped_session
from app.models import StandaloneChat, StandaloneChatRead, StandaloneChatRun, User
from app.models.reference import RecordKind, SessionState
from app.services.container import ServiceContainer
from app.services.sse_connection_manager import SSEConnection, SSEConnectionManager
from app.services.standalone_chat_service import StandaloneChatService
from tests.api.standalone_chats.support import (
    BEA,
    CHATS,
    ENV,
    ENV_NAME,
    REPO,
    SUBJECT,
    THREAD,
    _ago,
    _chat,
    _environment,
    _run,
    _stamp,
    _turn,
)
from tests.support.fake_controller import ServedFakeController
from tests.support.sign_in import sign_in

pytestmark = pytest.mark.usefixtures("store")


type Connect = Callable[[str, str], SSEConnection]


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


def _frames(connection: SSEConnection) -> list[dict[str, Any]]:
    """The events queued on the connection, each `{type, payload}`."""
    queued = []
    while True:
        try:
            frame = connection.next_frame(timeout=0)
        except Empty:
            return queued
        assert frame is not None
        queued.append(json.loads(frame.removeprefix("data: ")))


def _session_frames(connection: SSEConnection) -> list[dict[str, Any]]:
    return [
        frame["payload"] for frame in _frames(connection) if frame["type"] == "session"
    ]


def _write(container: ServiceContainer, run_id: uuid.UUID, text: str) -> None:
    """A `server` record of the run, committed."""
    with scoped_session(container):
        container.session_record_service().append(
            run_id, RecordKind.SERVER, payload={"text": text}
        )


class TestThePick:
    """F180.5; DB 670, 674."""

    def test_a_pick_binds_a_chat_whose_environment_is_gone(
        self,
        client: FlaskClient,
        session: DbSession,
        chats: StandaloneChatService,
        fake: ServedFakeController,
        person: User,
    ) -> None:
        _environment(session, "example-camp-0a0b0c", name="Camp-0", state=GONE)
        chat = _chat(session, env_id="example-camp-0a0b0c")
        _run(session, chat, at=_ago(30), closed=_ago(20))
        sign_in(client)

        response = client.put(
            f"{CHATS}/{chat.id}/environment", json={"environment_id": ENV}
        )

        assert response.status_code == 200, response.get_json()
        assert response.get_json()["environment"] == {
            "id": ENV,
            "name": ENV_NAME,
            "repo": REPO,
            "gone": False,
        }

    def test_a_caller_with_no_handle_picks(
        self,
        client: FlaskClient,
        session: DbSession,
        chats: StandaloneChatService,
        fake: ServedFakeController,
        person: User,
    ) -> None:
        """The pick takes no person's row, so any editor picks."""
        _environment(session, "example-camp-0a0b0c", name="Camp-0", state=GONE)
        chat = _chat(session, env_id="example-camp-0a0b0c")
        _run(session, chat, at=_ago(30), closed=_ago(20))
        sign_in(client, "subject-new")

        response = client.put(
            f"{CHATS}/{chat.id}/environment", json={"environment_id": ENV}
        )

        assert response.status_code == 200, response.get_json()
        assert response.get_json()["environment"]["id"] == ENV

    def test_a_pick_on_a_chat_with_pilot_is_refused(
        self,
        client: FlaskClient,
        session: DbSession,
        chats: StandaloneChatService,
        person: User,
    ) -> None:
        chat = _chat(session, env_id=None)
        _run(session, chat, at=_ago(30), closed=_ago(20))
        sign_in(client)

        response = client.put(
            f"{CHATS}/{chat.id}/environment", json={"environment_id": ENV}
        )

        assert response.status_code == 409
        assert response.get_json()["error"] == (
            "Cannot pick an environment because a chat with Pilot is bound to no "
            "environment"
        )


class TestTheReadMark:
    """F182.9; DB 680."""

    def test_it_moves_the_callers_mark_and_tells_their_own_connections_alone(
        self,
        client: FlaskClient,
        session: DbSession,
        connect: Connect,
        person: User,
        bea: User,
    ) -> None:
        chat = _chat(session)
        run = _run(session, chat, at=_ago(30))
        _turn(
            client.application.container,
            run,
            person,
            "Why?",
            at=_ago(30),
            ended=_ago(5),
        )
        hers = connect("req-ada", SUBJECT)
        theirs = connect("req-bea", BEA)
        sign_in(client)

        response = client.put(f"{CHATS}/{chat.id}/read")

        assert response.status_code == 200, response.get_json()
        mark = session.scalars(select(StandaloneChatRead)).one()
        assert (mark.user_id, mark.standalone_chat_id) == (person.id, chat.id)
        assert response.get_json() == {"read_at": _stamp(mark.read_at), "unread": False}
        assert _frames(hers) == [
            {
                "type": "standalone_chat_changed",
                "payload": {
                    "chat_id": str(chat.id),
                    "change": "read",
                    "run_id": None,
                },
            }
        ]
        assert _frames(theirs) == []

    def test_a_second_read_moves_the_one_mark(
        self, client: FlaskClient, session: DbSession, person: User
    ) -> None:
        chat = _chat(session)
        _run(session, chat, at=_ago(30))
        session.add(
            StandaloneChatRead(
                user_id=person.id, standalone_chat_id=chat.id, read_at=_ago(60)
            )
        )
        session.flush()
        sign_in(client)

        response = client.put(f"{CHATS}/{chat.id}/read")

        assert response.status_code == 200
        mark = session.scalars(
            select(StandaloneChatRead).execution_options(populate_existing=True)
        ).one()
        assert mark.read_at > _ago(1)

    def test_a_caller_with_no_handle_is_refused(
        self, client: FlaskClient, session: DbSession
    ) -> None:
        chat = _chat(session)
        sign_in(client, "subject-new")

        response = client.put(f"{CHATS}/{chat.id}/read")

        assert response.status_code == 409
        assert session.scalars(select(StandaloneChatRead)).all() == []

    def test_no_chat_has_the_id_404(self, client: FlaskClient, person: User) -> None:
        sign_in(client)

        assert client.put(f"{CHATS}/{uuid.uuid4()}/read").status_code == 404


class TestTheOffer:
    def test_it_offers_the_two_lists_and_the_brains_model_and_effort(
        self, client: FlaskClient, person: User
    ) -> None:
        """F178.6, F181.5; ruling D1."""
        sign_in(client)

        response = client.get(f"{CHATS}/offer")

        assert response.status_code == 200
        assert response.get_json() == {
            "models": ["sonnet", "opus", "fable"],
            "reasoning_efforts": ["low", "medium", "high", "xhigh", "max"],
            "default_model": "opus",
            "default_reasoning_effort": "xhigh",
        }


class TestTheRecords:
    """F182.8, F182.10: across the runs, a position a run and a `seq`."""

    def _chat_of_two_runs(
        self, container: ServiceContainer, db: DbSession, person: User
    ) -> tuple[StandaloneChat, models.Session, models.Session]:
        chat = _chat(db, conversation=THREAD)
        first = _run(db, chat, at=_ago(90), closed=_ago(30), conversation=THREAD)
        _turn(container, first, person, "Why?", at=_ago(90), ended=_ago(89))
        container.session_record_service().append(
            first.id, RecordKind.SERVER, payload={"type": "closed", "cause": "timeout"}
        )
        second = _run(db, chat, at=_ago(10), conversation=THREAD)
        _turn(container, second, person, "Still?", at=_ago(10), ended=_ago(9))
        container.session_record_service().append(
            second.id, RecordKind.SERVER, payload={"text": "Done"}
        )
        return chat, first, second

    def test_it_chains_the_runs_in_order(
        self, client: FlaskClient, session: DbSession, person: User
    ) -> None:
        chat, first, second = self._chat_of_two_runs(
            client.application.container, session, person
        )
        sign_in(client)

        body = client.get(f"{CHATS}/{chat.id}/records").get_json()

        assert body["runs"] == [
            {
                "id": str(first.id),
                "opened_at": _stamp(first.created_at),
                "closed_at": _stamp(_closed_at(session, first.id)),
                "resumes": False,
            },
            {
                "id": str(second.id),
                "opened_at": _stamp(second.created_at),
                "closed_at": None,
                "resumes": True,
            },
        ]
        assert [(row["run"], row["record"]["seq"]) for row in body["records"]] == [
            (str(first.id), 1),
            (str(first.id), 2),
            (str(second.id), 1),
            (str(second.id), 2),
        ]
        assert body["more"] is False

    def test_a_page_runs_on_from_its_position_into_the_next_run(
        self, client: FlaskClient, session: DbSession, person: User
    ) -> None:
        chat, first, second = self._chat_of_two_runs(
            client.application.container, session, person
        )
        sign_in(client)

        page = client.get(
            f"{CHATS}/{chat.id}/records",
            query_string={"run": str(first.id), "after": 1, "limit": 2},
        ).get_json()
        rest = client.get(
            f"{CHATS}/{chat.id}/records",
            query_string={"run": str(second.id), "after": 1},
        ).get_json()

        assert [(row["run"], row["record"]["seq"]) for row in page["records"]] == [
            (str(first.id), 2),
            (str(second.id), 1),
        ]
        assert page["more"] is True
        assert [(row["run"], row["record"]["seq"]) for row in rest["records"]] == [
            (str(second.id), 2)
        ]
        assert rest["more"] is False

    def test_a_send_carries_the_persons_words_alone(
        self, client: FlaskClient, session: DbSession, person: User
    ) -> None:
        """F179.5: never the sender's line."""
        chat = _chat(session)
        run = _run(session, chat, at=_ago(10))
        _turn(client.application.container, run, person, "Why?", at=_ago(10))
        sign_in(client)

        (row,) = client.get(f"{CHATS}/{chat.id}/records").get_json()["records"]

        assert (row["record"]["kind"], row["record"]["author"]) == ("send", "ada")
        assert row["record"]["message"] == "Why?"

    def test_a_run_that_started_afresh_resumes_nothing(
        self, client: FlaskClient, session: DbSession, person: User
    ) -> None:
        """A run before it that never came up gave the chat no conversation."""
        chat = _chat(session, conversation=THREAD)
        _run(session, chat, at=_ago(90), closed=_ago(89))
        _run(session, chat, at=_ago(10), conversation=THREAD)
        sign_in(client)

        body = client.get(f"{CHATS}/{chat.id}/records").get_json()

        assert [run["resumes"] for run in body["runs"]] == [False, False]

    def test_a_run_of_another_chat_is_404(
        self, client: FlaskClient, session: DbSession, person: User
    ) -> None:
        chat = _chat(session)
        _run(session, chat, at=_ago(10))
        other = _run(session, _chat(session), at=_ago(10))
        sign_in(client)

        response = client.get(
            f"{CHATS}/{chat.id}/records", query_string={"run": str(other.id)}
        )

        assert response.status_code == 404
        assert response.get_json()["error"] == (
            f"Standalone chat run {other.id} was not found"
        )

    def test_no_chat_has_the_id_404(self, client: FlaskClient, person: User) -> None:
        sign_in(client)

        assert client.get(f"{CHATS}/{uuid.uuid4()}/records").status_code == 404


class TestTheStream:
    """F182.10: a view follows the chat into its next run, with no reload."""

    def test_a_view_follows_the_chat_into_its_next_run(
        self,
        client: FlaskClient,
        session: DbSession,
        chats: StandaloneChatService,
        connect: Connect,
        person: User,
    ) -> None:
        container = client.application.container
        chat = _chat(session, conversation=THREAD)
        before = _run(session, chat, at=_ago(90), closed=_ago(30), conversation=THREAD)
        _turn(container, before, person, "Why?", at=_ago(90), ended=_ago(89))
        view = connect("req-ada", SUBJECT)
        sign_in(client)

        subscribed = client.post(
            f"{CHATS}/{chat.id}/stream", json={"request_id": "req-ada", "view": "chat"}
        )
        sent = client.post(f"{CHATS}/{chat.id}/messages", json={"words": "Still?"})
        _frames(view)
        run_id = uuid.UUID(sent.get_json()["run"])
        _write(container, run_id, "Starting Camp-1…")

        assert subscribed.status_code == 204
        [frame] = _session_frames(view)
        assert frame["session"] == str(run_id)
        assert frame["data"]["payload"] == {"text": "Starting Camp-1…"}

    def test_a_view_opened_mid_turn_takes_what_comes_next(
        self,
        client: FlaskClient,
        session: DbSession,
        connect: Connect,
        person: User,
    ) -> None:
        """What came so far the records read, each record once."""
        container = client.application.container
        chat = _chat(session)
        run = _run(session, chat, at=_ago(10), state=SessionState.RUNNING)
        _turn(container, run, person, "Why?", at=_ago(10))
        view = connect("req-ada", SUBJECT)
        sign_in(client)

        client.post(
            f"{CHATS}/{chat.id}/stream", json={"request_id": "req-ada", "view": "chat"}
        )
        _write(container, run.id, "Reading the badge")
        page = client.get(f"{CHATS}/{chat.id}/records").get_json()

        [frame] = _session_frames(view)
        assert (frame["session"], frame["data"]["seq"]) == (str(run.id), 2)
        assert [(row["run"], row["record"]["seq"]) for row in page["records"]] == [
            (str(run.id), 1),
            (str(run.id), 2),
        ]

    def test_a_closed_view_takes_no_frame(
        self,
        client: FlaskClient,
        session: DbSession,
        connect: Connect,
        person: User,
    ) -> None:
        container = client.application.container
        chat = _chat(session)
        run = _run(session, chat, at=_ago(10), state=SessionState.RUNNING)
        view = connect("req-ada", SUBJECT)
        sign_in(client)
        body = {"request_id": "req-ada", "view": "chat"}

        client.post(f"{CHATS}/{chat.id}/stream", json=body)
        closed = client.delete(f"{CHATS}/{chat.id}/stream", json=body)
        _write(container, run.id, "Reading the badge")

        assert closed.status_code == 204
        assert _session_frames(view) == []

    def test_another_users_connection_is_403_and_follows_nothing(
        self,
        client: FlaskClient,
        session: DbSession,
        chats: StandaloneChatService,
        connect: Connect,
        person: User,
        bea: User,
    ) -> None:
        container = client.application.container
        chat = _chat(session, conversation=THREAD)
        _run(session, chat, at=_ago(90), closed=_ago(30), conversation=THREAD)
        theirs = connect("req-bea", BEA)
        sign_in(client)

        response = client.post(
            f"{CHATS}/{chat.id}/stream", json={"request_id": "req-bea", "view": "chat"}
        )
        sent = client.post(f"{CHATS}/{chat.id}/messages", json={"words": "Still?"})
        _frames(theirs)
        _write(container, uuid.UUID(sent.get_json()["run"]), "Starting Camp-1…")

        assert response.status_code == 403
        assert _session_frames(theirs) == []

    def test_a_view_refused_on_another_users_connection_is_never_registered(
        self,
        client: FlaskClient,
        session: DbSession,
        chats: StandaloneChatService,
        connect: Connect,
        person: User,
        bea: User,
    ) -> None:
        """Refused before it registers: a view left registered would make
        the chat's next run unfollowable, the caller's own view with it."""
        container = client.application.container
        chat = _chat(session, conversation=THREAD)
        _run(session, chat, at=_ago(90), closed=_ago(30), conversation=THREAD)
        theirs = connect("req-bea", BEA)
        mine = connect("req-ada", SUBJECT)
        sign_in(client)

        refused = client.post(
            f"{CHATS}/{chat.id}/stream", json={"request_id": "req-bea", "view": "chat"}
        )
        client.post(
            f"{CHATS}/{chat.id}/stream", json={"request_id": "req-ada", "view": "chat"}
        )
        sent = client.post(f"{CHATS}/{chat.id}/messages", json={"words": "Still?"})
        _frames(theirs)
        _frames(mine)
        run_id = uuid.UUID(sent.get_json()["run"])
        _write(container, run_id, "Starting Camp-1…")

        assert refused.status_code == 403
        assert _session_frames(theirs) == []
        [frame] = _session_frames(mine)
        assert frame["session"] == str(run_id)

    def test_a_connection_this_process_does_not_hold_is_409(
        self, client: FlaskClient, session: DbSession, person: User
    ) -> None:
        chat = _chat(session)
        _run(session, chat, at=_ago(10))
        sign_in(client)

        response = client.post(
            f"{CHATS}/{chat.id}/stream",
            json={"request_id": "req-elsewhere", "view": "chat"},
        )

        assert response.status_code == 409
        assert response.get_json()["code"] == "NOT_CONNECTED"

    def test_no_chat_has_the_id_404(
        self, client: FlaskClient, connect: Connect, person: User
    ) -> None:
        connect("req-ada", SUBJECT)
        sign_in(client)

        response = client.post(
            f"{CHATS}/{uuid.uuid4()}/stream",
            json={"request_id": "req-ada", "view": "chat"},
        )

        assert response.status_code == 404


def _closed_at(db: DbSession, run_id: uuid.UUID) -> datetime:
    closed = db.get_one(StandaloneChatRun, run_id).closed_at
    assert closed is not None
    return closed
