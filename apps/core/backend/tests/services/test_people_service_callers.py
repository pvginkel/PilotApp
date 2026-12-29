"""PeopleService: what it does for who calls. A person is made at the handle step, and
follows their token from there on; a service user is its command's. Each change is told, as
`test_people_service.py` has it."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from typing import Any

import pytest
from flask import Flask
from sqlalchemy.orm import Session

from app.database import scoped_session
from app.exceptions import InvalidOperationException, ValidationException
from app.models import User, UserKind
from app.services.container import ServiceContainer
from app.services.people_service import PeopleService, token_name
from tests.support.database import wait_until_one_waits
from tests.support.people import (
    a_caller,
    a_person,
    a_service_user,
    on_the_record,
    told,
)

FERRY = a_caller("ferry", name=None, email=None, app="the-ferry")
"""What a token of the service user's client says."""


@pytest.fixture
def people(container: ServiceContainer) -> PeopleService:
    return container.people_service()


@pytest.fixture
def ada(session: Session) -> User:
    """Somebody of whom nothing was told yet."""
    person = a_person("ada", 1)
    session.add(person)
    session.flush()
    return person


@pytest.fixture
def ferry(session: Session) -> User:
    service_user = a_service_user("ferry")
    session.add(service_user)
    session.flush()
    return service_user


def _persons(session: Session) -> list[str]:
    return on_the_record(session, UserKind.PERSON)


def _service_users(session: Session) -> list[str]:
    return on_the_record(session, UserKind.SERVICE)


class TestTokenName:
    def test_the_tokens_name_trimmed(self) -> None:
        assert token_name(a_caller(name="  Ben Example ")) == "Ben Example"

    @pytest.mark.parametrize("name", [None, "", "   "])
    def test_a_missing_or_blank_name_is_none(self, name: str | None) -> None:
        assert token_name(a_caller(name=name)) is None


class TestFind:
    def test_it_is_none_before_the_handle(self, people: PeopleService) -> None:
        assert people.find(a_caller("ben")) is None

    def test_it_is_the_callers_row(self, people: PeopleService, ada: User) -> None:
        assert people.find(a_caller("ada")) is ada

    def test_it_is_a_service_users_too(
        self, people: PeopleService, ferry: User
    ) -> None:
        assert people.find(FERRY) is ferry


class TestRecordSignIn:
    def test_a_first_sign_in_writes_nothing(
        self, people: PeopleService, session: Session
    ) -> None:
        assert people.record_sign_in(a_caller("ben")) is None

        assert _persons(session) == []
        assert told(session) == []

    def test_a_later_one_gives_the_row_the_tokens_name_and_email_and_tells_it(
        self, people: PeopleService, session: Session, ada: User
    ) -> None:
        before = datetime.now(UTC)

        signed_in = people.record_sign_in(
            a_caller("ada", name="Ada Lovelace", email="ada@example.org")
        )

        assert signed_in is ada
        session.refresh(ada)
        assert (ada.handle, ada.name, ada.email) == (
            "ada",
            "Ada Lovelace",
            "ada@example.org",
        )
        assert ada.last_seen_at is not None and ada.last_seen_at >= before
        [(kind, data)] = told(session)
        assert (kind, data["handle"], data["name"], data["email"]) == (
            "person_changed",
            "ada",
            "Ada Lovelace",
            "ada@example.org",
        )

    def test_one_that_brings_nothing_new_moves_the_last_sign_in_and_tells_nothing(
        self, people: PeopleService, session: Session, ada: User
    ) -> None:
        for _ in range(2):
            before = datetime.now(UTC)
            people.record_sign_in(a_caller("ada"))
            session.refresh(ada)
            assert ada.last_seen_at is not None and ada.last_seen_at >= before

        assert (ada.name, ada.email) == ("Ada Example", "ada@example.com")
        assert told(session) == []

    @pytest.mark.parametrize("name", [None, "  "])
    def test_one_without_a_name_keeps_the_records(
        self,
        people: PeopleService,
        session: Session,
        ada: User,
        name: str | None,
    ) -> None:
        people.record_sign_in(a_caller("ada", name=name))

        assert ada.name == "Ada Example"
        assert told(session) == []

    def test_nor_does_it_undo_a_name_that_came_since_it_read_the_row(
        self, committed_app: Flask
    ) -> None:
        maker = committed_app.container.session_maker()
        with maker.begin() as session:
            session.add(a_person("ada", 1))

        with maker() as nameless, maker() as named:
            stale = PeopleService(nameless).find(a_caller("ada"))
            assert stale is not None and stale.name == "Ada Example"
            nameless.commit()
            PeopleService(named).record_sign_in(a_caller("ada", name="Ada Lovelace"))
            named.commit()

            PeopleService(nameless).record_sign_in(a_caller("ada", name=None))
            nameless.commit()

            assert stale.name == "Ada Lovelace"

    def test_one_without_an_email_clears_it(
        self, people: PeopleService, session: Session, ada: User
    ) -> None:
        people.record_sign_in(a_caller("ada", email=None))

        assert ada.email is None
        [(_, data)] = told(session)
        assert data["email"] is None

    def test_a_service_users_row_is_as_its_command_made_it(
        self, people: PeopleService, session: Session, ferry: User
    ) -> None:
        """Also where its token has what a person's has."""
        named = a_caller("ferry", name="service-account-ferry", app="the-ferry")

        assert people.record_sign_in(named) is ferry

        session.refresh(ferry)
        assert (ferry.handle, ferry.name, ferry.email, ferry.last_seen_at) == (
            "ferry",
            "The ferry",
            None,
            None,
        )
        assert told(session) == []


class TestChooseHandle:
    def test_it_puts_the_person_on_the_record_and_tells_of_them(
        self, people: PeopleService, session: Session
    ) -> None:
        before = datetime.now(UTC)

        person = people.choose_handle(a_caller("ben"), "ben")

        session.expire(person)
        assert person.kind_code == UserKind.PERSON
        assert (person.subject, person.handle, person.name, person.email) == (
            "subject-ben",
            "ben",
            "Ben Example",
            "ben@example.com",
        )
        assert (person.avatar_slot, person.alarms) == (1, True)
        assert person.last_seen_at is not None and person.last_seen_at >= before
        [(kind, data)] = told(session)
        assert (kind, data["id"], data["handle"]) == (
            "person_changed",
            str(person.id),
            "ben",
        )
        assert datetime.fromisoformat(data["created_at"]) == person.created_at

    @pytest.mark.parametrize("name", [None, " "])
    def test_without_a_name_the_handle_is_the_name(
        self, people: PeopleService, name: str | None
    ) -> None:
        person = people.choose_handle(a_caller(name=name, email=None), "ben")

        assert (person.name, person.email) == ("ben", None)

    def test_the_lowest_free_slot_is_taken(
        self, people: PeopleService, session: Session
    ) -> None:
        session.add_all([a_person("ada", 1), a_person("cleo", 3)])

        assert people.choose_handle(a_caller("ben"), "ben").avatar_slot == 2
        assert people.choose_handle(a_caller("dan"), "dan").avatar_slot == 4

    @pytest.mark.parametrize(
        "handle", ["Ada", "ada lovelace", "ada_l", "ádá", "ada\n", "ada.example", ""]
    )
    def test_a_handle_out_of_the_pattern_is_refused(
        self, people: PeopleService, session: Session, handle: str
    ) -> None:
        with pytest.raises(ValidationException) as raised:
            people.choose_handle(a_caller(), handle)

        assert raised.value.message == (
            f"Cannot choose the handle {handle!r} because a handle holds only "
            "lower-case letters, digits and hyphens"
        )
        assert _persons(session) == []

    @pytest.mark.parametrize("handle", ["a", "ada-2", "9-lives", "-"])
    def test_letters_digits_and_hyphens_are_taken(
        self, people: PeopleService, handle: str
    ) -> None:
        assert people.choose_handle(a_caller(), handle).handle == handle

    def test_agent_is_refused_as_pilots(
        self, people: PeopleService, session: Session
    ) -> None:
        with pytest.raises(InvalidOperationException) as raised:
            people.choose_handle(a_caller(), "agent")

        assert raised.value.message == (
            "Cannot choose the handle 'agent' because it is Pilot's"
        )
        assert _persons(session) == []

    @pytest.mark.parametrize("handle", ["ada", "ferry"])
    def test_another_users_handle_is_refused(
        self,
        people: PeopleService,
        session: Session,
        ada: User,
        ferry: User,
        handle: str,
    ) -> None:
        with pytest.raises(InvalidOperationException) as raised:
            people.choose_handle(a_caller("ben"), handle)

        assert raised.value.message == (
            f"Cannot choose the handle {handle!r} because another person has it"
        )
        assert _persons(session) == ["ada"]
        assert told(session) == []

    def test_the_handle_never_changes(
        self, people: PeopleService, session: Session, ada: User
    ) -> None:
        with pytest.raises(InvalidOperationException) as raised:
            people.choose_handle(a_caller("ada"), "ada-lovelace")

        assert raised.value.message == (
            "Cannot choose the handle 'ada-lovelace' because your handle is 'ada' "
            "already, and a handle never changes"
        )
        assert _persons(session) == ["ada"]
        assert told(session) == []

    def test_it_makes_a_service_user_no_person(
        self, people: PeopleService, session: Session, ferry: User
    ) -> None:
        with pytest.raises(InvalidOperationException) as raised:
            people.choose_handle(FERRY, "ben")

        assert raised.value.message == (
            "Cannot choose the handle 'ben' because your handle is 'ferry' already, "
            "and a handle never changes"
        )
        assert _persons(session) == []

    def test_nor_a_service_that_is_no_user(
        self, people: PeopleService, session: Session
    ) -> None:
        with pytest.raises(InvalidOperationException) as raised:
            people.choose_handle(FERRY, "ferry")

        assert raised.value.message == (
            "Cannot choose the handle 'ferry' because you call as a service, which is "
            "no person"
        )
        assert (_persons(session), _service_users(session)) == ([], [])


class TestSwitchAlarms:
    def test_each_turn_is_written_and_told(
        self, people: PeopleService, session: Session, ada: User
    ) -> None:
        for on in (False, True):
            assert people.switch_alarms(a_caller("ada"), on) is ada
            session.refresh(ada)
            assert ada.alarms is on

        assert [data["alarms"] for _, data in told(session)] == [False, True]

    def test_turned_to_where_it_stands_it_tells_nothing(
        self, people: PeopleService, session: Session, ada: User
    ) -> None:
        people.switch_alarms(a_caller("ada"), True)

        assert told(session) == []

    def test_it_is_no_sign_in(self, people: PeopleService, ada: User) -> None:
        people.switch_alarms(a_caller("ada", name="Ada Lovelace"), False)

        assert (ada.name, ada.last_seen_at) == ("Ada Example", None)

    def test_before_the_handle_it_is_refused(self, people: PeopleService) -> None:
        with pytest.raises(InvalidOperationException) as raised:
            people.switch_alarms(a_caller("ben"), False)

        assert raised.value.message == (
            "Cannot turn your alarms switch because you have not chosen your handle yet"
        )

    def test_a_service_user_has_none(
        self, people: PeopleService, session: Session, ferry: User
    ) -> None:
        with pytest.raises(InvalidOperationException) as raised:
            people.switch_alarms(FERRY, False)

        assert raised.value.message == (
            "Cannot turn your alarms switch because you call as the service user "
            "'ferry', which is no person"
        )
        assert ferry.alarms is True
        assert told(session) == []


class TestMakeServiceUser:
    def test_it_makes_one_and_tells_of_it(
        self, people: PeopleService, session: Session
    ) -> None:
        made = people.make_service_user("ferry", "The ferry", "subject-ferry")

        session.refresh(made)
        assert (made.kind_code, made.handle, made.name, made.subject) == (
            UserKind.SERVICE,
            "ferry",
            "The ferry",
            "subject-ferry",
        )
        assert (made.email, made.avatar_slot, made.last_seen_at) == (None, None, None)
        assert _persons(session) == []
        [(kind, data)] = told(session)
        assert (kind, data["id"], data["kind"]) == (
            "person_changed",
            str(made.id),
            "service",
        )

    @pytest.mark.parametrize(
        ("asked", "refusal"),
        [
            pytest.param(
                {"handle": "Ferry"},
                "'Ferry' because a handle holds only lower-case letters, digits and "
                "hyphens",
                id="a handle out of the pattern",
            ),
            pytest.param(
                {"name": "  "}, "'ferry' because its name is blank", id="a blank name"
            ),
            pytest.param(
                {"subject": ""},
                "'ferry' because its subject is blank",
                id="a blank subject",
            ),
        ],
    )
    def test_what_names_none_is_refused(
        self,
        people: PeopleService,
        session: Session,
        asked: dict[str, Any],
        refusal: str,
    ) -> None:
        good = {"handle": "ferry", "name": "The ferry", "subject": "subject-ferry"}

        with pytest.raises(ValidationException) as raised:
            people.make_service_user(**good | asked)

        assert raised.value.message == f"Cannot make the service user {refusal}"
        assert _service_users(session) == []

    @pytest.mark.parametrize(
        ("handle", "subject", "cause"),
        [
            pytest.param(
                "agent", "subject-boat", "the handle is Pilot's", id="Pilot's handle"
            ),
            pytest.param("ada", "subject-boat", "the handle is taken", id="a person's"),
            pytest.param(
                "ferry", "subject-boat", "the handle is taken", id="a service user's"
            ),
            pytest.param(
                "boat",
                "subject-ada",
                "'ada' holds the subject 'subject-ada' already",
                id="a person's subject",
            ),
            pytest.param(
                "boat",
                "subject-ferry",
                "'ferry' holds the subject 'subject-ferry' already",
                id="a service user's subject",
            ),
        ],
    )
    def test_what_somebody_has_is_refused(
        self,
        people: PeopleService,
        session: Session,
        ada: User,
        ferry: User,
        handle: str,
        subject: str,
        cause: str,
    ) -> None:
        with pytest.raises(InvalidOperationException) as raised:
            people.make_service_user(handle, "The boat", subject)

        assert raised.value.message == (
            f"Cannot make the service user {handle!r} because {cause}"
        )
        assert _service_users(session) == ["ferry"]
        assert told(session) == []


def _choose(container: ServiceContainer, who: str, handle: str) -> int | None:
    with scoped_session(container):
        people = container.people_service()
        return people.choose_handle(a_caller(who), handle).avatar_slot


class TestChoosersAtOnce:
    """Two people choose at once: the second waits until the first is committed, and then
    reads what it wrote."""

    def test_they_never_share_a_slot(self, committed_app: Flask) -> None:
        container = committed_app.container

        with ThreadPoolExecutor(1) as thread:
            with scoped_session(container):
                first = container.people_service().choose_handle(a_caller("ada"), "ada")
                assert first.avatar_slot == 1
                second = thread.submit(_choose, container, "ben", "ben")
                wait_until_one_waits(container.engine())

            assert second.result(timeout=10) == 2

    def test_they_never_share_a_handle(self, committed_app: Flask) -> None:
        container = committed_app.container

        with ThreadPoolExecutor(1) as thread:
            with scoped_session(container):
                container.people_service().choose_handle(a_caller("ada"), "ada")
                second = thread.submit(_choose, container, "ben", "ada")
                wait_until_one_waits(container.engine())

            with pytest.raises(InvalidOperationException) as raised:
                second.result(timeout=10)

        assert raised.value.cause == "another person has it"

    def test_nor_does_a_service_user_get_a_handle_that_is_being_chosen(
        self, committed_app: Flask
    ) -> None:
        container = committed_app.container

        def make() -> None:
            with scoped_session(container):
                container.people_service().make_service_user(
                    "ada", "The ferry", "subject-ferry"
                )

        with ThreadPoolExecutor(1) as thread:
            with scoped_session(container):
                container.people_service().choose_handle(a_caller("ada"), "ada")
                made = thread.submit(make)
                wait_until_one_waits(container.engine())

            with pytest.raises(InvalidOperationException) as raised:
                made.result(timeout=10)

        assert raised.value.cause == "the handle is taken"
