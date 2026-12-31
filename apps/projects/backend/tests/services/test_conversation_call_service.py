"""What a calling session asks about its conversations, whichever address it came to. What a
message, an interrupt and an end do is `test_conversation_service*.py`'s, and how a reply is
read `test_conversation_read_service.py`'s."""

import uuid
from collections.abc import Callable, Iterator
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.exceptions import (
    InvalidOperationException,
    RecordNotFoundException,
    ValidationException,
)
from app.models import Conversation, Environment, Project, Turn, User
from app.models.reference import CloseCause, ProjectState, SessionState
from app.services.container import ServiceContainer
from app.services.conversation_call_service import (
    CallingSession,
    ConversationCallService,
)
from tests.api.conversations.support import _controller, _on_starts, _read
from tests.support.chats import open_conversation
from tests.support.environments import add_environment
from tests.support.supervisor import Supervise

CALLER = "example-recipebox-1a2b3c"
STOCK = "How is the stock going?"


@pytest.fixture
def calls(
    container: ServiceContainer, supervise: Supervise, store: Environment
) -> Iterator[ConversationCallService]:
    with _controller(container), _on_starts(container, supervise):
        yield container.conversation_call_service()


@pytest.fixture
def asked() -> list[str]:
    """What the User of the caller was asked for, each time."""
    return []


@pytest.fixture
def calling(service_user: User, asked: list[str]) -> CallingSession:
    def user(operation: str) -> User:
        asked.append(operation)
        return service_user

    return CallingSession(service_user=user, environment_id=CALLER, name="tides")


@pytest.fixture
def soup(session: Session, project: Project) -> Project:
    project.state_code = ProjectState.OPEN
    project.slug, project.name = "soup-club", "Soup club"
    session.flush()
    return project


@pytest.fixture
def conversation(session: Session, soup: Project, service_user: User) -> uuid.UUID:
    """One of the calling environment's, idle."""
    recipebox = add_environment(session, CALLER, "RecipeBox-2")
    session.add(recipebox)
    session.flush()
    return open_conversation(session, soup, recipebox, opener=service_user).id


class TestOpen:
    def test_one_about_the_project_at_the_address(
        self,
        calls: ConversationCallService,
        calling: CallingSession,
        soup: Project,
        asked: list[str],
    ) -> None:
        opened = calls.open(calling, "soup-club", STOCK)

        made = opened.conversation
        assert (made.project_id, made.caller_environment_id, made.caller_session) == (
            soup.id,
            CALLER,
            "tides",
        )
        assert opened.link.endswith(f"/projects/soup-club/conversations/{made.id}")
        assert (opened.turns, opened.in_flight) == (1, True)
        assert asked == ["open a conversation with Pilot"]

    def test_none_without_an_environment_or_a_project(
        self,
        calls: ConversationCallService,
        calling: CallingSession,
        session: Session,
        soup: Project,
    ) -> None:
        nowhere = CallingSession(calling.service_user, None, None)
        with pytest.raises(ValidationException, match="names no environment"):
            calls.open(nowhere, "soup-club", STOCK)
        with pytest.raises(RecordNotFoundException, match="Project harbour"):
            calls.open(calling, "harbour", STOCK)

        assert session.scalars(select(Conversation)).all() == []


class TestTheCallingEnvironments:
    def test_each_call_about_one(
        self,
        calls: ConversationCallService,
        calling: CallingSession,
        session: Session,
        conversation: uuid.UUID,
        asked: list[str],
    ) -> None:
        def stands() -> tuple[bool, CloseCause | None]:
            one = calls.one(calling, conversation)
            return one.in_flight, one.conversation.close_cause_code

        assert calls.opened(calling, None) == [calls.one(calling, conversation)]
        assert calls.opened(calling, "soup-club") == calls.opened(calling, None)
        reply = calls.reply(calling, conversation)
        assert (reply.turn, reply.state) == (1, "interrupted")
        assert stands() == (False, None)
        _read(session, conversation).state_code = SessionState.HELD
        session.flush()
        assert stands() == (True, None)
        assert not calls.interrupt(calling, conversation).in_flight
        assert stands() == (False, None)
        ended = calls.end(calling, conversation)
        assert ended.conversation.close_cause_code is CloseCause.ENDED
        with pytest.raises(InvalidOperationException, match="conversation is closed"):
            calls.send(calling, conversation, STOCK)

        assert set(asked) == {
            "list the conversations with Pilot",
            f"read the conversation {conversation} with Pilot",
            f"read Pilot's reply in the conversation {conversation}",
            f"interrupt the conversation {conversation} with Pilot",
            f"end the conversation {conversation} with Pilot",
            f"send a message to Pilot in the conversation {conversation}",
        }

    @pytest.mark.parametrize("environment", [None, "example-automation-9f8e7d"])
    def test_none_of_them_from_another(
        self,
        calls: ConversationCallService,
        calling: CallingSession,
        session: Session,
        conversation: uuid.UUID,
        environment: str | None,
    ) -> None:
        another = CallingSession(calling.service_user, environment, "tides")
        about_one: list[Callable[[], Any]] = [
            lambda: calls.one(another, conversation),
            lambda: calls.reply(another, conversation),
            lambda: calls.send(another, conversation, STOCK),
            lambda: calls.interrupt(another, conversation),
            lambda: calls.end(another, conversation),
        ]
        for call in about_one:
            with pytest.raises(RecordNotFoundException, match=str(conversation)):
                call()

        assert calls.opened(another, None) == []
        assert calls.one(calling, conversation).conversation.closed_at is None
        assert session.scalars(select(Turn.seq)).all() == [1]


class TestWhoTheRecordCannotName:
    def test_what_refuses_the_caller_ends_the_call(
        self,
        calls: ConversationCallService,
        session: Session,
        conversation: uuid.UUID,
    ) -> None:
        def nobody(operation: str) -> User:
            raise InvalidOperationException(operation, "nobody stands for you")

        calling = CallingSession(nobody, CALLER, "tides")
        for call in (
            lambda: calls.open(calling, "soup-club", STOCK),
            lambda: calls.opened(calling, None),
            lambda: calls.one(calling, conversation),
            lambda: calls.end(calling, conversation),
        ):
            with pytest.raises(
                InvalidOperationException, match="because nobody stands for you"
            ):
                call()

        assert session.scalars(select(Conversation.closed_at)).all() == [None]
