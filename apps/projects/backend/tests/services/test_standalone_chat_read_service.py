"""For whom Chat has something unread, and since when. What a person reads of the chats, by
the same rule, is pinned at the API (`tests/api/standalone_chats/`)."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy.orm import Session

from app.models import Environment, StandaloneChatRead, StandaloneChatRun, Turn, User
from app.models.reference import StandaloneChatKind, TurnCause
from app.services.container import ServiceContainer
from tests.support.dashboard import chat_run
from tests.support.environments import ENV
from tests.support.people import put_person

TEN = datetime(2026, 11, 11, 10, tzinfo=UTC)


def _at(minutes: int) -> datetime:
    return TEN + timedelta(minutes=minutes)


class _Chat:
    def __init__(self, session: Session) -> None:
        self._session = session
        self._run = chat_run(session, StandaloneChatKind.PILOT, ENV)
        self._turns = 0

    def turn(self, author: User | None, started: int, ended: int | None) -> None:
        """A message of a person's or a service user's, or of the server's own, and the
        minutes past ten between which it was answered."""
        self._turns += 1
        words = None if author is None else "Why does it round down?"
        self._session.add(
            Turn(
                session_id=self._run.id,
                seq=self._turns,
                author_user_id=None if author is None else author.id,
                message="Why does it round down?",
                words=words,
                started_at=_at(started),
                ended_at=None if ended is None else _at(ended),
                cause_code=TurnCause.FOLLOW_UP if author is None else TurnCause.PERSON,
            )
        )
        self._session.flush()

    def read(self, reader: User, at: int) -> None:
        run = self._session.get_one(StandaloneChatRun, self._run.id)
        self._session.add(
            StandaloneChatRead(
                user_id=reader.id,
                standalone_chat_id=run.standalone_chat_id,
                read_at=_at(at),
            )
        )
        self._session.flush()


@pytest.fixture
def ben(container: ServiceContainer) -> User:
    return put_person(container, "ben", "Ben Example")


@pytest.fixture
def cleo(container: ServiceContainer) -> User:
    return put_person(container, "cleo", "Cleo Example")


@pytest.fixture(autouse=True)
def _environment(session: Session) -> None:
    session.add(Environment(id=ENV, name="Camp-1", exempt=False))
    session.flush()


class TestUnreadSince:
    """DB 680."""

    def test_it_has_each_person_with_the_end_of_the_first_reply_that_they_have_not_seen(
        self,
        container: ServiceContainer,
        session: Session,
        person: User,
        ben: User,
        cleo: User,
    ) -> None:
        first, second = _Chat(session), _Chat(session)
        first.turn(ben, 0, 1)
        # Ada comes later, so that the reply before is none that she missed.
        first.turn(person, 5, 6)
        first.turn(None, 7, 8)
        first.read(ben, 2)
        second.turn(ben, 3, 4)
        second.turn(cleo, 9, 10)
        second.read(cleo, 11)
        second.turn(person, 12, None)
        reads = container.standalone_chat_read_service()

        everybodys = reads.unread_since()

        assert everybodys == {person.id: _at(6), ben.id: _at(4)}
        for reader in (person, ben, cleo):
            alone = reads.unread_since(reader.id)
            assert alone == {
                who: since for who, since in everybodys.items() if who == reader.id
            }
            assert reads.any_unread(reader) is bool(alone)

    def test_it_has_no_service_user(
        self,
        container: ServiceContainer,
        session: Session,
        person: User,
        service_user: User,
    ) -> None:
        chat = _Chat(session)
        chat.turn(service_user, 0, 1)
        chat.turn(person, 2, 3)
        reads = container.standalone_chat_read_service()

        assert reads.unread_since() == {person.id: _at(3)}
        assert reads.unread_since(service_user.id) == {}

    def test_with_nothing_unread_it_has_nobody(
        self, container: ServiceContainer, person: User
    ) -> None:
        reads = container.standalone_chat_read_service()

        assert reads.unread_since() == {}
        assert reads.unread_since(uuid.uuid4()) == {}
