"""PeopleService: who there is, and that each change is told, with the User whole."""

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from typing import Any
from unittest.mock import patch

import pytest
from flask import Flask
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import EVENTS, User
from app.services.container import ServiceContainer
from app.services.people_service import PeopleService
from tests.support.database import wait_until_one_waits
from tests.support.people import a_person, a_service_user


@pytest.fixture
def people(container: ServiceContainer) -> PeopleService:
    return container.people_service()


@pytest.fixture
def ada(session: Session) -> User:
    """Somebody of whom nothing was told yet, as one that the move brought."""
    person = a_person("ada", 1)
    session.add(person)
    session.flush()
    return person


def _told(session: Session) -> list[tuple[str, dict[str, Any]]]:
    """The events, each with its kind and its data."""
    events = EVENTS.table.c
    asked = select(events.kind, events.data).order_by(events.id)
    return [(kind, data) for kind, data in session.execute(asked)]


class TestMake:
    def test_a_new_person_is_told_whole(
        self, session: Session, people: PeopleService
    ) -> None:
        ada = a_person("ada", 1, last_seen_at=datetime.now(UTC))

        people.make(ada)

        [(kind, data)] = _told(session)
        assert kind == "person_changed"
        created_at = datetime.fromisoformat(data.pop("created_at"))
        assert created_at == ada.created_at
        # And neither when she was last seen nor anything of another app's.
        assert data == {
            "id": str(ada.id),
            "kind": "person",
            "subject": "subject-ada",
            "handle": "ada",
            "name": "Ada Example",
            "email": "ada@example.com",
            "avatar_slot": 1,
            "alarms": True,
        }

    def test_so_is_a_service_user(
        self, session: Session, people: PeopleService
    ) -> None:
        people.make(a_service_user("ferry"))

        [(kind, data)] = _told(session)
        assert (kind, data["kind"], data["handle"]) == (
            "person_changed",
            "service",
            "ferry",
        )
        assert (data["email"], data["avatar_slot"]) == (None, None)

    def test_one_that_is_rolled_back_was_never_told(
        self, session: Session, people: PeopleService
    ) -> None:
        people.make(a_person("ada"))

        session.rollback()

        assert _told(session) == []
        assert people.users("subject-ada").users == []


class TestChange:
    @pytest.mark.parametrize(
        ("attribute", "value"),
        [
            ("name", "Ada Lovelace"),
            ("email", "ada@lovelace.example.com"),
            ("email", None),
            ("alarms", False),
        ],
    )
    def test_each_that_the_others_know_is_told(
        self,
        session: Session,
        people: PeopleService,
        ada: User,
        attribute: str,
        value: Any,
    ) -> None:
        [before] = people.users("subject-ada").users

        people.change(ada, **{attribute: value})

        [after] = people.users("subject-ada").users
        # What a User is known by never changes.
        assert after == before.model_copy(update={attribute: value})
        assert _told(session) == [("person_changed", after.model_dump(mode="json"))]

    def test_two_at_once_are_told_once(
        self, session: Session, people: PeopleService, ada: User
    ) -> None:
        people.change(ada, name="Ada Lovelace", email=None)

        [(_, data)] = _told(session)
        assert (data["name"], data["email"]) == ("Ada Lovelace", None)

    def test_a_sign_in_that_brings_nothing_new_tells_nothing(
        self, session: Session, people: PeopleService, ada: User
    ) -> None:
        ada.last_seen_at = datetime(2026, 12, 29, 9, 12, tzinfo=UTC)

        people.change(ada, name="Ada Example", email="ada@example.com")

        assert _told(session) == []
        session.refresh(ada)
        assert ada.last_seen_at == datetime(2026, 12, 29, 9, 12, tzinfo=UTC)

    def test_a_blank_email_is_none(
        self, session: Session, people: PeopleService
    ) -> None:
        ben = a_person("ben", 2, email=None)
        session.add(ben)

        # As from every opened page of somebody whose token has a blank one.
        people.change(ben, email=" ")

        assert ben.email is None
        assert _told(session) == []


class TestTwoAtOneUser:
    """Two transactions change the same User, each another thing. Who follows Core has
    what the later event says, so that one has both."""

    @pytest.fixture
    def sessions(self, committed_app: Flask) -> Callable[[], Session]:
        maker = committed_app.container.session_maker()
        with maker.begin() as session:
            session.add(a_person("ada", 1))
        return maker

    @staticmethod
    def _ada(session: Session) -> User:
        return session.scalars(select(User).where(User.handle == "ada")).one()

    def test_the_later_one_has_what_was_changed_since_it_read_the_user(
        self, sessions: Callable[[], Session]
    ) -> None:
        with sessions() as page, sessions() as switch:
            ada = self._ada(page)
            PeopleService(switch).change(self._ada(switch), alarms=False)
            switch.commit()

            PeopleService(page).change(ada, name="Ada Lovelace")
            page.commit()

            first, later = _told(page)

        assert (first[1]["name"], first[1]["alarms"]) == ("Ada Example", False)
        assert (later[1]["name"], later[1]["alarms"]) == ("Ada Lovelace", False)

    def test_the_later_one_waits_for_one_that_is_on_its_way(
        self, committed_app: Flask, sessions: Callable[[], Session]
    ) -> None:
        def open_a_page() -> None:
            with sessions() as page:
                PeopleService(page).change(self._ada(page), name="Ada Lovelace")
                page.commit()

        with ThreadPoolExecutor(1) as thread, sessions() as switch:
            PeopleService(switch).change(self._ada(switch), alarms=False)
            opened = thread.submit(open_a_page)
            wait_until_one_waits(committed_app.container.engine())
            switch.commit()
            opened.result(timeout=10)

            _, later = _told(switch)

        assert (later[1]["name"], later[1]["alarms"]) == ("Ada Lovelace", False)

    def test_the_same_change_from_two_pages_is_one(
        self, sessions: Callable[[], Session]
    ) -> None:
        with sessions() as one, sessions() as other:
            stale = self._ada(other)
            PeopleService(one).change(self._ada(one), name="Ada Lovelace")
            one.commit()

            PeopleService(other).change(stale, name="Ada Lovelace")
            other.commit()

            assert len(_told(one)) == 1


class TestUsers:
    def test_a_new_database_has_pilot_alone(self, committed_app: Flask) -> None:
        with committed_app.container.session_maker()() as session:
            answer = PeopleService(session).users()

        assert answer.up_to == 0
        [pilot] = answer.users
        assert (pilot.kind, pilot.handle, pilot.name) == ("agent", "agent", "Pilot")
        assert (pilot.subject, pilot.email, pilot.avatar_slot) == (None, None, None)

    def test_the_oldest_is_first(self, session: Session, people: PeopleService) -> None:
        for handle, slot, year in (
            ("ben", 2, 2021),
            ("ada", 1, 2020),
            ("eve", 3, 2022),
        ):
            session.add(
                a_person(handle, slot, created_at=datetime(year, 1, 1, tzinfo=UTC))
            )

        handles = [user.handle for user in people.users().users]

        assert handles == ["ada", "ben", "eve", "agent"]

    def test_one_is_found_by_what_they_sign_in_with(
        self, session: Session, people: PeopleService, ada: User
    ) -> None:
        session.add(a_service_user("ferry"))

        for handle in ("ada", "ferry"):
            [found] = people.users(f"subject-{handle}").users
            assert found.handle == handle

    @pytest.mark.parametrize("subject", ["subject-nobody", "ada", ""])
    def test_there_can_be_nobody(
        self, people: PeopleService, ada: User, subject: str
    ) -> None:
        assert people.users(subject).users == []


class TestUpTo:
    """Up to which event the Users are current: a follower goes on behind it, and has the
    changes of those up to it by the Users alone."""

    def test_it_is_the_last_event_and_none_that_is_still_to_come(
        self, committed_app: Flask
    ) -> None:
        maker = committed_app.container.session_maker()
        with maker.begin() as session:
            PeopleService(session).make(a_person("ada", 1))

        with maker() as unfinished, maker() as session:
            PeopleService(unfinished).make(a_person("ben", 2))
            answer = PeopleService(session).users()

        assert answer.up_to == 1
        assert [user.handle for user in answer.users] == ["agent", "ada"]

    def test_a_change_between_the_two_reads_is_in_the_users(
        self, committed_app: Flask
    ) -> None:
        maker = committed_app.container.session_maker()
        up_to = EVENTS.up_to

        def meanwhile(session: Session) -> int:
            with maker.begin() as other:
                PeopleService(other).make(a_person("ada", 1))
            return up_to(session)

        with maker() as session, patch.object(EVENTS, "up_to", meanwhile):
            answer = PeopleService(session).users()

        assert answer.up_to == 1
        assert [user.handle for user in answer.users] == ["agent", "ada"]
