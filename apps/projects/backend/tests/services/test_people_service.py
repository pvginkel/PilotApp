"""PeopleService: who calls, a person or a service user (DB 338), and a person's own switch
here. The caller whom the app has no row of is `test_people_service_at_core.py`'s."""

from dataclasses import replace

import pytest
from sqlalchemy.orm import Session

from app.exceptions import InvalidOperationException
from app.models import User
from app.services.auth_service import AuthContext
from app.services.container import ServiceContainer
from app.services.people_service import PeopleService, initials


def _auth(subject: str = "subject-ben") -> AuthContext:
    return AuthContext(subject=subject, roles={"editor"})


@pytest.fixture
def people(container: ServiceContainer) -> PeopleService:
    return container.people_service()


class TestInitials:
    @pytest.mark.parametrize(
        ("name", "expected"),
        [
            ("Ada Example", "AE"),
            ("Pieter van Ginkel", "PG"),
            ("Mariska van den Berg", "MB"),
            ("Ronald McDonald", "RM"),
            ("Émile Zola", "ÉZ"),
            ("Local Admin", "LA"),
        ],
    )
    def test_the_first_two_capitals(self, name: str, expected: str) -> None:
        assert initials(name) == expected

    @pytest.mark.parametrize(
        ("name", "expected"),
        [
            ("Madonna", "M"),
            ("Ada lovelace", "AL"),
            ("ada", "A"),
            ("jan-piet", "JP"),
            ("r2-d2", "RD"),
            ("---", "-"),
        ],
    )
    def test_a_name_with_fewer_capitals_still_gives_initials(
        self, name: str, expected: str
    ) -> None:
        assert initials(name) == expected


class TestPeopleService:
    def test_find_is_none_before_the_handle(self, people: PeopleService) -> None:
        assert people.find(_auth()) is None

    def test_find_is_the_callers_row(self, people: PeopleService, person: User) -> None:
        assert people.find(_auth(subject="subject-ada")) is person

    def test_require_person_is_the_callers_row(
        self, people: PeopleService, person: User
    ) -> None:
        assert people.require_person(_auth(subject="subject-ada"), "join it") is person

    def test_require_person_refuses_one_without_a_handle(
        self, people: PeopleService
    ) -> None:
        with pytest.raises(InvalidOperationException) as raised:
            people.require_person(_auth(), "join the project")

        assert raised.value.message == (
            "Cannot join the project because you have not chosen your handle yet"
        )

    @pytest.mark.usefixtures("person")
    @pytest.mark.parametrize("subject", ["subject-ada", "subject-nobody"])
    def test_require_service_user_refuses_a_person_with_a_handle_or_without(
        self, people: PeopleService, subject: str
    ) -> None:
        with pytest.raises(InvalidOperationException) as raised:
            people.require_service_user(_auth(subject=subject), "talk to Pilot")

        assert raised.value.message == (
            "Cannot talk to Pilot because you do not call as a service user"
        )


class TestSwitchJoinCalls:
    def test_it_turns_the_switch_and_nothing_else(
        self, people: PeopleService, session: Session, person: User
    ) -> None:
        people.switch_join_calls(person, False)
        session.flush()
        session.refresh(person)
        assert (person.join_calls, person.alarms) == (False, True)

        people.switch_join_calls(person, True)
        session.flush()
        session.refresh(person)
        assert person.join_calls is True


FLEET = AuthContext(subject="subject-fleet", roles={"editor"})
"""What a token of the service user's client carries."""


class TestAServiceUserCalling:
    def test_find_is_its_row(self, people: PeopleService, service_user: User) -> None:
        assert people.find(FLEET) is service_user

    def test_require_person_refuses_it(
        self, people: PeopleService, service_user: User
    ) -> None:
        with pytest.raises(InvalidOperationException) as raised:
            people.require_person(FLEET, "join the project")

        assert raised.value.message == (
            "Cannot join the project because you call as the service user 'fleet', "
            "which is no person"
        )

    def test_require_service_user_is_its_row(
        self, people: PeopleService, service_user: User
    ) -> None:
        assert people.require_service_user(FLEET, "talk to Pilot") is service_user

    def test_require_calling_service_is_its_row(
        self, people: PeopleService, service_user: User
    ) -> None:
        calling = replace(FLEET, app="fleet-client")

        assert people.require_calling_service(calling, "start a project") is (
            service_user
        )

    def test_require_calling_service_says_which_service_no_user_stands_for(
        self, people: PeopleService, service_user: User
    ) -> None:
        calling = AuthContext(subject="the-ferry", roles={"editor"}, app="ferry-client")

        with pytest.raises(InvalidOperationException) as raised:
            people.require_calling_service(calling, "start a project")

        assert raised.value.message == (
            "Cannot start a project because Pilot has no User for the service"
            " 'ferry-client', by which the record could name it"
        )

    @pytest.mark.usefixtures("person")
    @pytest.mark.parametrize("subject", ["subject-ada", "local-user"])
    def test_require_calling_service_refuses_whoever_is_none(
        self, people: PeopleService, subject: str
    ) -> None:
        with pytest.raises(InvalidOperationException) as raised:
            people.require_calling_service(_auth(subject), "start a project")

        assert raised.value.message == (
            "Cannot start a project because you do not call as a service"
        )
