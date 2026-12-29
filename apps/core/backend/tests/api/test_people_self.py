"""The page's calls for the person who is signed in, at `/api/core/ui/people/self`: who they
are, the handle step and their alarms. Each is on a real sign-in. What the rules are, and
what is told, is in `tests/services/test_people_service_callers.py`; who is let in at all,
in `test_every_route.py`."""

from collections.abc import Callable
from typing import Any

import pytest
from flask.testing import FlaskClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import User, UserKind
from tests.support.people import a_person, a_service_user, on_the_record, told
from tests.support.signing_core import SigningCore

SELF = "/api/core/ui/people/self"
HANDLE = f"{SELF}/handle"
ALARMS = f"{SELF}/alarms"

ADA = {"subject": "subject-ada", "name": "Ada Example", "email": "ada@example.com"}
BEN = {"subject": "subject-ben", "name": "Ben Example", "email": "ben@example.com"}

NOBODY_YET = {"handle": None, "avatar_slot": None, "alarms": None}
"""What there is of somebody without a handle."""


@pytest.fixture
def maker(committed_core: SigningCore) -> Callable[[], Session]:
    return committed_core.container.session_maker()


@pytest.fixture
def ada(maker: Any) -> None:
    with maker.begin() as session:
        session.add(a_person("ada", 1))


def _row(maker: Callable[[], Session], subject: str) -> User:
    with maker() as session:
        return session.scalars(select(User).where(User.subject == subject)).one()


def _persons(maker: Callable[[], Session]) -> list[str]:
    with maker() as session:
        return on_the_record(session, UserKind.PERSON)


def _error(answer: Any) -> str:
    error: str = answer.get_json()["error"]
    return error


class TestGetSelf:
    def test_a_first_sign_in_has_the_prefill_and_no_handle(
        self, committed_core: SigningCore, maker: Callable[[], Session]
    ) -> None:
        answer = committed_core.signed_in(**BEN).get(SELF)

        assert answer.status_code == 200
        assert answer.get_json() == NOBODY_YET | {
            "handle_prefill": "ben",
            "name": "Ben Example",
            "initials": "BE",
        }
        assert _persons(maker) == []

    def test_a_token_without_a_name_has_an_empty_prefill(
        self, committed_core: SigningCore
    ) -> None:
        answer = committed_core.signed_in(subject="subject-ben").get(SELF)

        assert answer.get_json() == NOBODY_YET | {
            "handle_prefill": "",
            "name": None,
            "initials": None,
        }

    def test_the_local_admin_goes_through_the_same_step(
        self, client: FlaskClient
    ) -> None:
        """Whom every caller is with the sign-in off."""
        assert client.get(SELF).get_json() == NOBODY_YET | {
            "handle_prefill": "local",
            "name": "Local Admin",
            "initials": "LA",
        }

        chosen = client.post(HANDLE, json={"handle": "local"})

        assert chosen.status_code == 201
        assert client.get(SELF).get_json()["handle"] == "local"

    @pytest.mark.usefixtures("ada")
    def test_a_person_reads_their_row(self, committed_core: SigningCore) -> None:
        answer = committed_core.signed_in(**ADA).get(SELF)

        assert answer.status_code == 200
        assert answer.get_json() == {
            "handle": "ada",
            "handle_prefill": None,
            "name": "Ada Example",
            "initials": "AE",
            "avatar_slot": 1,
            "alarms": True,
        }

    def test_a_person_reads_their_alarms_as_turned(
        self, committed_core: SigningCore, maker: Any
    ) -> None:
        with maker.begin() as session:
            session.add(a_person("ada", 1, alarms=False))

        answer = committed_core.signed_in(**ADA).get(SELF)

        assert answer.get_json()["alarms"] is False

    @pytest.mark.usefixtures("ada")
    def test_a_later_sign_in_refreshes_the_row(
        self, committed_core: SigningCore, maker: Callable[[], Session]
    ) -> None:
        browser = committed_core.signed_in(
            subject="subject-ada", name="Ada Lovelace", email="ada@example.org"
        )

        body = browser.get(SELF).get_json()

        assert (body["name"], body["initials"]) == ("Ada Lovelace", "AL")
        row = _row(maker, "subject-ada")
        assert (row.name, row.email) == ("Ada Lovelace", "ada@example.org")
        assert row.last_seen_at is not None

    @pytest.mark.usefixtures("ada")
    def test_the_same_page_opened_again_tells_nothing(
        self, committed_core: SigningCore, maker: Callable[[], Session]
    ) -> None:
        browser = committed_core.signed_in(**ADA)

        for _ in range(3):
            assert browser.get(SELF).status_code == 200

        with maker() as session:
            assert told(session) == []

    @pytest.mark.usefixtures("ada")
    def test_a_later_sign_in_without_a_name_keeps_the_records(
        self, committed_core: SigningCore, maker: Callable[[], Session]
    ) -> None:
        answer = committed_core.signed_in(subject="subject-ada").get(SELF)

        assert answer.get_json()["name"] == "Ada Example"
        assert _row(maker, "subject-ada").name == "Ada Example"

    def test_a_service_user_has_no_slot_and_no_alarms(
        self, committed_core: SigningCore, maker: Any
    ) -> None:
        with maker.begin() as session:
            session.add(a_service_user("ferry"))

        answer = committed_core.signed_in(subject="subject-ferry").get(SELF)

        assert answer.get_json() == {
            "handle": "ferry",
            "handle_prefill": None,
            "name": "The ferry",
            "initials": "TF",
            "avatar_slot": None,
            "alarms": None,
        }


class TestChooseHandle:
    def test_the_handle_puts_the_person_on_the_record(
        self, committed_core: SigningCore, maker: Callable[[], Session]
    ) -> None:
        browser = committed_core.signed_in(**BEN)

        answer = browser.post(HANDLE, json={"handle": "ben"})

        assert answer.status_code == 201
        shown = {
            "handle": "ben",
            "handle_prefill": None,
            "name": "Ben Example",
            "initials": "BE",
            "avatar_slot": 1,
            "alarms": True,
        }
        assert answer.get_json() == shown
        row = _row(maker, "subject-ben")
        assert (row.handle, row.email) == ("ben", "ben@example.com")
        assert browser.get(SELF).get_json() == shown

    def test_without_a_name_the_handle_is_the_name(
        self, committed_core: SigningCore, maker: Callable[[], Session]
    ) -> None:
        browser = committed_core.signed_in(subject="subject-ben")

        body = browser.post(HANDLE, json={"handle": "ben"}).get_json()

        assert (body["name"], body["initials"]) == ("ben", "B")
        assert _row(maker, "subject-ben").name == "ben"

    @pytest.mark.usefixtures("ada")
    def test_the_second_person_takes_the_next_slot(
        self, committed_core: SigningCore
    ) -> None:
        browser = committed_core.signed_in(**BEN)

        answer = browser.post(HANDLE, json={"handle": "ben"})

        assert answer.get_json()["avatar_slot"] == 2

    def test_a_handle_out_of_the_pattern_is_refused_with_its_reason(
        self, committed_core: SigningCore, maker: Callable[[], Session]
    ) -> None:
        answer = committed_core.signed_in(**BEN).post(HANDLE, json={"handle": "Ben"})

        assert answer.status_code == 400
        assert _error(answer) == (
            "Cannot choose the handle 'Ben' because a handle holds only lower-case "
            "letters, digits and hyphens"
        )
        assert _persons(maker) == []

    @pytest.mark.parametrize(
        "body",
        [
            pytest.param({}, id="missing"),
            pytest.param({"handle": None}, id="null"),
            pytest.param({"handle": 7}, id="not-a-string"),
        ],
    )
    def test_a_request_without_a_handle_is_refused(
        self, client: FlaskClient, session: Session, body: dict[str, Any]
    ) -> None:
        assert client.post(HANDLE, json=body).status_code == 400
        assert on_the_record(session, UserKind.PERSON) == []

    @pytest.mark.usefixtures("ada")
    @pytest.mark.parametrize(
        ("handle", "cause"),
        [("agent", "it is Pilot's"), ("ada", "another person has it")],
    )
    def test_the_handle_of_another_is_refused(
        self,
        committed_core: SigningCore,
        maker: Callable[[], Session],
        handle: str,
        cause: str,
    ) -> None:
        answer = committed_core.signed_in(**BEN).post(HANDLE, json={"handle": handle})

        assert answer.status_code == 409
        assert _error(answer) == f"Cannot choose the handle {handle!r} because {cause}"
        assert _persons(maker) == ["ada"]

    @pytest.mark.usefixtures("ada")
    def test_the_handle_never_changes(self, committed_core: SigningCore) -> None:
        browser = committed_core.signed_in(**ADA)

        answer = browser.post(HANDLE, json={"handle": "ada-lovelace"})

        assert answer.status_code == 409
        assert _error(answer) == (
            "Cannot choose the handle 'ada-lovelace' because your handle is 'ada' "
            "already, and a handle never changes"
        )
        assert browser.get(SELF).get_json()["handle"] == "ada"

    def test_a_service_gets_no_user_by_it(
        self, committed_core: SigningCore, maker: Callable[[], Session]
    ) -> None:
        """Its token is good, and a program can send it as a page's cookie."""
        browser = committed_core.browser()
        browser.set_cookie("access_token", committed_core.services_token())

        answer = browser.post(HANDLE, json={"handle": "ferry"})

        assert answer.status_code == 409
        assert _error(answer) == (
            "Cannot choose the handle 'ferry' because you call as a service, which is "
            "no person"
        )
        assert _persons(maker) == []

    def test_whoever_is_not_let_in_is_not_put_on_the_record(
        self, committed_core: SigningCore, maker: Callable[[], Session]
    ) -> None:
        nobody = committed_core.browser()
        a_reader = committed_core.signed_in(**BEN, roles=["reader"])

        answers = [
            browser.post(HANDLE, json={"handle": "ben"})
            for browser in (nobody, a_reader)
        ]

        assert [answer.status_code for answer in answers] == [401, 403]
        assert _persons(maker) == []


class TestSwitchAlarms:
    @pytest.mark.usefixtures("ada")
    def test_off_and_on_again(
        self, committed_core: SigningCore, maker: Callable[[], Session]
    ) -> None:
        browser = committed_core.signed_in(**ADA)

        for on in (False, True):
            answer = browser.put(ALARMS, json={"alarms": on})

            assert answer.status_code == 200
            assert answer.get_json() == {
                "handle": "ada",
                "handle_prefill": None,
                "name": "Ada Example",
                "initials": "AE",
                "avatar_slot": 1,
                "alarms": on,
            }
            assert _row(maker, "subject-ada").alarms is on

    @pytest.mark.usefixtures("ada")
    @pytest.mark.parametrize(
        "body",
        [
            pytest.param({}, id="missing"),
            pytest.param({"alarms": None}, id="null"),
            pytest.param({"alarms": "maybe"}, id="not-a-switch"),
            pytest.param({"alarms": 7}, id="a-number"),
        ],
    )
    def test_a_request_without_a_switch_is_refused(
        self,
        committed_core: SigningCore,
        maker: Callable[[], Session],
        body: dict[str, Any],
    ) -> None:
        answer = committed_core.signed_in(**ADA).put(ALARMS, json=body)

        assert answer.status_code == 400
        assert _row(maker, "subject-ada").alarms is True

    def test_before_the_handle_it_is_refused(self, client: FlaskClient) -> None:
        answer = client.put(ALARMS, json={"alarms": False})

        assert answer.status_code == 409
        assert _error(answer) == (
            "Cannot turn your alarms switch because you have not chosen your handle yet"
        )
