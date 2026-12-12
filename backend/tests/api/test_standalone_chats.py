"""Chat's routes (DB decisions 93 and 94; F178.1, F178.5, F180.1, F180.5,
F182.1 to F182.13): the list, read from Chat's records alone, and its find;
a chat as its row and head read it, its people and whether it is unread for
the caller; the first Send and a person's message, Stop and pick; each
person's read mark; what a new chat offers to pick; and a chat's records and
live frames across its runs."""

import json
import uuid
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from queue import Empty
from typing import Any

import pytest
from dependency_injector import providers
from flask.testing import FlaskClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.database import scoped_session
from app.models import (
    Environment,
    StandaloneChat,
    StandaloneChatRead,
    StandaloneChatRun,
    Turn,
    User,
)
from app.models.reference import (
    ModelFamily,
    ReasoningEffort,
    RecordKind,
    SessionState,
    StandaloneChatKind,
    TurnCause,
    UserKind,
)
from app.services.container import ServiceContainer
from app.services.environment_service import GONE, EnvironmentService
from app.services.sse_connection_manager import SSEConnection, SSEConnectionManager
from app.services.standalone_chat_service import StandaloneChatService
from app.utils.after_commit import clear_after_commit_callbacks
from tests.support.fake_controller import ServedFakeController, client_of
from tests.support.starts import configured_starts_and_relays
from tests.support.supervisor import Supervise

pytestmark = pytest.mark.usefixtures("store")

SUBJECT = "subject-ada"
BEA = "subject-bea"
CHATS = "/api/standalone-chats"
ENV = "example-camp-1a2b3c"
ENV_NAME = "Camp-1"
REPO = "example/Camp"
CWD = "/work/Camp"
TITLE = "Why the badge renders twice"
THREAD = "thread-1"

type Connect = Callable[[str, str], SSEConnection]


def _sign_in(client: FlaskClient, subject: str = SUBJECT) -> None:
    response = client.post(
        "/api/testing/auth/session", json={"subject": subject, "roles": ["editor"]}
    )
    assert response.status_code == 201, response.get_json()


def _stamp(at: datetime) -> str:
    """A time as the API writes it."""
    return at.isoformat().replace("+00:00", "Z")


def _ago(minutes: int) -> datetime:
    return datetime.now(UTC) - timedelta(minutes=minutes)


@pytest.fixture(autouse=True)
def _no_callbacks() -> Iterator[None]:
    clear_after_commit_callbacks()
    yield
    clear_after_commit_callbacks()


@pytest.fixture
def bea(session: DbSession) -> User:
    """A second person who has signed in."""
    user = User(
        kind_code=UserKind.PERSON,
        subject=BEA,
        handle="bea",
        name="Bea Example",
        avatar_slot=2,
    )
    session.add(user)
    session.flush()
    return user


@pytest.fixture
def fake(container: ServiceContainer) -> Iterator[ServedFakeController]:
    """The fake controller, the container's client on it, with the chat's
    environment, stopped."""
    served = ServedFakeController(keepalive_seconds=0.2)
    client_of(container, served)
    served.add_environment(ENV, name=ENV_NAME, repo=REPO, status="stopped")
    try:
        yield served
    finally:
        served.close()


@pytest.fixture
def chats(
    container: ServiceContainer, supervise: Supervise, fake: ServedFakeController
) -> Iterator[StandaloneChatService]:
    """The routes' Chat service with a controller configured, its starts on a
    supervisor whose loops never run, the brain's model and effort `opus` and
    `xhigh`."""
    starts, relays = configured_starts_and_relays(container, supervise)
    service = StandaloneChatService(
        db=container.db_session(),
        container=container,
        relay_service=relays,
        session_start_service=starts,
        session_record_service=container.session_record_service(),
        environment_service=EnvironmentService(
            container=container, stop_after_seconds=1800
        ),
        controller_configured=True,
        brain_model="opus",
        brain_reasoning_effort="xhigh",
    )
    container.standalone_chat_service.override(providers.Object(service))
    try:
        yield service
    finally:
        container.standalone_chat_service.reset_last_overriding()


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


def _environment(
    db: DbSession,
    env_id: str = ENV,
    *,
    name: str = ENV_NAME,
    repo: str | None = REPO,
    state: str | None = "running",
) -> Environment:
    row = Environment(id=env_id, name=name, repo=repo, exempt=False, last_state=state)
    db.add(row)
    db.flush()
    return row


def _chat(
    db: DbSession,
    *,
    title: str = TITLE,
    env_id: str | None = ENV,
    last: datetime | None = None,
    conversation: str | None = None,
) -> StandaloneChat:
    """A chat in `env_id`, a chat with Pilot where None, its last message
    `last`."""
    if env_id is not None and db.get(Environment, env_id) is None:
        _environment(db, env_id)
    chat = StandaloneChat(
        kind_code=StandaloneChatKind.ENVIRONMENT
        if env_id is not None
        else StandaloneChatKind.PILOT,
        environment_id=env_id,
        cwd=CWD if env_id is not None else None,
        model_code=ModelFamily.OPUS,
        reasoning_effort_code=ReasoningEffort.XHIGH,
        conversation_id=conversation,
        title=title,
        last_message_at=last or _ago(5),
    )
    db.add(chat)
    db.flush()
    return chat


def _run(
    db: DbSession,
    chat: StandaloneChat,
    *,
    at: datetime,
    state: SessionState = SessionState.IDLE,
    closed: datetime | None = None,
    conversation: str | None = None,
    controller_session: str | None = None,
) -> models.Session:
    """A run of the chat, its Session made at `at`."""
    run = models.Session(
        environment_id=chat.environment_id,
        kind_code="standalone",
        cwd=chat.cwd or "/work/PilotProjects",
        conversation_id=conversation,
        controller_session=controller_session,
        token_hash=uuid.uuid4().hex,
        state_code=state,
        created_at=at,
    )
    db.add(run)
    db.flush()
    db.add(
        StandaloneChatRun(
            id=run.id,
            session_kind_code="standalone",
            standalone_chat_id=chat.id,
            closed_at=closed,
        )
    )
    db.flush()
    return run


def _turn(
    container: ServiceContainer,
    run: models.Session,
    author: User,
    words: str,
    *,
    at: datetime,
    ended: datetime | None = None,
) -> Turn:
    """A person's Turn of the run, sent at `at`, its `send` record written."""
    db = container.db_session()
    seq = (
        db.scalar(select(func.max(Turn.seq)).where(Turn.session_id == run.id)) or 0
    ) + 1
    turn = Turn(
        session_id=run.id,
        seq=seq,
        author_user_id=author.id,
        message=f"The message, from {author.handle}:\n{words}",
        words=words,
        started_at=at,
        ended_at=ended,
        cause_code=TurnCause.PERSON,
    )
    db.add(turn)
    db.flush()
    container.session_record_service().append(run.id, RecordKind.SEND, turn_id=turn.id)
    return turn


def _write(container: ServiceContainer, run_id: uuid.UUID, text: str) -> None:
    """A `server` record of the run, committed."""
    with scoped_session(container):
        container.session_record_service().append(
            run_id, RecordKind.SERVER, payload={"text": text}
        )


def _counts(db: DbSession) -> tuple[int, int, int, int]:
    """The chats, the runs, the Sessions and the Turns."""
    return tuple(  # type: ignore[return-value]
        db.scalar(select(func.count()).select_from(table)) or 0
        for table in (StandaloneChat, StandaloneChatRun, models.Session, Turn)
    )


def _member(person: User) -> dict[str, Any]:
    return {
        "handle": person.handle,
        "name": person.name,
        "initials": "".join(word[0] for word in person.name.split()),
        "avatar_slot": person.avatar_slot,
    }


class TestTheList:
    def test_it_holds_every_chat_by_last_message_newest_first_twenty_at_a_time(
        self, client: FlaskClient, session: DbSession, person: User
    ) -> None:
        made = [_chat(session, title=f"Chat {n}", last=_ago(n)) for n in range(22)]
        _sign_in(client)

        first = client.get(CHATS)
        second = client.get(CHATS, query_string={"offset": 20})

        assert first.status_code == 200, first.get_json()
        assert [row["id"] for row in first.get_json()["chats"]] == [
            str(chat.id) for chat in made[:20]
        ]
        assert first.get_json()["more"] == 2
        assert [row["id"] for row in second.get_json()["chats"]] == [
            str(chat.id) for chat in made[20:]
        ]
        assert second.get_json()["more"] == 0

    def test_it_holds_chats_alone_never_a_projects_session(
        self,
        client: FlaskClient,
        session: DbSession,
        person: User,
        project_session: models.Session,
    ) -> None:
        """F182.2: read from Chat's records alone."""
        chat = _chat(session)
        _sign_in(client)

        body = client.get(CHATS).get_json()

        assert [row["id"] for row in body["chats"]] == [str(chat.id)]

    def test_a_row_draws_the_chat(
        self, client: FlaskClient, session: DbSession, person: User
    ) -> None:
        chat = _chat(session, last=_ago(3))
        run = _run(session, chat, at=_ago(10), state=SessionState.RUNNING)
        _turn(client.application.container, run, person, "Why?", at=_ago(3))
        _sign_in(client)

        (row,) = client.get(CHATS).get_json()["chats"]

        assert row == {
            "id": str(chat.id),
            "kind": "environment",
            "title": TITLE,
            "running": True,
            "answering": True,
            "unread": False,
            "people": [_member(person)],
            "environment": {
                "id": ENV,
                "name": ENV_NAME,
                "repo": REPO,
                "gone": False,
            },
            "cwd": CWD,
            "model": "opus",
            "reasoning_effort": "xhigh",
            "last_message_at": _stamp(chat.last_message_at),
        }

    @pytest.mark.parametrize(
        ("state", "closed", "running", "answering"),
        [
            pytest.param(SessionState.HELD, False, True, True, id="held"),
            pytest.param(SessionState.STARTING, False, True, True, id="starting"),
            pytest.param(SessionState.IDLE, False, True, False, id="idle"),
            pytest.param(SessionState.ENDED, True, False, False, id="closed"),
        ],
    )
    def test_it_runs_while_a_run_is_open_and_answers_while_its_turn_is_under_way(
        self,
        client: FlaskClient,
        session: DbSession,
        person: User,
        state: SessionState,
        closed: bool,
        running: bool,
        answering: bool,
    ) -> None:
        """DB 672."""
        chat = _chat(session)
        _run(
            session, chat, at=_ago(10), state=state, closed=_ago(1) if closed else None
        )
        _sign_in(client)

        (row,) = client.get(CHATS).get_json()["chats"]

        assert (row["running"], row["answering"]) == (running, answering)

    def test_a_chat_whose_environment_is_gone_names_it_by_its_last_name(
        self, client: FlaskClient, session: DbSession, person: User
    ) -> None:
        """F182.7."""
        _environment(session, state=GONE)
        _chat(session)
        _sign_in(client)

        (row,) = client.get(CHATS).get_json()["chats"]

        assert row["environment"] == {
            "id": ENV,
            "name": ENV_NAME,
            "repo": REPO,
            "gone": True,
        }

    def test_a_chat_with_pilot_has_no_environment(
        self, client: FlaskClient, session: DbSession, person: User
    ) -> None:
        _chat(session, env_id=None)
        _sign_in(client)

        (row,) = client.get(CHATS).get_json()["chats"]

        assert (row["kind"], row["environment"], row["cwd"]) == ("pilot", None, None)

    def test_its_people_are_its_senders_in_the_order_of_their_first_across_runs(
        self, client: FlaskClient, session: DbSession, person: User, bea: User
    ) -> None:
        """DB 677; F182.4."""
        container = client.application.container
        chat = _chat(session)
        first = _run(session, chat, at=_ago(30), closed=_ago(20))
        second = _run(session, chat, at=_ago(10))
        _turn(container, first, bea, "Is it Sunday?", at=_ago(30), ended=_ago(29))
        _turn(container, first, bea, "And Monday?", at=_ago(28), ended=_ago(27))
        _turn(container, second, person, "Yes.", at=_ago(10), ended=_ago(9))
        _sign_in(client)

        (row,) = client.get(CHATS).get_json()["chats"]

        assert row["people"] == [_member(bea), _member(person)]

    @pytest.mark.parametrize(
        ("find", "titles"),
        [
            pytest.param("BADGE", ["The badge twice"], id="the title, case-blind"),
            pytest.param("example/bravo", ["Header"], id="the repository"),
            pytest.param("camp", ["Header"], id="the environment's name"),
            pytest.param("pil", ["Which projects waited?"], id="Pilot"),
            pytest.param("100%", ["100% done"], id="a wildcard taken as it reads"),
            pytest.param("  ", None, id="blank finds every chat"),
            pytest.param("nothing", [], id="no match"),
        ],
    )
    def test_the_find_runs_over_every_chat(
        self,
        client: FlaskClient,
        session: DbSession,
        person: User,
        find: str,
        titles: list[str] | None,
    ) -> None:
        """F178.1."""
        _environment(session, "example-alpha-1", name="Alpha-1", repo="example/Alpha")
        _environment(session, "example-bravo-1", name="Camp-2", repo="example/Bravo")
        made = [
            _chat(
                session, title="The badge twice", env_id="example-alpha-1", last=_ago(1)
            ),
            _chat(session, title="Header", env_id="example-bravo-1", last=_ago(2)),
            _chat(session, title="Which projects waited?", env_id=None, last=_ago(3)),
            _chat(session, title="100% done", env_id="example-alpha-1", last=_ago(4)),
            _chat(session, title="1000 done", env_id="example-alpha-1", last=_ago(5)),
        ]
        _sign_in(client)

        body = client.get(CHATS, query_string={"find": find}).get_json()

        expected = [chat.title for chat in made] if titles is None else titles
        assert [row["title"] for row in body["chats"]] == expected
        assert body["more"] == 0

    def test_its_matches_page_as_the_list_does(
        self, client: FlaskClient, session: DbSession, person: User
    ) -> None:
        for n in range(3):
            _chat(session, title=f"Badge {n}", last=_ago(n))
        _chat(session, title="Header", last=_ago(10))
        _sign_in(client)

        body = client.get(CHATS, query_string={"find": "badge", "limit": 2}).get_json()

        assert [row["title"] for row in body["chats"]] == ["Badge 0", "Badge 1"]
        assert body["more"] == 1

    @pytest.mark.parametrize(
        "query", [{"limit": 0}, {"limit": 201}, {"offset": -1}, {"after": 3}]
    )
    def test_a_bad_query_is_400(
        self, client: FlaskClient, person: User, query: dict[str, Any]
    ) -> None:
        _sign_in(client)

        assert client.get(CHATS, query_string=query).status_code == 400


class TestUnread:
    """DB 680; F178.5, F182.9."""

    def test_a_turn_ended_after_a_senders_mark_marks_the_chat(
        self, client: FlaskClient, session: DbSession, person: User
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
        session.add(
            StandaloneChatRead(
                user_id=person.id, standalone_chat_id=chat.id, read_at=_ago(10)
            )
        )
        session.flush()
        _sign_in(client)

        (row,) = client.get(CHATS).get_json()["chats"]

        assert row["unread"] is True

    def test_a_mark_after_the_last_turns_end_reads_it_read(
        self, client: FlaskClient, session: DbSession, person: User
    ) -> None:
        chat = _chat(session)
        run = _run(session, chat, at=_ago(30))
        _turn(
            client.application.container,
            run,
            person,
            "Why?",
            at=_ago(30),
            ended=_ago(10),
        )
        session.add(
            StandaloneChatRead(
                user_id=person.id, standalone_chat_id=chat.id, read_at=_ago(5)
            )
        )
        session.flush()
        _sign_in(client)

        (row,) = client.get(CHATS).get_json()["chats"]

        assert row["unread"] is False

    def test_with_no_mark_it_counts_from_the_senders_first_message(
        self, client: FlaskClient, session: DbSession, person: User, bea: User
    ) -> None:
        container = client.application.container
        chat = _chat(session)
        run = _run(session, chat, at=_ago(30))
        _turn(container, run, bea, "Why?", at=_ago(30), ended=_ago(25))
        _turn(container, run, person, "And?", at=_ago(20), ended=_ago(15))
        _sign_in(client)

        (row,) = client.get(CHATS).get_json()["chats"]

        assert row["unread"] is True

    def test_with_no_mark_a_turn_ended_before_the_senders_first_message_is_read(
        self, client: FlaskClient, session: DbSession, person: User, bea: User
    ) -> None:
        container = client.application.container
        chat = _chat(session)
        run = _run(session, chat, at=_ago(30))
        _turn(container, run, bea, "Why?", at=_ago(30), ended=_ago(25))
        _turn(container, run, person, "And?", at=_ago(20))
        _sign_in(client)

        (row,) = client.get(CHATS).get_json()["chats"]

        assert row["unread"] is False

    def test_it_never_marks_one_who_sent_nothing_whatever_their_mark(
        self, client: FlaskClient, session: DbSession, person: User, bea: User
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
        session.add(
            StandaloneChatRead(
                user_id=bea.id, standalone_chat_id=chat.id, read_at=_ago(29)
            )
        )
        session.flush()
        _sign_in(client, BEA)

        (row,) = client.get(CHATS).get_json()["chats"]

        assert row["unread"] is False

    def test_a_caller_with_no_handle_reads_every_chat_and_none_unread(
        self, client: FlaskClient, session: DbSession, person: User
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
        _sign_in(client, "subject-new")

        (row,) = client.get(CHATS).get_json()["chats"]

        assert (row["id"], row["unread"]) == (str(chat.id), False)


class TestAChat:
    def test_it_reads_the_chat_whoever_started_it(
        self, client: FlaskClient, session: DbSession, person: User, bea: User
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
        _sign_in(client, BEA)

        response = client.get(f"{CHATS}/{chat.id}")

        assert response.status_code == 200
        assert response.get_json()["id"] == str(chat.id)
        assert response.get_json()["people"] == [_member(person)]

    def test_no_chat_has_the_id_404(self, client: FlaskClient, person: User) -> None:
        _sign_in(client)
        unknown = uuid.uuid4()

        response = client.get(f"{CHATS}/{unknown}")

        assert response.status_code == 404
        assert (
            response.get_json()["error"] == f"Standalone chat {unknown} was not found"
        )


class TestTheFirstSend:
    def test_a_chat_in_an_environment_is_made_with_its_first_turn(
        self,
        client: FlaskClient,
        session: DbSession,
        chats: StandaloneChatService,
        person: User,
    ) -> None:
        """DB 671; F182.3."""
        _sign_in(client)

        response = client.post(
            CHATS,
            json={
                "kind": "environment",
                "environment_id": ENV,
                "cwd": CWD,
                "model": "sonnet",
                "reasoning_effort": "high",
                "words": "Why does the badge render twice?",
            },
        )

        assert response.status_code == 201, response.get_json()
        body = response.get_json()
        chat = session.scalars(select(StandaloneChat)).one()
        assert body["id"] == str(chat.id)
        assert (body["kind"], body["title"], body["cwd"]) == (
            "environment",
            "Why does the badge render twice?",
            CWD,
        )
        assert (body["model"], body["reasoning_effort"]) == ("sonnet", "high")
        assert (body["running"], body["answering"]) == (True, True)
        assert body["environment"]["id"] == ENV
        assert body["people"] == [_member(person)]
        turn = session.scalars(select(Turn)).one()
        assert (turn.author_user_id, turn.words) == (
            person.id,
            "Why does the badge render twice?",
        )

    def test_a_chat_with_pilot_is_made_on_the_brains_model_and_effort(
        self,
        client: FlaskClient,
        session: DbSession,
        chats: StandaloneChatService,
        person: User,
    ) -> None:
        """F181.4, F181.5; ruling D1."""
        _sign_in(client)

        response = client.post(
            CHATS, json={"kind": "pilot", "words": "Which projects waited?"}
        )

        assert response.status_code == 201, response.get_json()
        body = response.get_json()
        assert (body["kind"], body["environment"], body["cwd"]) == ("pilot", None, None)
        assert (body["model"], body["reasoning_effort"]) == ("opus", "xhigh")

    def test_a_caller_with_no_handle_is_refused_and_nothing_is_made(
        self,
        client: FlaskClient,
        session: DbSession,
        chats: StandaloneChatService,
    ) -> None:
        """F182.1."""
        _sign_in(client, "subject-new")

        response = client.post(
            CHATS,
            json={
                "kind": "environment",
                "environment_id": ENV,
                "cwd": CWD,
                "words": "Hi",
            },
        )

        assert response.status_code == 409
        assert response.get_json()["error"] == (
            "Cannot send a message because you have not chosen your handle yet"
        )
        assert _counts(session) == (0, 0, 0, 0)

    @pytest.mark.parametrize(
        ("picked", "error"),
        [
            pytest.param(
                {"model": "haiku"},
                "Cannot send a message to Pilot because 'haiku' is no model on the list",
                id="model",
            ),
            pytest.param(
                {"reasoning_effort": "extra"},
                "Cannot send a message to Pilot because 'extra' is no effort on the list",
                id="effort",
            ),
        ],
    )
    def test_a_pick_off_the_lists_is_refused_in_the_apis_words(
        self,
        client: FlaskClient,
        session: DbSession,
        chats: StandaloneChatService,
        person: User,
        picked: dict[str, str],
        error: str,
    ) -> None:
        _sign_in(client)

        response = client.post(CHATS, json={"kind": "pilot", "words": "Hi", **picked})

        assert response.status_code == 409
        assert response.get_json()["error"] == error
        assert _counts(session) == (0, 0, 0, 0)

    @pytest.mark.parametrize(
        "body",
        [
            pytest.param({"kind": "environment", "cwd": CWD}, id="no environment"),
            pytest.param(
                {"kind": "environment", "environment_id": ENV}, id="no folder"
            ),
            pytest.param({"kind": "pilot", "environment_id": ENV}, id="pilot bound"),
            pytest.param({"kind": "pilot", "words": "  "}, id="no words"),
            pytest.param({"kind": "elsewhere"}, id="no such kind"),
        ],
    )
    def test_a_body_that_does_not_fit_its_kind_is_400(
        self,
        client: FlaskClient,
        session: DbSession,
        chats: StandaloneChatService,
        person: User,
        body: dict[str, str],
    ) -> None:
        _sign_in(client)

        response = client.post(CHATS, json={"words": "Hi", **body})

        assert response.status_code == 400
        assert _counts(session) == (0, 0, 0, 0)

    def test_an_environment_the_controller_lacks_is_404(
        self,
        client: FlaskClient,
        session: DbSession,
        chats: StandaloneChatService,
        person: User,
    ) -> None:
        _sign_in(client)

        response = client.post(
            CHATS,
            json={
                "kind": "environment",
                "environment_id": "example-none-0a0b0c",
                "cwd": CWD,
                "words": "Hi",
            },
        )

        assert response.status_code == 404
        assert _counts(session) == (0, 0, 0, 0)


class TestASend:
    def test_a_message_to_a_stopped_chat_makes_its_next_run(
        self,
        client: FlaskClient,
        session: DbSession,
        chats: StandaloneChatService,
        bea: User,
        person: User,
    ) -> None:
        """F180.3; DB 673: whoever sends it."""
        chat = _chat(session, conversation=THREAD)
        before = _run(session, chat, at=_ago(90), closed=_ago(30), conversation=THREAD)
        _turn(
            client.application.container,
            before,
            person,
            "Why?",
            at=_ago(90),
            ended=_ago(89),
        )
        _sign_in(client, BEA)

        response = client.post(f"{CHATS}/{chat.id}/messages", json={"words": "Still?"})

        assert response.status_code == 201, response.get_json()
        body = response.get_json()
        assert body["chat"] == str(chat.id)
        assert body["run"] != str(before.id)
        assert (body["turn"], body["error"]) == (1, None)
        run = session.get_one(models.Session, uuid.UUID(body["run"]))
        assert run.conversation_id == THREAD

    def test_a_message_while_a_turn_is_in_flight_is_refused(
        self,
        client: FlaskClient,
        session: DbSession,
        chats: StandaloneChatService,
        person: User,
    ) -> None:
        """F182.11; DB 678."""
        chat = _chat(session)
        run = _run(session, chat, at=_ago(10), state=SessionState.RUNNING)
        _turn(client.application.container, run, person, "Why?", at=_ago(10))
        _sign_in(client)

        response = client.post(f"{CHATS}/{chat.id}/messages", json={"words": "And?"})

        assert response.status_code == 409
        assert response.get_json()["error"] == (
            "Cannot send a message because a turn is in flight"
        )
        assert session.scalar(select(func.count()).select_from(Turn)) == 1

    def test_a_caller_with_no_handle_is_refused(
        self, client: FlaskClient, session: DbSession, chats: StandaloneChatService
    ) -> None:
        chat = _chat(session)
        _run(session, chat, at=_ago(10), closed=_ago(5))
        _sign_in(client, "subject-new")

        response = client.post(f"{CHATS}/{chat.id}/messages", json={"words": "Hi"})

        assert response.status_code == 409
        assert response.get_json()["error"] == (
            "Cannot send a message because you have not chosen your handle yet"
        )

    def test_no_chat_has_the_id_404(
        self, client: FlaskClient, chats: StandaloneChatService, person: User
    ) -> None:
        _sign_in(client)

        response = client.post(f"{CHATS}/{uuid.uuid4()}/messages", json={"words": "Hi"})

        assert response.status_code == 404


class TestStop:
    def test_a_stop_with_no_turn_in_flight_is_refused(
        self,
        client: FlaskClient,
        session: DbSession,
        chats: StandaloneChatService,
        person: User,
    ) -> None:
        """F180.1."""
        chat = _chat(session)
        _run(session, chat, at=_ago(10))
        _sign_in(client)

        response = client.post(f"{CHATS}/{chat.id}/stop")

        assert response.status_code == 409
        assert response.get_json()["error"] == (
            "Cannot stop Claude's answer because no turn is in flight"
        )

    def test_a_stop_before_the_session_came_up_stops_the_chat(
        self,
        client: FlaskClient,
        session: DbSession,
        chats: StandaloneChatService,
        person: User,
        bea: User,
    ) -> None:
        """F180.1; DB 675: anyone's, whoever sent the message."""
        chat = _chat(session)
        run = _run(session, chat, at=_ago(1), state=SessionState.HELD)
        turn = _turn(client.application.container, run, person, "Why?", at=_ago(1))
        run.turns, run.turn_started_at = 1, turn.started_at
        session.flush()
        _sign_in(client, BEA)

        response = client.post(f"{CHATS}/{chat.id}/stop")

        assert response.status_code == 200, response.get_json()
        assert (response.get_json()["running"], response.get_json()["answering"]) == (
            False,
            False,
        )

    def test_a_caller_with_no_handle_is_refused(
        self, client: FlaskClient, session: DbSession, chats: StandaloneChatService
    ) -> None:
        chat = _chat(session)
        _run(session, chat, at=_ago(10), state=SessionState.RUNNING)
        _sign_in(client, "subject-new")

        response = client.post(f"{CHATS}/{chat.id}/stop")

        assert response.status_code == 409
        assert response.get_json()["error"] == (
            "Cannot stop Claude's answer because you have not chosen your handle yet"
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
        _sign_in(client)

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
        _sign_in(client, "subject-new")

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
        _sign_in(client)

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
        _sign_in(client)

        response = client.put(f"{CHATS}/{chat.id}/read")

        assert response.status_code == 200, response.get_json()
        mark = session.scalars(select(StandaloneChatRead)).one()
        assert (mark.user_id, mark.standalone_chat_id) == (person.id, chat.id)
        assert response.get_json() == {"read_at": _stamp(mark.read_at), "unread": False}
        assert _frames(hers) == [
            {
                "type": "standalone_chat_changed",
                "payload": {"chat_id": str(chat.id), "change": "read"},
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
        _sign_in(client)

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
        _sign_in(client, "subject-new")

        response = client.put(f"{CHATS}/{chat.id}/read")

        assert response.status_code == 409
        assert session.scalars(select(StandaloneChatRead)).all() == []

    def test_no_chat_has_the_id_404(self, client: FlaskClient, person: User) -> None:
        _sign_in(client)

        assert client.put(f"{CHATS}/{uuid.uuid4()}/read").status_code == 404


class TestTheOffer:
    def test_it_offers_the_two_lists_and_the_brains_model_and_effort(
        self, client: FlaskClient, person: User
    ) -> None:
        """F178.6, F181.5; ruling D1."""
        _sign_in(client)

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
        _sign_in(client)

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
        _sign_in(client)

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
        _sign_in(client)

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
        _sign_in(client)

        body = client.get(f"{CHATS}/{chat.id}/records").get_json()

        assert [run["resumes"] for run in body["runs"]] == [False, False]

    def test_a_run_of_another_chat_is_404(
        self, client: FlaskClient, session: DbSession, person: User
    ) -> None:
        chat = _chat(session)
        _run(session, chat, at=_ago(10))
        other = _run(session, _chat(session), at=_ago(10))
        _sign_in(client)

        response = client.get(
            f"{CHATS}/{chat.id}/records", query_string={"run": str(other.id)}
        )

        assert response.status_code == 404
        assert response.get_json()["error"] == (
            f"Standalone chat run {other.id} was not found"
        )

    def test_no_chat_has_the_id_404(self, client: FlaskClient, person: User) -> None:
        _sign_in(client)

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
        _sign_in(client)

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
        _sign_in(client)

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
        _sign_in(client)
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
        _sign_in(client)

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
        _sign_in(client)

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
        _sign_in(client)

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
        _sign_in(client)

        response = client.post(
            f"{CHATS}/{uuid.uuid4()}/stream",
            json={"request_id": "req-ada", "view": "chat"},
        )

        assert response.status_code == 404


def _closed_at(db: DbSession, run_id: uuid.UUID) -> datetime:
    closed = db.get_one(StandaloneChatRun, run_id).closed_at
    assert closed is not None
    return closed
