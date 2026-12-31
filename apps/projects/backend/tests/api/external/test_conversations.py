"""The conversations with Pilot as a service has them, beside what the old set of tools says
of the same ones. What a message, an interrupt and an end do to a conversation in every
state of it are the tests' of their service."""

import uuid
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from typing import Any

import pytest
from flask import Flask
from flask.testing import FlaskClient
from sqlalchemy import select
from sqlalchemy.orm import Session
from werkzeug.test import TestResponse

from app.models import Conversation, Environment, Project, Turn, User
from app.models.reference import CloseCause, ProjectState, SessionState, UserKind
from app.services.caller_environment_service import (
    CALLER_ENVIRONMENT_HEADER,
    CALLER_SESSION_HEADER,
)
from app.utils.after_commit import clear_after_commit_callbacks
from pilot_mcp.api import Caller, PilotProjectsApi
from pilot_mcp.api_projects import Conversation as TodaysConversation
from pilot_mcp.api_projects import TurnResponse
from tests.api.conversations.support import (
    CALLER,
    CALLER_SESSION,
    OTHER,
    Services,
    _answered,
    _closed,
    _controller,
    _made,
    _on_starts,
    _read,
    _stamp,
)
from tests.api.external.support import answer_of, old_tools
from tests.api.projects.support import BASE_URL
from tests.support.chats import ChatWriter
from tests.support.core import RunningCore
from tests.support.environments import add_environment
from tests.support.fake_controller import ServedFakeController
from tests.support.fake_sidecar import STORE_ENVIRONMENT_ID
from tests.support.store_updates import hold
from tests.support.supervisor import Supervise

pytestmark = pytest.mark.usefixtures("store")

ROOT = "/api/projects/pilot-conversations"

STOCK = "How is the stock going?"
BREAD = "And the bread?"

MONDAY = datetime(2026, 10, 12, 9, 0, tzinfo=UTC)

TODAYS_CALLER = Caller(environment=CALLER, session=CALLER_SESSION)

Ask = Callable[..., TestResponse]


@pytest.fixture
def ask(oidc_client: FlaskClient, core: RunningCore, service_user: User) -> Ask:
    """A service's call about a conversation, from an environment's session."""

    def call(
        method: str,
        address: str = "",
        body: dict[str, Any] | None = None,
        *,
        service: str = "subject-fleet",
        environment: str | None = CALLER,
        session: str | None = CALLER_SESSION,
        **asked: str,
    ) -> TestResponse:
        said = {
            "Authorization": f"Bearer {core.service_token(service)}",
            CALLER_ENVIRONMENT_HEADER: environment,
            CALLER_SESSION_HEADER: session,
        }
        return oidc_client.open(
            f"{ROOT}{address}",
            method=method,
            json=body,
            query_string=asked,
            headers={name: value for name, value in said.items() if value is not None},
        )

    yield call
    clear_after_commit_callbacks()


@pytest.fixture
def fake(oidc_app: Flask) -> Iterator[ServedFakeController]:
    with _controller(oidc_app.container) as served:
        yield served


@pytest.fixture
def services(
    oidc_app: Flask, supervise: Supervise, fake: ServedFakeController
) -> Iterator[Services]:
    with _on_starts(oidc_app.container, supervise) as both:
        yield both


@pytest.fixture
def soup(session: Session, project: Project) -> Project:
    project.state_code = ProjectState.OPEN
    project.slug, project.name = "soup-club", "Soup club"
    session.commit()
    return project


@pytest.fixture
def recipebox(session: Session) -> Environment:
    """The environment that the calls come from, on the record."""
    caller = add_environment(session, CALLER, "RecipeBox-2")
    session.add(caller)
    session.commit()
    return caller


@pytest.fixture
def ferry(session: Session) -> User:
    """A second service that a User stands for."""
    ferry = User(
        kind_code=UserKind.SERVICE,
        subject="the-ferry",
        handle="ferry",
        name="The ferry",
    )
    session.add(ferry)
    session.commit()
    return ferry


@pytest.fixture
def todays(oidc_client: FlaskClient, core: RunningCore) -> PilotProjectsApi:
    """The old set of tools, which calls as the same service does here."""
    return old_tools(oidc_client, core)


def _start(ask: Ask, message: str = STOCK, **changes: Any) -> TestResponse:
    return ask("POST", body={"project": "soup-club", "message": message}, **changes)


def _started(ask: Ask, **changes: Any) -> uuid.UUID:
    answer = _start(ask, **changes)
    assert answer.status_code == 201, answer.get_json()
    return uuid.UUID(answer.get_json()["id"])


def _answer(answer: TestResponse) -> dict[str, Any]:
    assert answer.status_code == 200, answer.get_json()
    body: dict[str, Any] = answer.get_json()
    return body


def _refusal(answer: TestResponse) -> tuple[int, str, str]:
    body = answer.get_json()
    return answer.status_code, body["code"], body["error"]


def _as_today(answer: dict[str, Any]) -> TodaysConversation:
    """What the old set's tools say of a conversation, from the new answer."""
    return TodaysConversation(
        project=answer["project_id"],
        **{
            name: answer[name]
            for name in TodaysConversation.model_fields
            if name != "project"
        },
    )


@pytest.mark.usefixtures("services")
class TestStartConversation:
    def test_it_is_answered_at_once_and_is_the_calling_environments(
        self, ask: Ask, session: Session, soup: Project, service_user: User
    ) -> None:
        answer = _start(ask)

        assert answer.status_code == 201, answer.get_json()
        (made,) = session.scalars(select(Conversation)).all()
        run = _read(session, made.id)
        # Its start runs after the answer, and Pilot has said nothing yet.
        assert run.state_code == SessionState.STARTING
        assert answer.get_json() == {
            "id": str(made.id),
            "link": f"{BASE_URL}/projects/soup-club/conversations/{made.id}",
            "project_id": str(soup.id),
            "environment": CALLER,
            "session": CALLER_SESSION,
            "opened_at": _stamp(run.created_at),
            "closed_at": None,
            "close_cause": None,
            "turns": 1,
            "running": True,
        }
        turn = session.scalars(select(Turn)).one()
        assert (turn.session_id, turn.author_user_id, turn.words) == (
            made.id,
            service_user.id,
            STOCK,
        )

    def test_two_services_are_two_on_the_record(
        self, ask: Ask, session: Session, soup: Project, service_user: User, ferry: User
    ) -> None:
        for service in ("subject-fleet", "the-ferry"):
            _started(ask, service=service)

        assert set(session.scalars(select(Turn.author_user_id))) == {
            service_user.id,
            ferry.id,
        }

    def test_a_link_to_a_thing_of_the_project_names_it(
        self, ask: Ask, session: Session, soup: Project
    ) -> None:
        link = f"{BASE_URL}/projects/soup-club/items/1"

        answer = ask("POST", body={"project": link, "message": STOCK})

        assert answer.status_code == 201, answer.get_json()
        assert answer.get_json()["project_id"] == str(soup.id)
        assert session.scalars(select(Conversation.project_id)).all() == [soup.id]

    def test_a_call_that_names_no_session_starts_one_with_none(
        self, ask: Ask, soup: Project
    ) -> None:
        assert _start(ask, session=None).get_json()["session"] is None


@pytest.mark.usefixtures("services")
class TestWhatStartsNone:
    @pytest.fixture(autouse=True)
    def _nothing_made(self, session: Session, soup: Project) -> Iterator[None]:
        yield
        assert session.scalars(select(Conversation)).all() == []
        assert session.scalars(select(Turn)).all() == []

    @pytest.mark.parametrize("environment", [None, ""])
    def test_a_call_that_names_no_environment(
        self, ask: Ask, environment: str | None
    ) -> None:
        assert _refusal(_start(ask, environment=environment)) == (
            400,
            "VALIDATION_FAILED",
            "Cannot open a conversation with Pilot because the call names no"
            " environment, and a conversation is its calling environment's",
        )

    @pytest.mark.parametrize(
        ("body", "words"),
        [
            ({"project": "soup-club"}, "message: Field required"),
            (
                {"project": "soup-club", "message": " \n"},
                "message: It has no words",
            ),
            ({"message": STOCK}, "project: Field required"),
        ],
    )
    def test_a_value_that_it_does_not_take(
        self, ask: Ask, body: dict[str, str], words: str
    ) -> None:
        assert _refusal(ask("POST", body=body)) == (400, "VALIDATION_FAILED", words)

    def test_a_project_that_is_not_there(self, ask: Ask) -> None:
        body = {"project": "harbour", "message": STOCK}

        assert _refusal(ask("POST", body=body)) == (
            404,
            "RECORD_NOT_FOUND",
            "Project harbour was not found",
        )

    @pytest.mark.parametrize(
        ("changes", "why"),
        [
            ({"archived": True}, "its project is archived"),
            (
                {"state_code": ProjectState.DRAFT, "slug": None},
                "its project is a draft",
            ),
        ],
        ids=["archived", "a draft"],
    )
    def test_a_project_that_takes_none(
        self,
        ask: Ask,
        session: Session,
        soup: Project,
        changes: dict[str, Any],
        why: str,
    ) -> None:
        for name, value in changes.items():
            setattr(soup, name, value)
        session.commit()

        answer = ask("POST", body={"project": str(soup.id), "message": STOCK})

        assert _refusal(answer) == (
            409,
            "INVALID_OPERATION",
            f"Cannot open a conversation with Pilot in Soup club because {why}",
        )

    def test_while_pilot_updates_its_store(self, ask: Ask, session: Session) -> None:
        hold(session)
        session.commit()

        assert _refusal(_start(ask)) == (
            409,
            "INVALID_OPERATION",
            "Cannot open a conversation with Pilot in Soup club because Pilot is"
            " updating",
        )


@pytest.fixture
def talk(
    session: Session,
    oidc_app: Flask,
    soup: Project,
    recipebox: Environment,
    service_user: User,
) -> ChatWriter:
    """A conversation of the service's, its first message's turn under way."""
    run = _made(
        session,
        soup,
        recipebox,
        caller_session=CALLER_SESSION,
        opened_at=MONDAY,
        state=SessionState.RUNNING,
    )
    talk = ChatWriter(session, oidc_app.container.session_record_service(), run)
    talk.message(service_user, STOCK)
    session.commit()
    return talk


class TestAConversation:
    def test_where_it_stands_is_what_the_old_tool_says(
        self, ask: Ask, todays: PilotProjectsApi, session: Session, talk: ChatWriter
    ) -> None:
        seen = []
        for change in (
            lambda: None,
            lambda: talk.result("It simmers."),
            lambda: _closed(session, talk.run, datetime.now(UTC), CloseCause.TIMEOUT),
        ):
            change()
            session.commit()
            stands = _answer(ask("GET", f"/{talk.run.id}"))
            assert _as_today(stands) == answer_of(
                todays.get_conversation(TODAYS_CALLER, talk.run.id)
            )
            seen.append((stands["running"], stands["close_cause"]))

        assert seen == [(True, None), (False, None), (False, "timeout")]

    def test_the_list_is_the_calling_environments_own_as_the_old_tool_has_it(
        self,
        ask: Ask,
        todays: PilotProjectsApi,
        session: Session,
        person: User,
        soup: Project,
        recipebox: Environment,
        service_user: User,
        ferry: User,
        talk: ChatWriter,
    ) -> None:
        bikes = Project(
            created_by_user_id=person.id, state_code=ProjectState.OPEN, slug="bike-log"
        )
        automation = add_environment(session, OTHER, "Automation")
        session.add_all([bikes, automation])
        session.flush()
        early = MONDAY.replace(hour=8)
        earlier = _made(session, bikes, recipebox, opened_at=early, opener=service_user)
        _closed(session, earlier, MONDAY, CloseCause.ENDED)
        _made(session, soup, automation, opener=service_user)
        _made(session, soup, recipebox, opener=ferry)

        # Whichever session of the environment asks.
        listed = _answer(ask("GET", session="nightly"))["conversations"]

        assert [each["id"] for each in listed] == [str(earlier.id), str(talk.run.id)]
        assert listed[1] == _answer(ask("GET", f"/{talk.run.id}"))
        assert (
            list(map(_as_today, listed))
            == answer_of(todays.list_conversations(TODAYS_CALLER, None)).conversations
        )
        assert _answer(ask("GET", project="bike-log"))["conversations"] == listed[:1]
        assert _answer(ask("GET", environment=None)) == {"conversations": []}
        assert _refusal(ask("GET", project="harbour")) == (
            404,
            "RECORD_NOT_FOUND",
            "Project harbour was not found",
        )

    @pytest.mark.parametrize(
        ("method", "address", "body"),
        [
            ("GET", "", None),
            ("GET", "/response", None),
            ("POST", "/messages", {"message": "Mine now."}),
            ("POST", "/interrupt", None),
            ("POST", "/end", None),
        ],
    )
    def test_to_anybody_else_it_is_one_that_never_was(
        self,
        ask: Ask,
        session: Session,
        ferry: User,
        talk: ChatWriter,
        method: str,
        address: str,
        body: dict[str, str] | None,
    ) -> None:
        never = uuid.uuid4()

        for conversation, anybody in (
            (talk.run.id, {"environment": OTHER}),
            (talk.run.id, {"environment": None}),
            (talk.run.id, {"service": "the-ferry"}),
            (never, {}),
        ):
            answer = ask(method, f"/{conversation}{address}", body, **anybody)
            assert _refusal(answer) == (
                404,
                "RECORD_NOT_FOUND",
                f"Conversation {conversation} was not found",
            )

        # And nothing became of it.
        assert _read(session, talk.run.id).state_code == SessionState.RUNNING
        assert session.get_one(Conversation, talk.run.id).closed_at is None
        assert session.scalars(select(Turn.seq)).all() == [1]

    def test_what_it_gives_names_things_to_the_next_call(
        self, ask: Ask, talk: ChatWriter, soup: Project
    ) -> None:
        (listed,) = _answer(ask("GET"))["conversations"]

        assert _answer(ask("GET", f"/{listed['id']}")) == listed
        for project in (listed["link"], listed["project_id"]):
            assert _answer(ask("GET", project=project))["conversations"] == [listed]


class TestSendMessage:
    @pytest.fixture
    def idle(
        self,
        ask: Ask,
        session: Session,
        fake: ServedFakeController,
        services: Services,
        soup: Project,
    ) -> uuid.UUID:
        """A conversation whose first turn Pilot has ended."""
        conversation = _started(ask)
        _answered(session, fake, services, conversation, "It simmers.")
        return conversation

    def test_it_is_the_next_turn_and_is_answered_before_pilot_does(
        self, ask: Ask, session: Session, idle: uuid.UUID, service_user: User
    ) -> None:
        answer = ask("POST", f"/{idle}/messages", {"message": BREAD})

        assert (answer.status_code, answer.get_json()) == (
            201,
            {"conversation": str(idle), "turn": 2, "error": None},
        )
        turn = session.scalars(select(Turn).where(Turn.seq == 2)).one()
        assert (turn.session_id, turn.author_user_id, turn.words) == (
            idle,
            service_user.id,
            BREAD,
        )
        assert _answer(ask("GET", f"/{idle}"))["running"] is True
        assert _answer(ask("GET", f"/{idle}/response")) == {
            "turn": 2,
            "state": "running",
            "text": None,
        }

    def test_one_whose_send_failed_is_on_the_record_and_says_so(
        self, ask: Ask, session: Session, fake: ServedFakeController, idle: uuid.UUID
    ) -> None:
        fake.unreachable(STORE_ENVIRONMENT_ID)

        answer = ask("POST", f"/{idle}/messages", {"message": BREAD})

        turn = session.scalars(select(Turn).where(Turn.seq == 2)).one()
        assert turn.words == BREAD
        assert turn.error is not None and "502 worker-unreachable" in turn.error
        assert (answer.status_code, answer.get_json()) == (
            201,
            {"conversation": str(idle), "turn": 2, "error": turn.error},
        )
        assert _answer(ask("GET", f"/{idle}/response")) == {
            "turn": 2,
            "state": "error",
            "text": turn.error,
        }

    @pytest.mark.parametrize(
        ("closed", "why"),
        [
            (False, "a turn of its conversation is in flight"),
            (True, "its conversation is closed"),
        ],
    )
    def test_a_conversation_that_takes_none(
        self, ask: Ask, session: Session, talk: ChatWriter, closed: bool, why: str
    ) -> None:
        if closed:
            talk.result("It simmers.")
            _closed(session, talk.run, datetime.now(UTC), CloseCause.ENDED)

        answer = ask("POST", f"/{talk.run.id}/messages", {"message": BREAD})

        assert _refusal(answer) == (
            409,
            "INVALID_OPERATION",
            f"Cannot send a message to Pilot in Soup club because {why}",
        )
        assert session.scalars(select(Turn.seq)).all() == [1]

    def test_one_without_words(
        self, ask: Ask, session: Session, talk: ChatWriter
    ) -> None:
        answer = ask("POST", f"/{talk.run.id}/messages", {"message": " \n"})

        assert _refusal(answer) == (
            400,
            "VALIDATION_FAILED",
            "message: It has no words",
        )
        assert session.scalars(select(Turn.seq)).all() == [1]


class TestGetResponse:
    def test_the_text_so_far_and_then_the_whole_as_the_old_tool_has_it(
        self, ask: Ask, todays: PilotProjectsApi, session: Session, talk: ChatWriter
    ) -> None:
        async def still_running(_waited: float, _whole: float) -> None:
            pass

        def told() -> tuple[dict[str, Any], TurnResponse]:
            session.commit()
            return _answer(ask("GET", f"/{talk.run.id}/response")), answer_of(
                todays.get_response(TODAYS_CALLER, talk.run.id, 0, still_running)
            )

        talk.text("Reading the plan.")
        so_far, todays_so_far = told()
        talk.text("It simmers.")
        talk.result("It simmers.")
        whole, todays_whole = told()

        assert so_far == {"turn": 1, "state": "running", "text": "Reading the plan."}
        assert whole == {
            "turn": 1,
            "state": "done",
            "text": "Reading the plan.\n\n---\n\nIt simmers.",
        }
        # Of a turn that runs, today's has no number.
        assert todays_so_far == TurnResponse(**(so_far | {"turn": None}))
        assert todays_whole == TurnResponse(**whole)

    def test_a_turn_that_failed_and_one_that_was_stopped(
        self, ask: Ask, session: Session, talk: ChatWriter, service_user: User
    ) -> None:
        def told() -> dict[str, Any]:
            session.commit()
            return _answer(ask("GET", f"/{talk.run.id}/response"))

        talk.result("The model is overloaded", error=True)
        failed = told()
        talk.message(service_user, BREAD)
        talk.result(stopped=True)

        assert failed == {
            "turn": 1,
            "state": "error",
            "text": "The model is overloaded",
        }
        assert told() == {"turn": 2, "state": "interrupted", "text": None}


@pytest.mark.usefixtures("services")
class TestInterruptAndEnd:
    def test_an_interrupt_stops_the_turn_and_keeps_the_conversation(
        self, ask: Ask, session: Session, soup: Project
    ) -> None:
        conversation = _started(ask)

        stopped = _answer(ask("POST", f"/{conversation}/interrupt"))

        assert (stopped["running"], stopped["closed_at"]) == (False, None)
        assert _read(session, conversation).state_code == SessionState.STOPPED
        # Again, with no turn to stop, it changes nothing.
        assert _answer(ask("POST", f"/{conversation}/interrupt")) == stopped

    def test_an_end_closes_it_the_turn_stopped_first(
        self, ask: Ask, session: Session, soup: Project
    ) -> None:
        conversation = _started(ask)

        ended = _answer(ask("POST", f"/{conversation}/end"))

        closed_at = session.get_one(
            Conversation, conversation, populate_existing=True
        ).closed_at
        assert closed_at is not None
        assert (ended["closed_at"], ended["close_cause"], ended["running"]) == (
            _stamp(closed_at),
            "ended",
            False,
        )
        assert _read(session, conversation).state_code == SessionState.STOPPED
        # Again, it stays as it was closed.
        assert _answer(ask("POST", f"/{conversation}/end")) == ended


class TestWhoTheRecordCannotName:
    CALLS = [
        ("POST", "", "open a conversation with Pilot"),
        ("GET", "", "list the conversations with Pilot"),
        ("GET", "/{id}", "read the conversation {id} with Pilot"),
        ("GET", "/{id}/response", "read Pilot's reply in the conversation {id}"),
        (
            "POST",
            "/{id}/messages",
            "send a message to Pilot in the conversation {id}",
        ),
        ("POST", "/{id}/interrupt", "interrupt the conversation {id} with Pilot"),
        ("POST", "/{id}/end", "end the conversation {id} with Pilot"),
    ]

    @staticmethod
    def _body(method: str) -> dict[str, str] | None:
        return {"project": "soup-club", "message": STOCK} if method == "POST" else None

    @pytest.mark.parametrize(("method", "address", "operation"), CALLS)
    def test_a_service_that_no_user_stands_for(
        self,
        ask: Ask,
        session: Session,
        talk: ChatWriter,
        method: str,
        address: str,
        operation: str,
    ) -> None:
        at = {"id": str(talk.run.id)}

        answer = ask(
            method, address.format(**at), self._body(method), service="the-ferry"
        )

        assert _refusal(answer) == (
            409,
            "INVALID_OPERATION",
            f"Cannot {operation.format(**at)} because Pilot has no User for the service"
            " 'the-ferry', by which the record could name it",
        )
        assert session.scalars(select(Turn.seq)).all() == [1]
        assert _read(session, talk.run.id).state_code == SessionState.RUNNING

    @pytest.mark.parametrize(("method", "address", "operation"), CALLS)
    def test_whoever_calls_while_nobody_signs_in(
        self,
        client: FlaskClient,
        person: User,
        method: str,
        address: str,
        operation: str,
    ) -> None:
        at = {"id": str(uuid.uuid4())}

        answer = client.open(
            f"{ROOT}{address.format(**at)}",
            method=method,
            json=self._body(method),
            headers={CALLER_ENVIRONMENT_HEADER: CALLER},
        )

        assert _refusal(answer) == (
            409,
            "INVALID_OPERATION",
            f"Cannot {operation.format(**at)} because you do not call as a service",
        )
